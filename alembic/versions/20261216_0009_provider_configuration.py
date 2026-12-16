"""Provider configuration defaults without inventing legacy model IDs.

Revision ID: 20261216_0009
Revises: 20261212_0008
"""

import sqlalchemy as sa

from alembic import op

revision = "20261216_0009"
down_revision = "20261212_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    table = "provider_configurations"
    schema = "evalforge"
    op.add_column(table, sa.Column("model", sa.String(255)), schema=schema)
    op.add_column(table, sa.Column("temperature", sa.Float()), schema=schema)
    op.add_column(table, sa.Column("max_output_tokens", sa.Integer()), schema=schema)
    op.add_column(table, sa.Column("timeout_seconds", sa.Float()), schema=schema)
    op.add_column(
        table,
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        schema=schema,
    )
    op.create_check_constraint(
        "ck_provider_configurations_model_nonblank",
        table,
        "model IS NULL OR length(btrim(model)) > 0",
        schema=schema,
    )
    op.create_check_constraint(
        "ck_provider_configurations_max_output_tokens_positive",
        table,
        "max_output_tokens IS NULL OR max_output_tokens > 0",
        schema=schema,
    )
    op.create_check_constraint(
        "ck_provider_configurations_temperature_valid",
        table,
        "temperature IS NULL OR (temperature >= 0 AND temperature <= 2)",
        schema=schema,
    )
    op.create_check_constraint(
        "ck_provider_configurations_timeout_seconds_positive",
        table,
        "timeout_seconds IS NULL OR "
        "(timeout_seconds > 0 AND timeout_seconds < 'Infinity'::double precision)",
        schema=schema,
    )


def downgrade() -> None:
    table = "provider_configurations"
    schema = "evalforge"
    for name in (
        "timeout_seconds_positive",
        "temperature_valid",
        "max_output_tokens_positive",
        "model_nonblank",
    ):
        op.drop_constraint(
            f"ck_provider_configurations_{name}", table, schema=schema, type_="check"
        )
    for column in (
        "is_active",
        "timeout_seconds",
        "max_output_tokens",
        "temperature",
        "model",
    ):
        op.drop_column(table, column, schema=schema)
