"""Resolve and authorize active tenant memberships."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from app.audit import record_outcome
from app.core.exceptions import ApplicationError
from app.db.models import Membership, Role, Tenant
from app.db.tenant_context import set_tenant
from app.tenancy.permissions import ROLE_PERMISSIONS, Permission, has_permission


@dataclass(frozen=True)
class TenantContext:
    """Validated tenant selection and current role for one request."""

    tenant: Tenant
    role: str

    @property
    def tenant_id(self) -> UUID:
        return self.tenant.id


def tenant_scoped(query: Select, model: type, context: TenantContext) -> Select:
    """Constrain a tenant-owned model query with validated tenant context."""
    tenant_column = getattr(model, "tenant_id", None)
    if tenant_column is None:
        raise TypeError(f"{model.__name__} is not tenant-owned")
    return query.where(tenant_column == context.tenant_id)


def tenant_memberships(user_id: UUID) -> Select[tuple[Tenant, str]]:
    return (
        select(Tenant, Role.name)
        .join(Membership, Membership.tenant_id == Tenant.id)
        .join(Role, Role.id == Membership.role_id)
        .where(Membership.user_id == user_id, Membership.status == "active")
    )


def visible_tenants(user_id: UUID) -> Select[tuple[Tenant, str]]:
    readers = [
        role
        for role in ROLE_PERMISSIONS
        if has_permission(role, Permission.READ_TENANT)
    ]
    inactive_readers = [
        role
        for role in ROLE_PERMISSIONS
        if has_permission(role, Permission.READ_INACTIVE_TENANT)
    ]
    return tenant_memberships(user_id).where(
        Role.name.in_(readers), or_(Tenant.is_active, Role.name.in_(inactive_readers))
    )


def require_tenant(
    session: Session,
    user_id: UUID,
    tenant_id: UUID,
    *,
    permission: Permission,
    allow_inactive: bool = False,
    for_update: bool = False,
) -> TenantContext:
    """Authorize a tenant action and serialize writes on the tenant row."""
    query = tenant_memberships(user_id).where(Tenant.id == tenant_id)
    if not allow_inactive:
        query = query.where(Tenant.is_active)

    def check_access() -> TenantContext:
        row = session.execute(query).one_or_none()
        if row is not None:
            tenant, role = row
            if tenant.is_active or has_permission(
                role, Permission.READ_INACTIVE_TENANT
            ):
                if has_permission(role, permission):
                    return TenantContext(tenant, role)
                session.rollback()
                record_outcome(
                    session,
                    action="access." + permission.value,
                    resource_type="tenant",
                    resource_id=tenant_id,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    status="denied",
                    metadata={"reason": "insufficient_permission"},
                )
                raise ApplicationError(
                    "Insufficient tenant permissions.",
                    code="tenant_forbidden",
                    status_code=403,
                )
        session.rollback()
        record_outcome(
            session,
            action="access." + permission.value,
            resource_type="tenant",
            user_id=user_id,
            status="denied",
            metadata={"reason": "tenant_inaccessible"},
        )
        raise ApplicationError(
            "Tenant not found.", code="tenant_not_found", status_code=404
        )

    access = check_access()
    if for_update:
        session.scalar(
            select(Tenant.id).where(Tenant.id == tenant_id).with_for_update()
        )
        # Re-read access and tenant state after waiting for concurrent writes.
        query = query.execution_options(populate_existing=True)
        access = check_access()
    set_tenant(session, tenant_id)
    return access
