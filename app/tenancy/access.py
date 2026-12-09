"""Membership-scoped tenant queries shared by tenant authorization checks."""

from uuid import UUID

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import ApplicationError
from app.db.models import Membership, Role, Tenant

OWNER = "owner"
ADMIN = "admin"


def tenant_memberships(user_id: UUID) -> Select[tuple[Tenant, str]]:
    """Resolve tenant roles from active memberships for the authenticated user."""
    return (
        select(Tenant, Role.name)
        .join(Membership, Membership.tenant_id == Tenant.id)
        .join(Role, Role.id == Membership.role_id)
        .where(Membership.user_id == user_id, Membership.status == "active")
    )


def visible_tenants(user_id: UUID) -> Select[tuple[Tenant, str]]:
    """Include inactive tenant metadata only for active Owners."""
    return tenant_memberships(user_id).where(or_(Tenant.is_active, Role.name == OWNER))


def require_tenant(
    session: Session,
    user_id: UUID,
    tenant_id: UUID,
    *,
    roles: tuple[str, ...] = (),
    allow_inactive_owner: bool = False,
    for_update: bool = False,
) -> Tenant:
    """Check membership, lifecycle and optionally the member's role."""
    query = (
        visible_tenants(user_id)
        if allow_inactive_owner
        else tenant_memberships(user_id).where(Tenant.is_active)
    ).where(Tenant.id == tenant_id)
    if for_update:
        query = query.with_for_update(of=(Tenant, Membership))
    row = session.execute(query).one_or_none()
    if row is None:
        raise ApplicationError(
            "Tenant not found.", code="tenant_not_found", status_code=404
        )
    tenant, role = row
    if roles and role not in roles:
        raise ApplicationError(
            "Insufficient tenant permissions.",
            code="tenant_forbidden",
            status_code=403,
        )
    return tenant
