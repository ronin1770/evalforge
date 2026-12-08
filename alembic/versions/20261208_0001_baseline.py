"""Establish the initial EvalForge migration baseline.

Revision ID: 20261208_0001
Revises:
Create Date: 2026-12-08
"""

from collections.abc import Sequence

revision: str = "20261208_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Establish the baseline; domain tables begin in P1-03."""


def downgrade() -> None:
    """Remove the baseline revision marker."""
