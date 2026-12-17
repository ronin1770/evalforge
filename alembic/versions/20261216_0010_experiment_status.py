"""Experiment lifecycle with historical-run backfill.

Revision ID: 20261216_0010
Revises: 20261216_0009
"""

import sqlalchemy as sa

from alembic import op

revision = "20261216_0010"
down_revision = "20261216_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "experiments",
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        schema="evalforge",
    )
    # Existing experiments with runs have history and must not become editable drafts.
    op.execute(
        "UPDATE evalforge.experiments e SET status = 'archived' "
        "WHERE EXISTS (SELECT 1 FROM evalforge.experiment_runs r "
        "WHERE r.tenant_id = e.tenant_id AND r.experiment_id = e.id)"
    )
    op.create_check_constraint(
        "ck_experiments_valid_status",
        "experiments",
        "status IN ('draft', 'active', 'archived')",
        schema="evalforge",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_experiments_valid_status", "experiments", schema="evalforge", type_="check"
    )
    op.drop_column("experiments", "status", schema="evalforge")
