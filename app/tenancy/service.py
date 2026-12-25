"""Tenant writes and their transaction boundaries."""

import logging
from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import record_event, record_outcome
from app.core.exceptions import ApplicationError
from app.db.models import Membership, Role, Tenant
from app.db.tenant_context import set_tenant
from app.tenancy.environment_provider_provisioning import (
    provision_eligible_tenant,
    record_provisioning_failure,
)
from app.tenancy.permissions import MembershipRole

LOGGER = logging.getLogger(__name__)


def create_tenant(
    session: Session, user_id: UUID, *, name: str, slug: str, description: str | None
) -> Tenant:
    tenant = Tenant(id=uuid4(), name=name, slug=slug, description=description)
    set_tenant(session, tenant.id)
    try:
        owner_id = session.scalars(
            select(Role.id).where(Role.name == MembershipRole.OWNER.value)
        ).one()
        session.add(tenant)
        session.flush()
        session.add(Membership(user_id=user_id, tenant_id=tenant.id, role_id=owner_id))
        record_event(
            session,
            action="tenant.create",
            resource_type="tenant",
            resource_id=tenant.id,
            tenant_id=tenant.id,
            user_id=user_id,
            status="success",
        )
        session.commit()
    except Exception as exc:
        session.rollback()
        record_outcome(
            session,
            action="tenant.create",
            resource_type="tenant",
            user_id=user_id,
            status="failure",
            metadata={"reason": "creation_failed"},
        )
        if isinstance(exc, IntegrityError):
            diagnostic = getattr(exc.orig, "diag", None)
            if getattr(diagnostic, "constraint_name", None) == "uq_tenants_slug":
                raise ApplicationError(
                    "Tenant slug is already in use.",
                    code="tenant_slug_conflict",
                    status_code=409,
                ) from None
        raise
    if tenant.environment_providers_enabled:
        try:
            provision_eligible_tenant(tenant.id)
        except Exception:
            LOGGER.error(
                "Environment provider onboarding failed for tenant %s", tenant.id
            )
            record_provisioning_failure(tenant.id)
    return tenant


def update_tenant(
    session: Session,
    tenant: Tenant,
    *,
    changes: dict[str, str | None],
    user_id: UUID,
) -> Tenant:
    if (name := changes.get("name")) is not None:
        tenant.name = name
    if "description" in changes:
        tenant.description = changes["description"]
    if session.is_modified(tenant):
        tenant.updated_at = datetime.now(timezone.utc)
    record_event(
        session,
        action="tenant.update",
        resource_type="tenant",
        resource_id=tenant.id,
        tenant_id=tenant.id,
        user_id=user_id,
        status="success",
    )
    session.commit()
    return tenant


def set_tenant_active(
    session: Session, tenant: Tenant, *, active: bool, user_id: UUID
) -> Tenant:
    if tenant.is_active != active:
        now = datetime.now(timezone.utc)
        tenant.is_active = active
        tenant.deactivated_at = None if active else now
        tenant.updated_at = now
    record_event(
        session,
        action="tenant.reactivate" if active else "tenant.deactivate",
        resource_type="tenant",
        resource_id=tenant.id,
        tenant_id=tenant.id,
        user_id=user_id,
        status="success",
    )
    session.commit()
    return tenant
