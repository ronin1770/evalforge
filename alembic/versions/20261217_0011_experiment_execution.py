# ruff: noqa: E501
"""Versioned execution snapshots, leases, and restricted worker claiming.

Revision ID: 20261217_0011
Revises: 20261216_0010
"""

import sqlalchemy as sa

from alembic import op

revision = "20261217_0011"
down_revision = "20261216_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "experiment_runs",
        sa.Column(
            "execution_version", sa.Integer(), nullable=False, server_default="1"
        ),
        schema="evalforge",
    )
    op.alter_column(
        "experiment_runs", "execution_version", server_default="2", schema="evalforge"
    )
    for name in (
        "total_combinations",
        "completed_combinations",
        "successful_combinations",
        "failed_combinations",
        "claim_count",
    ):
        op.add_column(
            "experiment_runs",
            sa.Column(name, sa.Integer(), nullable=False, server_default="0"),
            schema="evalforge",
        )
    op.add_column(
        "experiment_runs",
        sa.Column("lease_token", sa.UUID(), nullable=True),
        schema="evalforge",
    )
    op.add_column(
        "experiment_runs",
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        schema="evalforge",
    )
    op.add_column(
        "experiment_runs",
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        schema="evalforge",
    )
    op.add_column(
        "experiment_runs",
        sa.Column("failure_summary", sa.String(255), nullable=True),
        schema="evalforge",
    )
    op.create_check_constraint(
        "execution_version",
        "experiment_runs",
        "execution_version IN (1,2)",
        schema="evalforge",
    )
    op.create_check_constraint(
        "progress",
        "experiment_runs",
        "total_combinations >= 0 AND completed_combinations >= 0 AND successful_combinations >= 0 AND failed_combinations >= 0 AND completed_combinations = successful_combinations + failed_combinations AND completed_combinations <= total_combinations AND claim_count >= 0",
        schema="evalforge",
    )
    op.create_index(
        "ix_experiment_runs_claim",
        "experiment_runs",
        ["execution_version", "status", "lease_expires_at", "created_at"],
        schema="evalforge",
    )

    op.add_column(
        "experiment_run_models",
        sa.Column("provider_configuration_id", sa.UUID(), nullable=True),
        schema="evalforge",
    )
    op.create_foreign_key(
        "fk_run_models_tenant_configuration",
        "experiment_run_models",
        "provider_configurations",
        ["tenant_id", "provider_configuration_id"],
        ["tenant_id", "id"],
        source_schema="evalforge",
        referent_schema="evalforge",
        ondelete="RESTRICT",
    )
    op.add_column(
        "model_responses",
        sa.Column("provider_response_id", sa.String(255), nullable=True),
        schema="evalforge",
    )

    op.execute("""
    CREATE FUNCTION evalforge.validate_execution_snapshot() RETURNS trigger
    LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, evalforge AS $$
    DECLARE run_version integer;
    BEGIN
      SELECT execution_version INTO run_version FROM evalforge.experiment_runs
      WHERE tenant_id = NEW.tenant_id AND id = NEW.experiment_run_id;
      IF run_version = 2 AND (
        NEW.provider_configuration_id IS NULL OR NOT EXISTS (
          SELECT 1 FROM evalforge.experiment_models em
          JOIN evalforge.provider_configurations pc ON pc.tenant_id = em.tenant_id AND pc.id = em.provider_configuration_id
          JOIN evalforge.model_providers mp ON mp.id = pc.provider_id
          WHERE em.tenant_id = NEW.tenant_id AND em.id = NEW.experiment_model_id
            AND em.experiment_id = (SELECT experiment_id FROM evalforge.experiment_runs WHERE id = NEW.experiment_run_id)
            AND em.provider_configuration_id = NEW.provider_configuration_id
            AND lower(mp.name) = lower(NEW.provider_name)
            AND em.model_name = NEW.model_name
        )
      ) THEN RAISE EXCEPTION 'invalid version-2 run model configuration' USING ERRCODE = '23514'; END IF;
      RETURN NEW;
    END $$;
    """)
    op.execute(
        "CREATE TRIGGER validate_execution_snapshot BEFORE INSERT ON evalforge.experiment_run_models FOR EACH ROW EXECUTE FUNCTION evalforge.validate_execution_snapshot()"
    )

    # The claim owner has no privileges on snapshots, results, or credentials.
    op.execute(
        "GRANT SELECT (id, tenant_id, status, execution_version, lease_token, lease_expires_at, created_at, claim_count, started_at), UPDATE (status, lease_token, lease_expires_at, heartbeat_at, claim_count, started_at) ON evalforge.experiment_runs TO evalforge_run_claim_owner"
    )
    op.execute(
        "CREATE POLICY run_claim_select ON evalforge.experiment_runs FOR SELECT TO evalforge_run_claim_owner USING (execution_version = 2 AND status IN ('pending', 'running'))"
    )
    op.execute(
        "CREATE POLICY run_claim_update ON evalforge.experiment_runs FOR UPDATE TO evalforge_run_claim_owner USING (execution_version = 2 AND (status = 'pending' OR (status = 'running' AND lease_expires_at < now()))) WITH CHECK (execution_version = 2 AND status = 'running' AND lease_token IS NOT NULL AND lease_expires_at > now())"
    )
    op.execute(
        "GRANT INSERT (tenant_id, action, status, resource_type, resource_id, metadata) ON evalforge.audit_logs TO evalforge_run_claim_owner"
    )
    op.execute(
        "CREATE POLICY run_claim_audit ON evalforge.audit_logs FOR INSERT TO evalforge_run_claim_owner WITH CHECK (action = 'experiment_run.claim' AND resource_type = 'experiment_run' AND status = 'success' AND EXISTS (SELECT 1 FROM evalforge.experiment_runs r WHERE r.id = resource_id AND r.tenant_id = audit_logs.tenant_id AND r.execution_version = 2))"
    )
    op.execute("""
    CREATE FUNCTION evalforge.claim_next_experiment_run(lease_seconds integer)
    RETURNS TABLE(run_id uuid, tenant_id uuid, token uuid)
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, evalforge AS $$
    DECLARE claimed record;
    BEGIN
      IF lease_seconds IS NULL OR lease_seconds < 10 OR lease_seconds > 3600 THEN
        RAISE EXCEPTION 'invalid lease duration' USING ERRCODE = '22023';
      END IF;
      WITH candidate AS (
        SELECT r.id FROM evalforge.experiment_runs r
        WHERE r.execution_version = 2 AND
          (r.status = 'pending' OR (r.status = 'running' AND r.lease_expires_at < now()))
        ORDER BY r.created_at, r.id FOR UPDATE SKIP LOCKED LIMIT 1
      )
      UPDATE evalforge.experiment_runs r SET status = 'running',
        lease_token = gen_random_uuid(),
        lease_expires_at = now() + make_interval(secs => lease_seconds),
        heartbeat_at = now(), claim_count = r.claim_count + 1,
        started_at = coalesce(r.started_at, now())
      FROM candidate c WHERE r.id = c.id
      RETURNING r.id, r.tenant_id, r.lease_token, r.claim_count INTO claimed;
      IF FOUND THEN
        INSERT INTO evalforge.audit_logs (tenant_id, action, status, resource_type, resource_id, metadata)
        VALUES (claimed.tenant_id, 'experiment_run.claim', 'success', 'experiment_run',
                claimed.id, jsonb_build_object('database_role', session_user,
                                                'claim_count', claimed.claim_count));
        RETURN QUERY SELECT claimed.id, claimed.tenant_id, claimed.lease_token;
      END IF;
    END $$;
    """)
    op.execute("GRANT CREATE ON SCHEMA evalforge TO evalforge_run_claim_owner")
    op.execute(
        "ALTER FUNCTION evalforge.claim_next_experiment_run(integer) OWNER TO evalforge_run_claim_owner"
    )
    op.execute("REVOKE CREATE ON SCHEMA evalforge FROM evalforge_run_claim_owner")
    op.execute(
        "REVOKE ALL ON FUNCTION evalforge.claim_next_experiment_run(integer) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION evalforge.claim_next_experiment_run(integer) TO evalforge_worker"
    )

    for table in (
        "experiment_runs",
        "experiment_run_items",
        "experiment_run_models",
        "model_responses",
        "provider_configurations",
        "experiments",
        "experiment_models",
        "datasets",
        "dataset_items",
        "memberships",
    ):
        op.execute(f"GRANT SELECT ON evalforge.{table} TO evalforge_worker")
        op.execute(
            f"CREATE POLICY worker_read ON evalforge.{table} FOR SELECT TO evalforge_worker USING (tenant_id = NULLIF(current_setting('evalforge.tenant_id', true), '')::uuid AND NULLIF(current_setting('evalforge.user_id', true), '')::uuid IS NOT NULL)"
        )
    for table in ("experiment_runs", "model_responses"):
        op.execute(f"GRANT INSERT, UPDATE ON evalforge.{table} TO evalforge_worker")
        op.execute(
            f"CREATE POLICY worker_write ON evalforge.{table} FOR ALL TO evalforge_worker USING (tenant_id = NULLIF(current_setting('evalforge.tenant_id', true), '')::uuid AND NULLIF(current_setting('evalforge.user_id', true), '')::uuid IS NOT NULL) WITH CHECK (tenant_id = NULLIF(current_setting('evalforge.tenant_id', true), '')::uuid AND NULLIF(current_setting('evalforge.user_id', true), '')::uuid IS NOT NULL)"
        )
    op.execute("GRANT SELECT ON evalforge.model_providers TO evalforge_worker")
    op.execute("GRANT INSERT ON evalforge.audit_logs TO evalforge_worker")
    op.execute(
        "GRANT SELECT (id, created_at, tenant_id, user_id) ON evalforge.audit_logs TO evalforge_worker"
    )
    op.execute(
        "CREATE POLICY worker_audit_read ON evalforge.audit_logs FOR SELECT TO evalforge_worker USING (tenant_id = NULLIF(current_setting('evalforge.tenant_id', true), '')::uuid AND user_id = NULLIF(current_setting('evalforge.user_id', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY worker_audit_insert ON evalforge.audit_logs FOR INSERT TO evalforge_worker WITH CHECK (tenant_id = NULLIF(current_setting('evalforge.tenant_id', true), '')::uuid AND user_id = NULLIF(current_setting('evalforge.user_id', true), '')::uuid)"
    )
    op.execute(
        "GRANT SELECT (id, email, is_active) ON evalforge.users TO evalforge_worker"
    )
    # Administrative provisioning is limited to memberships for inactive service users.
    op.execute(
        "CREATE POLICY worker_membership_provision ON evalforge.memberships FOR ALL TO evalforge_owner USING (EXISTS (SELECT 1 FROM evalforge.users u WHERE u.id = user_id AND u.is_active = false AND u.email = 'evalforge-worker+' || tenant_id::text || '@internal.invalid')) WITH CHECK (EXISTS (SELECT 1 FROM evalforge.users u WHERE u.id = user_id AND u.is_active = false AND u.email = 'evalforge-worker+' || tenant_id::text || '@internal.invalid'))"
    )


