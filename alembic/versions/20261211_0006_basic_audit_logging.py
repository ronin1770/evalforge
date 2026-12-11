"""Complete audit event status and preserve historical identifiers.

Revision ID: 20261211_0006
Revises: 20261209_0005
"""

import sqlalchemy as sa

from alembic import op

revision = "20261211_0006"
down_revision = "20261209_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "audit_logs",
        sa.Column("status", sa.String(16), nullable=False, server_default="success"),
        schema="evalforge",
    )
    op.create_check_constraint(
        "valid_status",
        "audit_logs",
        "status IN ('success', 'failure', 'denied')",
        schema="evalforge",
    )
    op.drop_constraint(
        "fk_audit_logs_tenant_id_tenants",
        "audit_logs",
        schema="evalforge",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_audit_logs_user_id_users",
        "audit_logs",
        schema="evalforge",
        type_="foreignkey",
    )


def downgrade() -> None:
    op.create_foreign_key(
        "fk_audit_logs_tenant_id_tenants",
        "audit_logs",
        "tenants",
        ["tenant_id"],
        ["id"],
        source_schema="evalforge",
        referent_schema="evalforge",
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_audit_logs_user_id_users",
        "audit_logs",
        "users",
        ["user_id"],
        ["id"],
        source_schema="evalforge",
        referent_schema="evalforge",
        ondelete="SET NULL",
    )
    op.drop_constraint(
        "ck_audit_logs_valid_status", "audit_logs", schema="evalforge", type_="check"
    )
    op.drop_column("audit_logs", "status", schema="evalforge")
