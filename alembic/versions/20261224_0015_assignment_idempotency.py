# ruff: noqa: E501
"""Store assignment creation replay keys on canonical assignments.

Revision ID: 20261224_0015
Revises: 20261224_0014
"""

from alembic import op

revision = "20261224_0015"
down_revision = "20261224_0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE evalforge.evaluation_tasks ADD COLUMN IF NOT EXISTS rubric_version_id uuid"
    )
    op.execute("""UPDATE evalforge.evaluation_tasks t SET rubric_version_id=a.rubric_version_id
        FROM evalforge.evaluation_assignments a
        WHERE t.tenant_id=a.tenant_id AND t.assignment_id=a.id
          AND t.rubric_version_id IS NULL""")
    op.execute(
        "ALTER TABLE evalforge.evaluation_tasks ALTER COLUMN rubric_version_id SET NOT NULL"
    )
    op.execute("DROP INDEX IF EXISTS evalforge.uq_evaluation_tasks_current_response")
    op.execute("""CREATE UNIQUE INDEX uq_evaluation_tasks_current_response
        ON evalforge.evaluation_tasks (tenant_id, response_id, rubric_version_id)
        WHERE state IN ('pending','submitted')""")
    op.execute("""ALTER TABLE evalforge.evaluation_tasks
        DROP CONSTRAINT IF EXISTS fk_evaluation_tasks_tenant_id_rubric_versions""")
    op.execute("""ALTER TABLE evalforge.evaluation_tasks
        ADD CONSTRAINT fk_evaluation_tasks_rubric_version
        FOREIGN KEY (tenant_id, rubric_version_id)
        REFERENCES evalforge.rubric_versions (tenant_id, id)""")
    op.execute("""CREATE OR REPLACE FUNCTION evalforge.protect_evaluation_snapshot()
        RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
          IF TG_TABLE_NAME = 'evaluation_tasks' THEN
            IF NEW.assignment_id IS DISTINCT FROM OLD.assignment_id AND NOT EXISTS (
              SELECT 1 FROM evalforge.evaluation_assignments a
              WHERE a.id=NEW.assignment_id AND a.tenant_id=NEW.tenant_id
                AND a.rubric_version_id=NEW.rubric_version_id
            ) THEN
              RAISE EXCEPTION 'evaluation task parent must pin its rubric version';
            END IF;
            IF ROW(NEW.tenant_id, NEW.response_id,
                   NEW.rubric_version_id,
                   NEW.presentation_ordinal, NEW.neutral_label,
                   NEW.prompt, NEW.context, NEW.response_text)
               IS DISTINCT FROM
               ROW(OLD.tenant_id, OLD.response_id,
                   OLD.rubric_version_id,
                   OLD.presentation_ordinal, OLD.neutral_label,
                   OLD.prompt, OLD.context, OLD.response_text) THEN
              RAISE EXCEPTION 'evaluation task snapshot is immutable';
            END IF;
          ELSIF TG_TABLE_NAME = 'evaluation_assignments' THEN
            IF ROW(NEW.tenant_id, NEW.run_id, NEW.rubric_version_id, NEW.created_by)
               IS DISTINCT FROM
               ROW(OLD.tenant_id, OLD.run_id, OLD.rubric_version_id, OLD.created_by)
            THEN RAISE EXCEPTION 'evaluation assignment pins are immutable';
            END IF;
          END IF;
          RETURN NEW;
        END $$""")
    op.execute(
        "ALTER TABLE evalforge.evaluation_assignments ADD COLUMN IF NOT EXISTS idempotency_key_hash varchar(64)"
    )
    op.execute(
        "ALTER TABLE evalforge.evaluation_assignments ADD COLUMN IF NOT EXISTS idempotency_payload_hash varchar(64)"
    )
    op.execute(
        "ALTER TABLE evalforge.evaluation_assignments ADD COLUMN IF NOT EXISTS initial_task_count integer"
    )
    op.execute("""UPDATE evalforge.evaluation_assignments a
        SET initial_task_count=(SELECT count(*) FROM evalforge.evaluation_tasks t
          WHERE t.tenant_id=a.tenant_id AND t.assignment_id=a.id)
        WHERE initial_task_count IS NULL""")
    op.execute("""CREATE UNIQUE INDEX IF NOT EXISTS uq_evaluation_assignment_idempotency
        ON evalforge.evaluation_assignments (tenant_id, created_by, idempotency_key_hash)
        WHERE idempotency_key_hash IS NOT NULL""")
    op.execute("""CREATE POLICY manager_draft_delete ON evalforge.evaluation_drafts
        FOR DELETE TO evalforge_app USING (
          tenant_id=NULLIF(current_setting('evalforge.tenant_id', true), '')::uuid
          AND EXISTS (SELECT 1 FROM evalforge.memberships m
            JOIN evalforge.roles r ON r.id=m.role_id
            WHERE m.tenant_id=evaluation_drafts.tenant_id
              AND m.user_id=NULLIF(current_setting('evalforge.user_id', true), '')::uuid
              AND m.status='active' AND r.name IN ('owner','admin'))
        )""")
    op.execute("""CREATE POLICY manager_draft_read ON evalforge.evaluation_drafts
        FOR SELECT TO evalforge_app USING (
          tenant_id=NULLIF(current_setting('evalforge.tenant_id', true), '')::uuid
          AND EXISTS (SELECT 1 FROM evalforge.memberships m
            JOIN evalforge.roles r ON r.id=m.role_id
            WHERE m.tenant_id=evaluation_drafts.tenant_id
              AND m.user_id=NULLIF(current_setting('evalforge.user_id', true), '')::uuid
              AND m.status='active' AND r.name IN ('owner','admin'))
        )""")
    op.execute("""CREATE POLICY manager_submission_read ON evalforge.evaluation_submissions
        FOR SELECT TO evalforge_app USING (
          tenant_id=NULLIF(current_setting('evalforge.tenant_id', true), '')::uuid
          AND EXISTS (SELECT 1 FROM evalforge.memberships m
            JOIN evalforge.roles r ON r.id=m.role_id
            WHERE m.tenant_id=evaluation_submissions.tenant_id
              AND m.user_id=NULLIF(current_setting('evalforge.user_id', true), '')::uuid
              AND m.status='active' AND r.name IN ('owner','admin'))
        )""")


