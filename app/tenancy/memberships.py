"""Tenant-scoped membership queries and writes."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.audit import record_event
from app.core.exceptions import ApplicationError
from app.db.models import Membership, Role, User
from app.tenancy.access import TenantContext, tenant_scoped
from app.tenancy.permissions import MembershipRole, Permission, has_permission


def list_memberships(
    session: Session, context: TenantContext, limit: int, offset: int
) -> list[Membership]:
    query = (
        tenant_scoped(select(Membership), Membership, context)
        .options(joinedload(Membership.role))
        .order_by(Membership.created_at, Membership.id)
        .limit(limit)
        .offset(offset)
    )
    return list(session.scalars(query))


def check_owner_permissions(caller_role: str, *roles: str | None) -> None:
    if MembershipRole.OWNER in roles and not has_permission(
        caller_role, Permission.MANAGE_OWNER_MEMBERSHIPS
    ):
        raise ApplicationError(
            "Only owners can manage owner memberships.",
            code="owner_membership_forbidden",
            status_code=403,
        )


def add_membership(
    session: Session,
    access: TenantContext,
    user_id: UUID,
    role: MembershipRole,
    actor_id: UUID,
) -> Membership:
    tenant_id = access.tenant_id
    check_owner_permissions(access.role, role)
    if (
        session.scalar(select(User.id).where(User.id == user_id, User.is_active))
        is None
    ):
        raise ApplicationError(
            "Active user not found.", code="user_not_found", status_code=404
        )
    if (
        session.scalar(
            select(Membership.id).where(
                Membership.tenant_id == tenant_id, Membership.user_id == user_id
            )
        )
        is not None
    ):
        raise ApplicationError(
            "User already belongs to this tenant.",
            code="membership_conflict",
            status_code=409,
        )
    assigned_role = session.scalars(select(Role).where(Role.name == role.value)).one()
    membership = Membership(
        tenant_id=tenant_id, user_id=user_id, role=assigned_role, status="active"
    )
    session.add(membership)
    session.flush()
    record_event(
        session,
        action="membership.add",
        resource_type="membership",
        resource_id=membership.id,
        tenant_id=tenant_id,
        user_id=actor_id,
        status="success",
        metadata={"new_role": role.value},
    )
    session.commit()
    return membership


def update_membership(
    session: Session,
    access: TenantContext,
    membership_id: UUID,
    *,
    role: MembershipRole | None,
    status: str | None,
    actor_id: UUID,
) -> Membership:
    tenant_id = access.tenant_id
    membership = session.scalar(
        tenant_scoped(select(Membership), Membership, access)
        .options(joinedload(Membership.role))
        .where(Membership.id == membership_id)
    )
    if membership is None:
        raise ApplicationError(
            "Membership not found.", code="membership_not_found", status_code=404
        )
    current_role = membership.role.name
    check_owner_permissions(access.role, current_role, role)
    new_role = role.value if role is not None else current_role
    new_status = status or membership.status
    if (
        current_role == MembershipRole.OWNER
        and membership.status == "active"
        and (new_role != MembershipRole.OWNER or new_status != "active")
    ):
        other_owner = session.scalar(
            select(Membership.id)
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.tenant_id == tenant_id,
                Membership.id != membership_id,
                Membership.role_id == membership.role_id,
                Membership.status == "active",
                User.is_active,
            )
            .limit(1)
        )
        if other_owner is None:
            raise ApplicationError(
                "Tenant must retain an active owner.",
                code="last_active_owner",
                status_code=409,
            )
    if new_status == "active" and (
        new_role == MembershipRole.OWNER or membership.status != "active"
    ):
        if (
            session.scalar(
                select(User.id).where(User.id == membership.user_id, User.is_active)
            )
            is None
        ):
            raise ApplicationError(
                "Active user not found.", code="user_not_found", status_code=404
            )
    if new_role != current_role:
        membership.role = session.scalars(
            select(Role).where(Role.name == new_role)
        ).one()
    old_status = membership.status
    membership.status = new_status
    record_event(
        session,
        action="membership.update",
        resource_type="membership",
        resource_id=membership.id,
        tenant_id=tenant_id,
        user_id=actor_id,
        status="success",
        metadata={
            "old_role": current_role,
            "new_role": new_role,
            "old_status": old_status,
            "new_status": new_status,
        },
    )
    session.commit()
    return membership
