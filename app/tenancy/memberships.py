"""Tenant-scoped membership queries and writes."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import ApplicationError
from app.db.models import Membership, Role, Tenant, User
from app.tenancy.access import ADMIN, OWNER, require_tenant, tenant_memberships

MANAGERS = (OWNER, ADMIN)


def list_memberships(
    session: Session, caller_id: UUID, tenant_id: UUID, limit: int, offset: int
) -> list[Membership]:
    require_tenant(session, caller_id, tenant_id, roles=MANAGERS)
    query = (
        select(Membership)
        .options(joinedload(Membership.role))
        .where(Membership.tenant_id == tenant_id)
        .order_by(Membership.created_at, Membership.id)
        .limit(limit)
        .offset(offset)
    )
    return list(session.scalars(query))


def lock_membership_management(
    session: Session, caller_id: UUID, tenant_id: UUID
) -> str:
    require_tenant(session, caller_id, tenant_id, roles=MANAGERS)
    # Serialize membership changes and tenant lifecycle writes on the tenant row.
    session.scalar(select(Tenant.id).where(Tenant.id == tenant_id).with_for_update())
    # A different transaction may have changed the caller's role while we waited.
    row = session.execute(
        tenant_memberships(caller_id).where(Tenant.id == tenant_id, Tenant.is_active)
    ).one_or_none()
    if row is None:
        raise ApplicationError(
            "Tenant not found.", code="tenant_not_found", status_code=404
        )
    if row[1] not in MANAGERS:
        raise ApplicationError(
            "Insufficient tenant permissions.",
            code="tenant_forbidden",
            status_code=403,
        )
    return row[1]


def check_owner_permissions(caller_role: str, *roles: str | None) -> None:
    if caller_role == ADMIN and OWNER in roles:
        raise ApplicationError(
            "Only owners can manage owner memberships.",
            code="owner_membership_forbidden",
            status_code=403,
        )


def add_membership(
    session: Session, caller_id: UUID, tenant_id: UUID, user_id: UUID, role: str
) -> Membership:
    caller_role = lock_membership_management(session, caller_id, tenant_id)
    check_owner_permissions(caller_role, role)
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
    assigned_role = session.scalars(select(Role).where(Role.name == role)).one()
    membership = Membership(
        tenant_id=tenant_id, user_id=user_id, role=assigned_role, status="active"
    )
    session.add(membership)
    session.commit()
    return membership


def update_membership(
    session: Session,
    caller_id: UUID,
    tenant_id: UUID,
    membership_id: UUID,
    *,
    role: str | None,
    status: str | None,
) -> Membership:
    caller_role = lock_membership_management(session, caller_id, tenant_id)
    membership = session.scalar(
        select(Membership)
        .options(joinedload(Membership.role))
        .where(Membership.tenant_id == tenant_id, Membership.id == membership_id)
    )
    if membership is None:
        raise ApplicationError(
            "Membership not found.", code="membership_not_found", status_code=404
        )
    current_role = membership.role.name
    check_owner_permissions(caller_role, current_role, role)
    new_role = role or current_role
    new_status = status or membership.status
    if (
        current_role == OWNER
        and membership.status == "active"
        and (new_role != OWNER or new_status != "active")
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
    if new_status == "active" and (new_role == OWNER or membership.status != "active"):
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
    membership.status = new_status
    session.commit()
    return membership
