"""Add tenant metadata and lifecycle timestamps.

Revision ID: 20261209_0004
Revises: 20261208_0003
"""

import sqlalchemy as sa

from alembic import op

revision = "20261209_0004"
down_revision = "20261208_0003"
branch_labels = None
depends_on = None

SCHEMA = "evalforge"


def upgrade() -> None:
    op.add_column("tenants", sa.Column("description", sa.Text()), schema=SCHEMA)
    op.add_column(
        "tenants",
        sa.Column("deactivated_at", sa.DateTime(timezone=True)),
        schema=SCHEMA,
    )
    # Existing inactive rows have no recorded transition time.
    op.execute(
        "UPDATE evalforge.tenants SET deactivated_at = updated_at WHERE NOT is_active"
    )
    op.create_check_constraint(
        op.f("ck_tenants_lifecycle_timestamp"),
        "tenants",
        "is_active = (deactivated_at IS NULL)",
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_tenants_lifecycle_timestamp"), "tenants", type_="check", schema=SCHEMA
    )
    op.drop_column("tenants", "deactivated_at", schema=SCHEMA)
    op.drop_column("tenants", "description", schema=SCHEMA)
