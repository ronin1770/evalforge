"""Transaction-local PostgreSQL context for tenant row-level security."""

from uuid import UUID

from sqlalchemy import event, text
from sqlalchemy.orm import Session


def set_identity(session: Session, user_id: UUID) -> None:
    """Set the authenticated user for this and later transactions in this session."""
    session.info["rls_user_id"] = str(user_id)
    session.execute(
        text("SELECT set_config('evalforge.user_id', :value, true)"),
        {"value": str(user_id)},
    )


def set_tenant(session: Session, tenant_id: UUID) -> None:
    """Set a validated tenant for this and later transactions in this session."""
    session.info["rls_tenant_id"] = str(tenant_id)
    session.execute(
        text("SELECT set_config('evalforge.tenant_id', :value, true)"),
        {"value": str(tenant_id)},
    )


@event.listens_for(Session, "after_begin")
def restore_context(session: Session, transaction: object, connection: object) -> None:
    """Restore context after a commit or rollback; never use session-level GUCs."""
    for key, setting in (("rls_user_id", "user_id"), ("rls_tenant_id", "tenant_id")):
        value = session.info.get(key)
        if value:
            connection.execute(
                text(f"SELECT set_config('evalforge.{setting}', :value, true)"),
                {"value": value},
            )
