"""Tenant writes and their transaction boundaries."""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ApplicationError
from app.db.models import Membership, Role, Tenant
from app.tenancy.access import ADMIN, OWNER, require_tenant


def create_tenant(
    session: Session, user_id: UUID, *, name: str, slug: str, description: str | None
) -> Tenant:
    tenant = Tenant(name=name, slug=slug, description=description)
    try:
        owner_id = session.scalars(select(Role.id).where(Role.name == OWNER)).one()
        session.add(tenant)
        session.flush()
        session.add(Membership(user_id=user_id, tenant_id=tenant.id, role_id=owner_id))
        session.commit()
    except Exception as exc:
        session.rollback()
        if isinstance(exc, IntegrityError):
            diagnostic = getattr(exc.orig, "diag", None)
            if getattr(diagnostic, "constraint_name", None) == "uq_tenants_slug":
                raise ApplicationError(
                    "Tenant slug is already in use.",
                    code="tenant_slug_conflict",
                    status_code=409,
                ) from None
        raise
    return tenant


def update_tenant(
    session: Session,
    user_id: UUID,
    tenant_id: UUID,
    *,
    changes: dict[str, str | None],
) -> Tenant:
    tenant = require_tenant(
        session, user_id, tenant_id, roles=(OWNER, ADMIN), for_update=True
    )
    if (name := changes.get("name")) is not None:
        tenant.name = name
    if "description" in changes:
        tenant.description = changes["description"]
    if session.is_modified(tenant):
        tenant.updated_at = datetime.now(timezone.utc)
    session.commit()
    return tenant


def set_tenant_active(
    session: Session, user_id: UUID, tenant_id: UUID, *, active: bool
) -> Tenant:
    tenant = require_tenant(
        session,
        user_id,
        tenant_id,
        roles=(OWNER,),
        allow_inactive_owner=True,
        for_update=True,
    )
    if tenant.is_active != active:
        now = datetime.now(timezone.utc)
        tenant.is_active = active
        tenant.deactivated_at = None if active else now
        tenant.updated_at = now
    session.commit()
    return tenant