def downgrade() -> None:
    op.execute(
        "ALTER TABLE evalforge.evaluation_tasks DROP CONSTRAINT IF EXISTS fk_evaluation_tasks_rubric_version"
    )
    op.execute("DROP INDEX IF EXISTS evalforge.uq_evaluation_tasks_current_response")
    op.execute("""CREATE UNIQUE INDEX uq_evaluation_tasks_current_response
        ON evalforge.evaluation_tasks (tenant_id, response_id)
        WHERE state IN ('pending','submitted')""")
    op.drop_column("evaluation_tasks", "rubric_version_id", schema="evalforge")
    op.execute(
        "DROP POLICY IF EXISTS manager_draft_read ON evalforge.evaluation_drafts"
    )
    op.execute(
        "DROP POLICY IF EXISTS manager_submission_read ON evalforge.evaluation_submissions"
    )
    op.execute("""CREATE OR REPLACE FUNCTION evalforge.protect_evaluation_snapshot()
        RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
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
               ROW(OLD.tenant_id, OLD.run_id, OLD.rubric_version_id, OLD.created_by)
            THEN RAISE EXCEPTION 'evaluation assignment pins are immutable';
            END IF;
          END IF;
          RETURN NEW;
        END $$""")
    op.execute(
        "DROP POLICY IF EXISTS manager_draft_delete ON evalforge.evaluation_drafts"
    )
    op.execute("DROP INDEX IF EXISTS evalforge.uq_evaluation_assignment_idempotency")
    op.drop_column(
        "evaluation_assignments", "idempotency_payload_hash", schema="evalforge"
    )
    op.drop_column("evaluation_assignments", "initial_task_count", schema="evalforge")
    op.drop_column("evaluation_assignments", "idempotency_key_hash", schema="evalforge")