def downgrade() -> None:
    op.execute("DROP POLICY worker_membership_provision ON evalforge.memberships")
    op.execute("DROP POLICY worker_audit_insert ON evalforge.audit_logs")
    op.execute("DROP POLICY worker_audit_read ON evalforge.audit_logs")
    op.execute("DROP FUNCTION evalforge.claim_next_experiment_run(integer)")
    op.execute("DROP POLICY run_claim_audit ON evalforge.audit_logs")
    op.execute(
        "DROP TRIGGER validate_execution_snapshot ON evalforge.experiment_run_models"
    )
    op.execute("DROP FUNCTION evalforge.validate_execution_snapshot()")
    for table in (
        "experiment_runs",
        "experiment_run_items",
        "experiment_run_models",
        "model_responses",
        "provider_configurations",
        "experiments",
        "experiment_models",
        "datasets",
        "dataset_items",
        "memberships",
    ):
        op.execute(f"DROP POLICY worker_read ON evalforge.{table}")
        op.execute(f"REVOKE SELECT ON evalforge.{table} FROM evalforge_worker")
    for table in ("experiment_runs", "model_responses"):
        op.execute(f"DROP POLICY worker_write ON evalforge.{table}")
        op.execute(f"REVOKE INSERT, UPDATE ON evalforge.{table} FROM evalforge_worker")
    op.execute("REVOKE INSERT ON evalforge.audit_logs FROM evalforge_worker")
    op.execute(
        "REVOKE SELECT (id, created_at, tenant_id, user_id) ON evalforge.audit_logs FROM evalforge_worker"
    )
    op.execute("REVOKE SELECT ON evalforge.model_providers FROM evalforge_worker")
    op.execute(
        "REVOKE SELECT (id, email, is_active) ON evalforge.users FROM evalforge_worker"
    )
    op.execute("DROP POLICY run_claim_update ON evalforge.experiment_runs")
    op.execute("DROP POLICY run_claim_select ON evalforge.experiment_runs")
    op.execute(
        "REVOKE SELECT (id, tenant_id, status, execution_version, lease_token, lease_expires_at, created_at, claim_count, started_at), UPDATE (status, lease_token, lease_expires_at, heartbeat_at, claim_count, started_at) ON evalforge.experiment_runs FROM evalforge_run_claim_owner"
    )
    op.execute(
        "REVOKE INSERT (tenant_id, action, status, resource_type, resource_id, metadata) ON evalforge.audit_logs FROM evalforge_run_claim_owner"
    )
    op.drop_column("model_responses", "provider_response_id", schema="evalforge")
    op.drop_constraint(
        "fk_run_models_tenant_configuration",
        "experiment_run_models",
        schema="evalforge",
        type_="foreignkey",
    )
    op.drop_column(
        "experiment_run_models", "provider_configuration_id", schema="evalforge"
    )
    op.drop_index(
        "ix_experiment_runs_claim", table_name="experiment_runs", schema="evalforge"
    )
    op.drop_constraint(
        "progress",
        "experiment_runs",
        schema="evalforge",
        type_="check",
    )
    op.drop_constraint(
        "execution_version",
        "experiment_runs",
        schema="evalforge",
        type_="check",
    )
    for name in (
        "failure_summary",
        "claim_count",
        "heartbeat_at",
        "lease_expires_at",
        "lease_token",
        "failed_combinations",
        "successful_combinations",
        "completed_combinations",
        "total_combinations",
        "execution_version",
    ):
        op.drop_column("experiment_runs", name, schema="evalforge")
