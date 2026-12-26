# ruff: noqa: E501
"""Allow submission authors to read their own blind historical snapshot.

Revision ID: 20261226_0019
Revises: 20261225_0018
"""

from alembic import op

revision = "20261226_0019"
down_revision = "20261225_0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # This function is intentionally limited to one authored submission. It does
    # not change task, assignment, or rubric SELECT policies for ordinary queries.
    op.execute("""
        CREATE FUNCTION evalforge.historical_submission_context(
            requested_tenant uuid, requested_submission uuid
        ) RETURNS jsonb
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, evalforge
        AS $$
          SELECT jsonb_build_object(
            'task_id', t.id,
            'assignment_id', t.assignment_id,
            'neutral_label', t.neutral_label,
            'status', 'submitted',
            'rubric', jsonb_build_object('id', v.id, 'name', v.name,
                                        'version', v.version),
            'updated_at', t.created_at,
            'position', t.presentation_ordinal,
            'total', GREATEST(1, (SELECT count(DISTINCT sibling.presentation_ordinal)
                      FROM evalforge.evaluation_tasks sibling
                      WHERE sibling.tenant_id=t.tenant_id
                        AND sibling.assignment_id=t.assignment_id
                        AND sibling.reviewer_id=s.author_id)),
            'prompt', t.prompt,
            'context', t.context,
            'response_text', t.response_text,
            'criteria', v.criteria,
            'revision', t.revision
          )
          FROM evalforge.evaluation_submissions s
          JOIN evalforge.evaluation_tasks t
            ON t.tenant_id=s.tenant_id AND t.id=s.task_id
          JOIN evalforge.rubric_versions v
            ON v.tenant_id=t.tenant_id AND v.id=t.rubric_version_id
          WHERE s.tenant_id=requested_tenant
            AND s.id=requested_submission
            AND requested_tenant=NULLIF(current_setting('evalforge.tenant_id', true), '')::uuid
            AND s.author_id=NULLIF(current_setting('evalforge.user_id', true), '')::uuid
            AND EXISTS (
              SELECT 1 FROM evalforge.memberships m
              JOIN evalforge.roles r ON r.id=m.role_id
              WHERE m.tenant_id=s.tenant_id AND m.user_id=s.author_id
                AND m.status='active' AND r.name IN ('owner','admin','evaluator')
            )
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION evalforge.historical_submission_context(uuid, uuid) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION evalforge.historical_submission_context(uuid, uuid) TO evalforge_app"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION evalforge.historical_submission_context(uuid, uuid)")
