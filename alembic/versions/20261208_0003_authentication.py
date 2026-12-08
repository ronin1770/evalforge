"""Add refresh-token family state and shared authentication rate limits.

Revision ID: 20261208_0003
Revises: 20261208_0002
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261208_0003"
down_revision: str | None = "20261208_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "evalforge"


def upgrade() -> None:
    """Add authentication session and rate-limit persistence."""
    op.add_column(
        "refresh_tokens",
        sa.Column("family_id", postgresql.UUID(as_uuid=True), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "refresh_tokens",
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "refresh_tokens",
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        schema=SCHEMA,
    )
    op.execute(
        "UPDATE evalforge.refresh_tokens SET family_id = gen_random_uuid() "
        "WHERE family_id IS NULL"
    )
    op.alter_column("refresh_tokens", "family_id", nullable=False, schema=SCHEMA)
    op.create_index(
        "ix_refresh_tokens_family_id",
        "refresh_tokens",
        ["family_id"],
        schema=SCHEMA,
    )

    op.create_table(
        "auth_rate_limits",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("scope", sa.String(length=32), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="1", nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_auth_rate_limits"),
        sa.UniqueConstraint(
            "scope",
            "key_hash",
            "window_started_at",
            name="uq_auth_rate_window",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_auth_rate_limits_window_started_at",
        "auth_rate_limits",
        ["window_started_at"],
        schema=SCHEMA,
    )


def downgrade() -> None:
    """Remove authentication session and rate-limit persistence."""
    op.drop_table("auth_rate_limits", schema=SCHEMA)
    op.drop_index(
        "ix_refresh_tokens_family_id", table_name="refresh_tokens", schema=SCHEMA
    )
    op.drop_column("refresh_tokens", "created_at", schema=SCHEMA)
    op.drop_column("refresh_tokens", "consumed_at", schema=SCHEMA)
    op.drop_column("refresh_tokens", "family_id", schema=SCHEMA)
