"""Append-only audit writes with deliberately limited event metadata."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.audit_log import AuditLog
from app.db.tenant_context import set_identity, set_tenant

_ALLOWED_METADATA = frozenset(
    {
        "reason",
        "old_role",
        "new_role",
        "old_status",
        "new_status",
        "format",
        "total_records",
        "imported_records",
        "invalid_records",
        "exported_records",
        "changed_fields",
        "old_reviewer_id",
        "new_reviewer_id",
        "reassignment_reason",
    }
)
_STATUSES = frozenset({"success", "failure", "denied"})
_REASONS = frozenset(
    {
        "invalid_credentials",
        "email_conflict",
        "creation_failed",
        "insufficient_permission",
        "tenant_inaccessible",
        "operation_denied",
        "operation_failed",
    }
)
_ROLES = frozenset({"owner", "admin", "evaluator", "viewer"})
_MEMBERSHIP_STATUSES = frozenset({"invited", "active", "suspended"})
_PROVIDER_FIELDS = frozenset(
    {
        "name",
        "model",
        "temperature",
        "max_output_tokens",
        "timeout_seconds",
        "is_active",
        "api_key",
    }
)


def _valid_uuid(value: str) -> bool:
    try:
        UUID(value)
        return True
    except ValueError:
        return False


def record_event(
    session: Session,
    *,
    action: str,
    resource_type: str,
    status: str,
    tenant_id: UUID | None = None,
    user_id: UUID | None = None,
    resource_id: UUID | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> AuditLog:
    """Stage an event in the caller's transaction; only the caller commits it."""
    if status not in _STATUSES:
        raise ValueError("Invalid audit status")
    extra = dict(metadata or {})
    allowed_values = {
        "reason": _REASONS,
        "old_role": _ROLES,
        "new_role": _ROLES,
        "old_status": _MEMBERSHIP_STATUSES,
        "new_status": _MEMBERSHIP_STATUSES,
    }
    if extra.keys() - _ALLOWED_METADATA or any(
        (
            value not in allowed_values[key]
            if key in allowed_values
            else value not in {"csv", "json"}
            if key == "format"
            else not isinstance(value, list)
            or not value
            or any(field not in _PROVIDER_FIELDS for field in value)
            if key == "changed_fields"
            else not isinstance(value, str) or len(value) > 1000
            if key == "reassignment_reason"
            else not isinstance(value, str) or not _valid_uuid(value)
            if key in {"old_reviewer_id", "new_reviewer_id"}
            else not isinstance(value, int) or isinstance(value, bool) or value < 0
        )
        for key, value in extra.items()
    ):
        raise ValueError("Audit metadata contains an unsupported field or value")
    event = AuditLog(
        action=action,
        resource_type=resource_type,
        status=status,
        tenant_id=tenant_id,
        user_id=user_id,
        resource_id=resource_id,
        event_metadata=extra,
    )
    session.add(event)
    return event


def record_outcome(session: Session, **event: Any) -> None:
    """Persist a failed or denied event outside the business transaction."""
    bind = session.get_bind()
    with Session(bind) as audit_session:
        if event.get("user_id") is not None:
            set_identity(audit_session, event["user_id"])
        if event.get("tenant_id") is not None:
            set_tenant(audit_session, event["tenant_id"])
        record_event(audit_session, **event)
        audit_session.commit()


def tenant_events(context: object):
    """Constrain audit reads to a validated tenant context."""
    from app.tenancy.access import TenantContext, tenant_scoped

    if not isinstance(context, TenantContext):
        raise TypeError("Validated tenant context required")
    return tenant_scoped(select(AuditLog), AuditLog, context)


def audited_write(
    session: Session,
    operation: Callable[[], Any],
    *,
    action: str,
    resource_type: str,
    tenant_id: UUID | None,
    user_id: UUID | None,
    resource_id: UUID | None = None,
) -> Any:
    """Run a business write and persist its failed outcome after rollback."""
    from app.core.exceptions import ApplicationError

    try:
        return operation()
    except Exception as exc:
        session.rollback()
        denied = isinstance(exc, ApplicationError) and exc.status_code == 403
        record_outcome(
            session,
            action=action,
            resource_type=resource_type,
            tenant_id=tenant_id,
            user_id=user_id,
            resource_id=resource_id,
            status="denied" if denied else "failure",
            metadata={"reason": "operation_denied" if denied else "operation_failed"},
        )
        raise
