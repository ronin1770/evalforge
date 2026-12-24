"""Record the authoritative time of a manual password reset.

Revision ID: 20261224_0016
Revises: 20261224_0015
"""

import sqlalchemy as sa
from alembic import op

revision = "20261224_0016"
down_revision = "20261224_0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("password_reset_at", sa.DateTime(timezone=True)), schema="evalforge")


def downgrade() -> None:
    op.drop_column("users", "password_reset_at", schema="evalforge")
