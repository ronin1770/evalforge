"""Persist operator-controlled eligibility for environment providers.

Revision ID: 20261225_0018
Revises: 20261225_0017
"""

import sqlalchemy as sa

from alembic import op

revision = "20261225_0018"
down_revision = "20261225_0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tenants",
        sa.Column(
            "environment_providers_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        schema="evalforge",
    )
    op.execute(
        "CREATE POLICY environment_provision_failure_audit ON evalforge.audit_logs "
        "FOR INSERT TO evalforge_owner WITH CHECK "
        "(action = 'provider_configuration.provision_failed' "
        "AND resource_type = 'tenant' AND status = 'failure')"
    )
    op.execute(
        "CREATE POLICY environment_eligibility_operator_update ON evalforge.tenants "
        "FOR UPDATE TO evalforge_owner "
        "USING (id = NULLIF(current_setting('evalforge.tenant_id', true), '')::uuid) "
        "WITH CHECK (id = NULLIF(current_setting("
        "'evalforge.tenant_id', true), '')::uuid)"
    )


def downgrade() -> None:
    op.execute(
        "DROP POLICY environment_eligibility_operator_update ON evalforge.tenants"
    )
    op.execute(
        "DROP POLICY environment_provision_failure_audit ON evalforge.audit_logs"
    )
    op.drop_column("tenants", "environment_providers_enabled", schema="evalforge")
