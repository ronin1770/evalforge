# ruff: noqa: E501
"""Rubrics, blind evaluation tasks, drafts, and submissions.

Revision ID: 20261219_0013
Revises: 20261218_0012
"""

from collections.abc import Sequence

from alembic import op
from app.db.models.evaluation import (
    EvaluationAssignment,
    EvaluationDraft,
    EvaluationSubmission,
    EvaluationTask,
    Rubric,
    RubricVersion,
)

revision: str = "20261219_0013"
down_revision: str | None = "20261218_0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    Rubric,
    RubricVersion,
    EvaluationAssignment,
    EvaluationTask,
    EvaluationDraft,
    EvaluationSubmission,
)


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_model_responses_tenant_id",
        "model_responses",
        ["tenant_id", "id"],
        schema="evalforge",
    )
    for model in TABLES:
        model.__table__.create(bind=op.get_bind())
    op.execute("""
        CREATE FUNCTION evalforge.reject_evaluation_immutable_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$ BEGIN
          RAISE EXCEPTION 'published evaluation records are immutable';
        END $$
    """)
    for table in ("rubric_versions", "evaluation_submissions"):
        op.execute(
            f"CREATE TRIGGER reject_immutable BEFORE UPDATE ON evalforge.{table} FOR EACH ROW EXECUTE FUNCTION evalforge.reject_evaluation_immutable_mutation()"
        )
    user = "NULLIF(current_setting('evalforge.user_id', true), '')::uuid"
    tenant = "NULLIF(current_setting('evalforge.tenant_id', true), '')::uuid"
    manager = (
        "EXISTS (SELECT 1 FROM evalforge.memberships m JOIN evalforge.roles r ON r.id=m.role_id "
        f"WHERE m.tenant_id={tenant} AND m.user_id={user} AND m.status='active' "
        "AND r.name IN ('owner','admin'))"
    )
    op.execute("""
        CREATE FUNCTION evalforge.protect_evaluation_snapshot() RETURNS trigger
        LANGUAGE plpgsql AS $$ BEGIN
          IF TG_TABLE_NAME = 'evaluation_tasks' THEN
            IF ROW(NEW.tenant_id, NEW.assignment_id, NEW.response_id,
                   NEW.reviewer_id, NEW.presentation_ordinal, NEW.neutral_label,
                   NEW.prompt, NEW.context, NEW.response_text)
               IS DISTINCT FROM
               ROW(OLD.tenant_id, OLD.assignment_id, OLD.response_id,
                   OLD.reviewer_id, OLD.presentation_ordinal, OLD.neutral_label,
                   OLD.prompt, OLD.context, OLD.response_text) THEN
              RAISE EXCEPTION 'evaluation task snapshot is immutable';
            END IF;
          ELSIF TG_TABLE_NAME = 'evaluation_assignments' THEN
            IF ROW(NEW.tenant_id, NEW.run_id, NEW.rubric_version_id, NEW.created_by)
               IS DISTINCT FROM
               ROW(OLD.tenant_id, OLD.run_id, OLD.rubric_version_id, OLD.created_by) THEN
              RAISE EXCEPTION 'evaluation assignment pins are immutable';
            END IF;
          END IF;
          RETURN NEW;
        END $$
    """)
    for table in ("evaluation_tasks", "evaluation_assignments"):
        op.execute(
            f"CREATE TRIGGER protect_snapshot BEFORE UPDATE ON evalforge.{table} FOR EACH ROW EXECUTE FUNCTION evalforge.protect_evaluation_snapshot()"
        )
    for table in ("rubrics", "rubric_versions", "evaluation_assignments"):
        op.execute(f"ALTER TABLE evalforge.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE evalforge.{table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY manager_access ON evalforge.{table} FOR ALL TO evalforge_app USING (tenant_id={tenant} AND {manager}) WITH CHECK (tenant_id={tenant} AND {manager})"
        )
    op.execute(
        f"CREATE POLICY reviewer_assignment_read ON evalforge.evaluation_assignments FOR SELECT TO evalforge_app USING (tenant_id={tenant} AND EXISTS (SELECT 1 FROM evalforge.evaluation_tasks t WHERE t.tenant_id={tenant} AND t.assignment_id=evaluation_assignments.id AND t.reviewer_id={user} AND t.state IN ('pending','submitted')))"
    )
    op.execute(
        f"CREATE POLICY reviewer_assignment_update ON evalforge.evaluation_assignments FOR UPDATE TO evalforge_app USING (tenant_id={tenant} AND EXISTS (SELECT 1 FROM evalforge.evaluation_tasks t WHERE t.tenant_id={tenant} AND t.assignment_id=evaluation_assignments.id AND t.reviewer_id={user} AND t.state='submitted')) WITH CHECK (tenant_id={tenant})"
    )
    op.execute(
        f"CREATE POLICY reviewer_version_read ON evalforge.rubric_versions FOR SELECT TO evalforge_app USING (tenant_id={tenant} AND EXISTS (SELECT 1 FROM evalforge.evaluation_assignments a JOIN evalforge.evaluation_tasks t ON t.assignment_id=a.id AND t.tenant_id=a.tenant_id WHERE a.tenant_id={tenant} AND a.rubric_version_id=rubric_versions.id AND t.reviewer_id={user} AND t.state IN ('pending','submitted')))"
    )
    for table in ("evaluation_tasks", "evaluation_drafts", "evaluation_submissions"):
        op.execute(f"ALTER TABLE evalforge.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE evalforge.{table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY manager_tasks ON evalforge.evaluation_tasks FOR ALL TO evalforge_app USING (tenant_id={tenant} AND {manager}) WITH CHECK (tenant_id={tenant} AND {manager})"
    )
    op.execute(
        f"CREATE POLICY reviewer_tasks ON evalforge.evaluation_tasks FOR SELECT TO evalforge_app USING (tenant_id={tenant} AND reviewer_id={user} AND state IN ('pending','submitted') AND EXISTS (SELECT 1 FROM evalforge.memberships m WHERE m.tenant_id={tenant} AND m.user_id={user} AND m.status='active'))"
    )
    op.execute(
        f"CREATE POLICY reviewer_task_update ON evalforge.evaluation_tasks FOR UPDATE TO evalforge_app USING (tenant_id={tenant} AND reviewer_id={user} AND state IN ('pending','submitted')) WITH CHECK (tenant_id={tenant} AND reviewer_id={user} AND state='submitted')"
    )
    for table, actor in (
        ("evaluation_drafts", "author_id"),
        ("evaluation_submissions", "author_id"),
    ):
        own = f"tenant_id={tenant} AND {actor}={user} AND EXISTS (SELECT 1 FROM evalforge.memberships m WHERE m.tenant_id={tenant} AND m.user_id={user} AND m.status='active')"
        pending_guard = (
            f" AND EXISTS (SELECT 1 FROM evalforge.evaluation_tasks t "
            f"WHERE t.id=task_id AND t.tenant_id={tenant} "
            f"AND t.reviewer_id={user} AND t.state='pending')"
            if table == "evaluation_drafts"
            else ""
        )
        op.execute(
            f"CREATE POLICY own_read ON evalforge.{table} FOR SELECT "
            f"TO evalforge_app USING ({own}{pending_guard})"
        )
        op.execute(
            f"CREATE POLICY own_insert ON evalforge.{table} FOR INSERT "
            f"TO evalforge_app WITH CHECK ({own}{pending_guard})"
        )
        if table == "evaluation_drafts":
            op.execute(
                f"CREATE POLICY own_update ON evalforge.{table} FOR UPDATE TO evalforge_app USING ({own} AND EXISTS (SELECT 1 FROM evalforge.evaluation_tasks t WHERE t.id=task_id AND t.tenant_id={tenant} AND t.reviewer_id={user} AND t.state='pending')) WITH CHECK ({own}{pending_guard})"
            )
    # The explicit grants support installations without configured default privileges.
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON evalforge.rubrics, evalforge.evaluation_assignments, evalforge.evaluation_tasks, evalforge.evaluation_drafts TO evalforge_app"
    )
    op.execute(
        "REVOKE DELETE ON evalforge.rubrics, evalforge.rubric_versions, evalforge.evaluation_assignments, evalforge.evaluation_tasks, evalforge.evaluation_drafts, evalforge.evaluation_submissions FROM evalforge_app"
    )
    op.execute(
        "REVOKE UPDATE ON evalforge.rubric_versions, evalforge.evaluation_submissions FROM evalforge_app"
    )
    op.execute(
        "GRANT SELECT, INSERT ON evalforge.rubric_versions, evalforge.evaluation_submissions TO evalforge_app"
    )


def downgrade() -> None:
    op.execute(
        "DROP POLICY reviewer_assignment_read ON evalforge.evaluation_assignments"
    )
    op.execute(
        "DROP POLICY reviewer_assignment_update ON evalforge.evaluation_assignments"
    )
    op.execute("DROP POLICY reviewer_version_read ON evalforge.rubric_versions")
    for model in reversed(TABLES):
        model.__table__.drop(bind=op.get_bind())
    op.execute("DROP FUNCTION evalforge.reject_evaluation_immutable_mutation()")
    op.execute("DROP FUNCTION evalforge.protect_evaluation_snapshot()")
    op.drop_constraint(
        "uq_model_responses_tenant_id",
        "model_responses",
        schema="evalforge",
        type_="unique",
    )
