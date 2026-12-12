"""Dataset lifecycle and creator tracking.

Revision ID: 20261212_0008
Revises: 20261211_0007
"""

import sqlalchemy as sa

from alembic import op

revision = "20261212_0008"
down_revision = "20261211_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "datasets",
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        schema="evalforge",
    )
    op.add_column(
        "datasets",
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        schema="evalforge",
    )
    op.add_column("datasets", sa.Column("created_by", sa.UUID()), schema="evalforge")
    op.create_check_constraint(
        "ck_datasets_valid_status",
        "datasets",
        "status IN ('active', 'archived')",
        schema="evalforge",
    )
    op.create_foreign_key(
        "fk_datasets_created_by_users",
        "datasets",
        "users",
        ["created_by"],
        ["id"],
        source_schema="evalforge",
        referent_schema="evalforge",
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_datasets_created_by_users",
        "datasets",
        schema="evalforge",
        type_="foreignkey",
    )
    op.drop_constraint(
        "ck_datasets_valid_status", "datasets", schema="evalforge", type_="check"
    )
    for column in ("created_by", "archived_at", "status"):
        op.drop_column("datasets", column, schema="evalforge")
