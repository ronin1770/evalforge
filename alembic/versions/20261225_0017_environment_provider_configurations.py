"""Allow tenant configurations to reference environment credentials.

Revision ID: 20261225_0017
Revises: 20261224_0016
"""

import sqlalchemy as sa

from alembic import op

revision = "20261225_0017"
down_revision = "20261224_0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    table = "provider_configurations"
    schema = "evalforge"
    op.add_column(
        table,
        sa.Column(
            "credential_source", sa.String(20), nullable=False, server_default="stored"
        ),
        schema=schema,
    )
    op.alter_column(table, "encrypted_credentials", nullable=True, schema=schema)
    op.drop_constraint(
        op.f("ck_provider_configurations_credentials_present"),
        table,
        schema=schema,
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_provider_configurations_credential_source_valid"),
        table,
        "(credential_source = 'stored' AND encrypted_credentials IS NOT NULL "
        "AND octet_length(encrypted_credentials) > 0) OR "
        "(credential_source = 'environment' AND encrypted_credentials IS NULL)",
        schema=schema,
    )
    op.create_index(
        "uq_provider_configurations_environment_provider",
        table,
        ["tenant_id", "provider_id"],
        unique=True,
        schema=schema,
        postgresql_where=sa.text("credential_source = 'environment'"),
    )
    # The operator CLI sets this non-login owner role. FORCE RLS still applies.
    op.execute(
        "CREATE POLICY environment_provision_tenant_read ON evalforge.tenants "
        "FOR SELECT TO evalforge_owner USING (true)"
    )
    op.execute(
        "CREATE POLICY environment_provision_configuration ON "
        "evalforge.provider_configurations FOR ALL TO evalforge_owner "
        "USING (credential_source = 'environment') "
        "WITH CHECK (credential_source = 'environment')"
    )
    op.execute(
        "CREATE POLICY environment_provision_audit ON evalforge.audit_logs "
        "FOR INSERT TO evalforge_owner WITH CHECK "
        "(action IN ('provider_configuration.provision', "
        "'provider_configuration.provision_update'))"
    )


def downgrade() -> None:
    table = "provider_configurations"
    schema = "evalforge"
    count = op.get_bind().scalar(
        sa.text(
            "SELECT count(*) FROM evalforge.provider_configurations "
            "WHERE credential_source = 'environment'"
        )
    )
    if count:
        raise RuntimeError("Remove environment-backed configurations before downgrade")
    op.execute("DROP POLICY environment_provision_audit ON evalforge.audit_logs")
    op.execute(
        "DROP POLICY environment_provision_configuration "
        "ON evalforge.provider_configurations"
    )
    op.execute("DROP POLICY environment_provision_tenant_read ON evalforge.tenants")
    op.drop_index(
        "uq_provider_configurations_environment_provider",
        table_name=table,
        schema=schema,
    )
    op.drop_constraint(
        op.f("ck_provider_configurations_credential_source_valid"),
        table,
        schema=schema,
        type_="check",
    )
    op.alter_column(table, "encrypted_credentials", nullable=False, schema=schema)
    op.drop_column(table, "credential_source", schema=schema)
    op.create_check_constraint(
        op.f("ck_provider_configurations_credentials_present"),
        table,
        "octet_length(encrypted_credentials) > 0",
        schema=schema,
    )
