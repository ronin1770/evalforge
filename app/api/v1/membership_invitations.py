"""Tenant-scoped account lookup and manual invitation contracts."""

import asyncio
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.authorization import BrowserCurrentUser, DatabaseSession, TenantAuthorization, require_browser_permission
from app.audit import audited_write, record_event, record_outcome
from app.auth.service import normalize_email
from app.core.config import Settings
from app.core.exceptions import ApplicationError
from app.core.rate_limit import client_ip, consume_rate_limit
from app.auth.dependencies import get_request_settings
from app.db.models import Membership, MembershipInvitation, Role, Tenant, User
from app.db.tenant_context import set_tenant
from app.tenancy.access import TenantContext
from app.tenancy.memberships import check_owner_permissions
from app.tenancy.permissions import MembershipRole, Permission

router = APIRouter(tags=["membership invitations"])
Reader = Annotated[TenantAuthorization, Depends(require_browser_permission(Permission.MANAGE_MEMBERSHIPS))]
Editor = Annotated[TenantAuthorization, Depends(require_browser_permission(Permission.MANAGE_MEMBERSHIPS, for_update=True))]


class EmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class InviteRequest(EmailRequest):
    role: MembershipRole


class AcceptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=50, max_length=200)


def _digest(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _limit(session: Session, request: Request, settings: Settings, actor: UUID, tenant_id: UUID, scope: str, limit: int) -> None:
    allowed, retry = consume_rate_limit(session, scope=scope, identity=f"{actor}:{client_ip(request, settings)}", limit=limit)
    if not allowed:
        record_outcome(session, action="membership.lookup" if scope == "membership_lookup" else "membership.invite", resource_type="tenant", resource_id=tenant_id, tenant_id=tenant_id, user_id=actor, status="denied", metadata={"reason": "operation_denied"})
        raise ApplicationError("Too many requests.", code="rate_limited", status_code=429, headers={"Retry-After": str(retry)})


def _lookup(session: Session, context: TenantContext, email: str, actor: UUID) -> dict:
    user = session.scalar(select(User).where(User.email == normalize_email(email), User.is_active.is_(True)))
    record_event(session, action="membership.lookup", resource_type="tenant", resource_id=context.tenant_id, tenant_id=context.tenant_id, user_id=actor, status="success")
    session.commit()
    return {"status": "available" if user else "unavailable", "user_id": user.id if user else None, "display_name": user.display_name if user else None}


@router.post("/tenants/{tenant_id}/memberships/lookup")
async def lookup_account(payload: EmailRequest, request: Request, settings: Annotated[Settings, Depends(get_request_settings)], user: BrowserCurrentUser, access: Reader, session: DatabaseSession) -> dict:
    context = await access()
    await asyncio.to_thread(_limit, session, request, settings, user.id, context.tenant_id, "membership_lookup", 10)
    return await asyncio.to_thread(_lookup, session, context, payload.email, user.id)


def _invite(session: Session, context: TenantContext, email: str, role: MembershipRole, actor: UUID, settings: Settings) -> dict:
    if not settings.frontend_public_origin or (settings.environment in {"staging", "production"} and not settings.frontend_public_origin.startswith("https://")):
        raise ApplicationError("Invitation links unavailable.", code="invitation_link_unavailable", status_code=503)
    check_owner_permissions(context.role, role)
    normalized = normalize_email(email)
    account = session.scalar(select(User).where(User.email == normalized, User.is_active.is_(True)))
    if account is None:
        raise ApplicationError("Invitation unavailable.", code="invitation_unavailable", status_code=409)
    now = datetime.now(timezone.utc)
    pending = session.scalar(select(MembershipInvitation).where(MembershipInvitation.tenant_id == context.tenant_id, MembershipInvitation.email == normalized, MembershipInvitation.status == "pending").with_for_update())
    if pending:
        if pending.expires_at > now:
            raise ApplicationError("Invitation unavailable.", code="invitation_unavailable", status_code=409)
        pending.status = "failed"
        session.flush()
    existing = session.scalar(select(Membership.id).where(Membership.tenant_id == context.tenant_id, Membership.user_id == account.id))
    if existing:
        raise ApplicationError("Invitation unavailable.", code="invitation_unavailable", status_code=409)
    raw = secrets.token_urlsafe(32)
    token = f"{context.tenant_id}.{raw}"
    invitation = MembershipInvitation(tenant_id=context.tenant_id, email=normalized, role=role.value, token_hash=_digest(raw), status="pending", expires_at=now + timedelta(hours=72))
    session.add(invitation)
    session.flush()
    record_event(session, action="membership.invite", resource_type="membership_invitation", resource_id=invitation.id, tenant_id=context.tenant_id, user_id=actor, status="success")
    session.commit()
    return {"status": "created", "url": f"{settings.frontend_public_origin.rstrip('/')}/invitations/accept#token={token}", "expires_at": invitation.expires_at}


@router.post("/tenants/{tenant_id}/memberships/invitations", status_code=202)
async def invite_account(payload: InviteRequest, request: Request, settings: Annotated[Settings, Depends(get_request_settings)], user: BrowserCurrentUser, access: Editor, session: DatabaseSession) -> dict:
    context = await access()
    await asyncio.to_thread(_limit, session, request, settings, user.id, context.tenant_id, "membership_invite", 10)
    context = await access()
    try:
        result = await asyncio.to_thread(
            audited_write,
            session,
            lambda: _invite(session, context, payload.email, payload.role, user.id, settings),
            action="membership.invite",
            resource_type="membership_invitation",
            tenant_id=context.tenant_id,
            user_id=user.id,
        )
    except Exception:
        await asyncio.to_thread(session.rollback)
        raise
    return result


def _accept(session: Session, actor: User, token: str) -> dict:
    try:
        tenant_text, raw = token.split(".", 1)
        tenant_id = UUID(tenant_text)
    except ValueError:
        raise ApplicationError("Invitation unavailable.", code="invitation_unavailable", status_code=404) from None
    set_tenant(session, tenant_id)
    tenant = session.scalar(select(Tenant).where(Tenant.id == tenant_id, Tenant.is_active.is_(True)).with_for_update())
    if tenant is None:
        raise ApplicationError("Invitation unavailable.", code="invitation_unavailable", status_code=404)
    invitation = session.scalar(select(MembershipInvitation).where(MembershipInvitation.tenant_id == tenant_id, MembershipInvitation.token_hash == _digest(raw)).with_for_update())
    if invitation is None or invitation.status != "pending" or invitation.expires_at <= datetime.now(timezone.utc) or invitation.email != normalize_email(actor.email) or not actor.is_active:
        raise ApplicationError("Invitation unavailable.", code="invitation_unavailable", status_code=404)
    active_account = session.scalar(select(User.id).where(User.id == actor.id, User.is_active.is_(True), User.email == invitation.email))
    if active_account is None:
        raise ApplicationError("Invitation unavailable.", code="invitation_unavailable", status_code=404)
    existing = session.scalar(select(Membership.id).where(Membership.tenant_id == tenant_id, Membership.user_id == actor.id))
    if existing:
        raise ApplicationError("Invitation unavailable.", code="invitation_unavailable", status_code=409)
    role = session.scalar(select(Role).where(Role.name == invitation.role))
    membership = Membership(tenant_id=tenant_id, user_id=actor.id, role=role, status="active")
    session.add(membership)
    invitation.status = "accepted"
    invitation.consumed_at = datetime.now(timezone.utc)
    session.flush()
    record_event(session, action="membership.accept", resource_type="membership", resource_id=membership.id, tenant_id=tenant_id, user_id=actor.id, status="success", metadata={"new_role": invitation.role})
    session.commit()
    return {"membership_id": membership.id, "tenant_id": tenant_id, "revision": membership.revision}


@router.post("/membership-invitations/accept")
async def accept_invitation(payload: AcceptRequest, user: BrowserCurrentUser, session: DatabaseSession) -> dict:
    try:
        return await asyncio.to_thread(_accept, session, user, payload.token)
    except Exception:
        await asyncio.to_thread(session.rollback)
        raise
