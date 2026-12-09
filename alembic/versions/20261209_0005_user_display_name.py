"""Add an optional display name to global user identities.

Revision ID: 20261209_0005
Revises: 20261209_0004
"""

import sqlalchemy as sa

from alembic import op

revision = "20261209_0005"
down_revision = "20261209_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("display_name", sa.String(255)), schema="evalforge"
    )


def downgrade() -> None:
    op.drop_column("users", "display_name", schema="evalforge")
