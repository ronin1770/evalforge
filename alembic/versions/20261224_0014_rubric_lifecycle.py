# ruff: noqa: E501
"""P3-11 rubric lifecycle and publication replay storage.

Revision ID: 20261224_0014
Revises: 20261219_0013
"""

import sqlalchemy as sa

from alembic import op

revision = "20261224_0014"
down_revision = "20261219_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 0013 builds tables from current ORM metadata, so clean and upgraded databases differ.
    op.execute(
        "ALTER TABLE evalforge.rubrics ADD COLUMN IF NOT EXISTS status varchar(20) NOT NULL DEFAULT 'active'"
    )
    op.create_check_constraint(
        "ck_rubrics_status",
        "rubrics",
        "status IN ('active','archived')",
        schema="evalforge",
    )
    op.create_table(
        "rubric_publish_idempotency",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("rubric_id", sa.UUID(), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("version_id", sa.UUID(), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "rubric_id", "key_hash"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "rubric_id"],
            ["evalforge.rubrics.tenant_id", "evalforge.rubrics.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "version_id"],
            ["evalforge.rubric_versions.tenant_id", "evalforge.rubric_versions.id"],
            ondelete="RESTRICT",
        ),
        schema="evalforge",
    )
    op.execute(
        "ALTER TABLE evalforge.rubric_publish_idempotency ENABLE ROW LEVEL SECURITY"
    )
    op.execute(
        "ALTER TABLE evalforge.rubric_publish_idempotency FORCE ROW LEVEL SECURITY"
    )
    tenant = "NULLIF(current_setting('evalforge.tenant_id', true), '')::uuid"
    user = "NULLIF(current_setting('evalforge.user_id', true), '')::uuid"
    manager = f"EXISTS (SELECT 1 FROM evalforge.memberships m JOIN evalforge.roles r ON r.id=m.role_id WHERE m.tenant_id={tenant} AND m.user_id={user} AND m.status='active' AND r.name IN ('owner','admin'))"
    member = f"EXISTS (SELECT 1 FROM evalforge.memberships m WHERE m.tenant_id={tenant} AND m.user_id={user} AND m.status='active')"
    op.execute(
        f"CREATE POLICY manager_access ON evalforge.rubric_publish_idempotency FOR ALL TO evalforge_app USING (tenant_id={tenant} AND {manager}) WITH CHECK (tenant_id={tenant} AND {manager})"
    )
    op.execute(
        f"CREATE POLICY published_member_read ON evalforge.rubric_versions FOR SELECT TO evalforge_app USING (tenant_id={tenant} AND {member})"
    )
    op.execute(
        "GRANT SELECT, INSERT ON evalforge.rubric_publish_idempotency TO evalforge_app"
    )


def downgrade() -> None:
    op.execute("DROP POLICY published_member_read ON evalforge.rubric_versions")
    op.drop_table("rubric_publish_idempotency", schema="evalforge")
    op.drop_constraint("ck_rubrics_status", "rubrics", schema="evalforge")
    op.drop_column("rubrics", "status", schema="evalforge")
