# ruff: noqa: E501
"""EPIC 2 data tables and transaction-scoped tenant isolation.

Revision ID: 20261211_0007
Revises: 20261211_0006
"""

import sqlalchemy as sa

from alembic import op

revision = "20261211_0007"
down_revision = "20261211_0006"
branch_labels = None
depends_on = None

TABLES = (
    "datasets",
    "dataset_items",
    "model_providers",
    "provider_configurations",
    "experiments",
    "experiment_models",
    "experiment_runs",
    "experiment_run_items",
    "experiment_run_models",
    "model_responses",
)
TENANT_TABLES = (
    "tenants",
    "memberships",
    "audit_logs",
    "datasets",
    "dataset_items",
    "provider_configurations",
    "experiments",
    "experiment_models",
    "experiment_runs",
    "experiment_run_items",
    "experiment_run_models",
    "model_responses",
)
DDL = (
    """CREATE TABLE evalforge.datasets (
	name VARCHAR(255) NOT NULL, 
	description TEXT, 
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	tenant_id UUID NOT NULL, 
	CONSTRAINT pk_datasets PRIMARY KEY (id), 
	CONSTRAINT uq_datasets_tenant_id UNIQUE (tenant_id, id), 
	CONSTRAINT uq_datasets_tenant_name UNIQUE (tenant_id, name), 
	CONSTRAINT fk_datasets_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES evalforge.tenants (id) ON DELETE CASCADE
)""",
    """CREATE TABLE evalforge.dataset_items (
	dataset_id UUID NOT NULL, 
	ordinal INTEGER NOT NULL, 
	prompt TEXT NOT NULL, 
	context TEXT, 
	reference_response TEXT, 
	metadata JSONB DEFAULT '{}'::jsonb NOT NULL, 
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	tenant_id UUID NOT NULL, 
	CONSTRAINT pk_dataset_items PRIMARY KEY (id), 
	CONSTRAINT fk_dataset_items_tenant_id_datasets FOREIGN KEY(tenant_id, dataset_id) REFERENCES evalforge.datasets (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT uq_dataset_items_tenant_id UNIQUE (tenant_id, id), 
	CONSTRAINT uq_dataset_items_ordinal UNIQUE (tenant_id, dataset_id, ordinal), 
	CONSTRAINT ck_dataset_items_nonnegative_ordinal CHECK (ordinal >= 0), 
	CONSTRAINT fk_dataset_items_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES evalforge.tenants (id) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_dataset_items_tenant_dataset ON evalforge.dataset_items (tenant_id, dataset_id)""",
    """CREATE TABLE evalforge.model_providers (
	name VARCHAR(100) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	CONSTRAINT pk_model_providers PRIMARY KEY (id), 
	CONSTRAINT uq_model_providers_name UNIQUE (name)
)""",
    """CREATE TABLE evalforge.provider_configurations (
	provider_id UUID NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	encrypted_credentials BYTEA NOT NULL, 
	key_version INTEGER DEFAULT '1' NOT NULL, 
	settings JSONB DEFAULT '{}'::jsonb NOT NULL, 
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	tenant_id UUID NOT NULL, 
	CONSTRAINT pk_provider_configurations PRIMARY KEY (id), 
	CONSTRAINT fk_provider_configurations_provider_id_model_providers FOREIGN KEY(provider_id) REFERENCES evalforge.model_providers (id) ON DELETE RESTRICT, 
	CONSTRAINT uq_provider_configurations_tenant_id UNIQUE (tenant_id, id), 
	CONSTRAINT uq_provider_configurations_tenant_name UNIQUE (tenant_id, name), 
	CONSTRAINT ck_provider_configurations_credentials_present CHECK (octet_length(encrypted_credentials) > 0), 
	CONSTRAINT fk_provider_configurations_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES evalforge.tenants (id) ON DELETE CASCADE
)""",
    """CREATE TABLE evalforge.experiments (
	dataset_id UUID NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	description TEXT, 
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	tenant_id UUID NOT NULL, 
	CONSTRAINT pk_experiments PRIMARY KEY (id), 
	CONSTRAINT fk_experiments_tenant_id_datasets FOREIGN KEY(tenant_id, dataset_id) REFERENCES evalforge.datasets (tenant_id, id) ON DELETE RESTRICT, 
	CONSTRAINT uq_experiments_tenant_id UNIQUE (tenant_id, id), 
	CONSTRAINT uq_experiments_tenant_name UNIQUE (tenant_id, name), 
	CONSTRAINT fk_experiments_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES evalforge.tenants (id) ON DELETE CASCADE
)""",
    """CREATE TABLE evalforge.experiment_models (
	experiment_id UUID NOT NULL, 
	provider_configuration_id UUID NOT NULL, 
	model_name VARCHAR(255) NOT NULL, 
	parameters JSONB DEFAULT '{}'::jsonb NOT NULL, 
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	tenant_id UUID NOT NULL, 
	CONSTRAINT pk_experiment_models PRIMARY KEY (id), 
	CONSTRAINT fk_experiment_models_tenant_id_experiments FOREIGN KEY(tenant_id, experiment_id) REFERENCES evalforge.experiments (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT fk_experiment_models_tenant_id_provider_configurations FOREIGN KEY(tenant_id, provider_configuration_id) REFERENCES evalforge.provider_configurations (tenant_id, id) ON DELETE RESTRICT, 
	CONSTRAINT uq_experiment_models_tenant_id UNIQUE (tenant_id, id), 
	CONSTRAINT uq_experiment_models_selection UNIQUE (tenant_id, experiment_id, provider_configuration_id, model_name), 
	CONSTRAINT fk_experiment_models_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES evalforge.tenants (id) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_experiment_models_tenant_experiment ON evalforge.experiment_models (tenant_id, experiment_id)""",
    """CREATE TABLE evalforge.experiment_runs (
	experiment_id UUID NOT NULL, 
	status VARCHAR(20) DEFAULT 'pending' NOT NULL, 
	started_at TIMESTAMP WITH TIME ZONE, 
	completed_at TIMESTAMP WITH TIME ZONE, 
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	tenant_id UUID NOT NULL, 
	CONSTRAINT pk_experiment_runs PRIMARY KEY (id), 
	CONSTRAINT fk_experiment_runs_tenant_id_experiments FOREIGN KEY(tenant_id, experiment_id) REFERENCES evalforge.experiments (tenant_id, id) ON DELETE RESTRICT, 
	CONSTRAINT uq_experiment_runs_tenant_id UNIQUE (tenant_id, id), 
	CONSTRAINT ck_experiment_runs_valid_status CHECK (status IN ('pending','running','completed','failed','cancelled')), 
	CONSTRAINT fk_experiment_runs_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES evalforge.tenants (id) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_experiment_runs_tenant_status ON evalforge.experiment_runs (tenant_id, status)""",
    """CREATE INDEX ix_experiment_runs_tenant_experiment ON evalforge.experiment_runs (tenant_id, experiment_id)""",
    """CREATE TABLE evalforge.experiment_run_items (
	experiment_run_id UUID NOT NULL, 
	dataset_item_id UUID NOT NULL, 
	ordinal INTEGER NOT NULL, 
	prompt TEXT NOT NULL, 
	context TEXT, 
	reference_response TEXT, 
	metadata JSONB DEFAULT '{}'::jsonb NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	tenant_id UUID NOT NULL, 
	CONSTRAINT pk_experiment_run_items PRIMARY KEY (id), 
	CONSTRAINT fk_experiment_run_items_tenant_id_experiment_runs FOREIGN KEY(tenant_id, experiment_run_id) REFERENCES evalforge.experiment_runs (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT uq_experiment_run_items_tenant_id UNIQUE (tenant_id, id), 
	CONSTRAINT uq_experiment_run_items_run_id UNIQUE (tenant_id, experiment_run_id, id), 
	CONSTRAINT uq_experiment_run_items_source UNIQUE (tenant_id, experiment_run_id, dataset_item_id), 
	CONSTRAINT fk_experiment_run_items_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES evalforge.tenants (id) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_experiment_run_items_tenant_run ON evalforge.experiment_run_items (tenant_id, experiment_run_id)""",
    """CREATE TABLE evalforge.experiment_run_models (
	experiment_run_id UUID NOT NULL, 
	experiment_model_id UUID NOT NULL, 
	provider_name VARCHAR(100) NOT NULL, 
	model_name VARCHAR(255) NOT NULL, 
	parameters JSONB DEFAULT '{}'::jsonb NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	tenant_id UUID NOT NULL, 
	CONSTRAINT pk_experiment_run_models PRIMARY KEY (id), 
	CONSTRAINT fk_experiment_run_models_tenant_id_experiment_runs FOREIGN KEY(tenant_id, experiment_run_id) REFERENCES evalforge.experiment_runs (tenant_id, id) ON DELETE CASCADE, 
	CONSTRAINT uq_experiment_run_models_tenant_id UNIQUE (tenant_id, id), 
	CONSTRAINT uq_experiment_run_models_run_id UNIQUE (tenant_id, experiment_run_id, id), 
	CONSTRAINT uq_experiment_run_models_source UNIQUE (tenant_id, experiment_run_id, experiment_model_id), 
	CONSTRAINT fk_experiment_run_models_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES evalforge.tenants (id) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_experiment_run_models_tenant_run ON evalforge.experiment_run_models (tenant_id, experiment_run_id)""",
    """CREATE TABLE evalforge.model_responses (
	experiment_run_id UUID NOT NULL, 
	experiment_run_item_id UUID NOT NULL, 
	experiment_run_model_id UUID NOT NULL, 
	response_text TEXT, 
	input_tokens INTEGER, 
	output_tokens INTEGER, 
	total_tokens INTEGER, 
	latency_ms INTEGER, 
	finish_reason VARCHAR(100), 
	status VARCHAR(20) DEFAULT 'pending' NOT NULL, 
	attempt_count INTEGER DEFAULT '0' NOT NULL, 
	error_code VARCHAR(100), 
	error_message TEXT, 
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	tenant_id UUID NOT NULL, 
	CONSTRAINT pk_model_responses PRIMARY KEY (id), 
	CONSTRAINT fk_model_responses_tenant_id_experiment_run_items FOREIGN KEY(tenant_id, experiment_run_id, experiment_run_item_id) REFERENCES evalforge.experiment_run_items (tenant_id, experiment_run_id, id) ON DELETE RESTRICT, 
	CONSTRAINT fk_model_responses_tenant_id_experiment_run_models FOREIGN KEY(tenant_id, experiment_run_id, experiment_run_model_id) REFERENCES evalforge.experiment_run_models (tenant_id, experiment_run_id, id) ON DELETE RESTRICT, 
	CONSTRAINT uq_model_responses_logical UNIQUE (tenant_id, experiment_run_id, experiment_run_item_id, experiment_run_model_id), 
	CONSTRAINT ck_model_responses_valid_status CHECK (status IN ('pending','running','completed','failed')), 
	CONSTRAINT ck_model_responses_input_tokens_nonnegative CHECK (input_tokens IS NULL OR input_tokens >= 0), 
	CONSTRAINT ck_model_responses_output_tokens_nonnegative CHECK (output_tokens IS NULL OR output_tokens >= 0), 
	CONSTRAINT ck_model_responses_total_tokens_nonnegative CHECK (total_tokens IS NULL OR total_tokens >= 0), 
	CONSTRAINT ck_model_responses_latency_nonnegative CHECK (latency_ms IS NULL OR latency_ms >= 0), 
	CONSTRAINT ck_model_responses_attempts_nonnegative CHECK (attempt_count >= 0), 
	CONSTRAINT fk_model_responses_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES evalforge.tenants (id) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_model_responses_tenant_run_status ON evalforge.model_responses (tenant_id, experiment_run_id, status)""",
    """CREATE INDEX ix_model_responses_tenant_status ON evalforge.model_responses (tenant_id, status)""",
)


def execute(statement: str) -> None:
    op.execute(sa.text(statement))


def upgrade() -> None:
    for statement in DDL:
        execute(statement)
    execute(
        "INSERT INTO evalforge.model_providers (name) VALUES ('OpenAI'), ('Anthropic'), ('Google') ON CONFLICT (name) DO NOTHING"
    )
    execute(
        "REVOKE INSERT, UPDATE, DELETE ON evalforge.model_providers FROM evalforge_app"
    )
    # The application login has no BYPASSRLS and does not own these tables.
    # FORCE makes the policy effective even if ownership changes later.
    for table in TENANT_TABLES:
        execute(f"ALTER TABLE evalforge.{table} ENABLE ROW LEVEL SECURITY")
        execute(f"ALTER TABLE evalforge.{table} FORCE ROW LEVEL SECURITY")
    user = "NULLIF(current_setting('evalforge.user_id', true), '')::uuid"
    tenant = "NULLIF(current_setting('evalforge.tenant_id', true), '')::uuid"
    execute(
        f"CREATE POLICY memberships_read ON evalforge.memberships FOR SELECT TO evalforge_app USING (user_id = {user} OR (tenant_id = {tenant} AND {user} IS NOT NULL))"
    )
    execute(
        f"CREATE POLICY memberships_write ON evalforge.memberships FOR ALL TO evalforge_app USING (tenant_id = {tenant} AND {user} IS NOT NULL) WITH CHECK (tenant_id = {tenant} AND {user} IS NOT NULL)"
    )
    execute(
        f"CREATE POLICY tenants_read ON evalforge.tenants FOR SELECT TO evalforge_app USING ((id = {tenant} AND {user} IS NOT NULL) OR EXISTS (SELECT 1 FROM evalforge.memberships m WHERE m.tenant_id = tenants.id AND m.user_id = {user} AND m.status = 'active'))"
    )
    execute(
        f"CREATE POLICY tenants_insert ON evalforge.tenants FOR INSERT TO evalforge_app WITH CHECK (id = {tenant} AND {user} IS NOT NULL)"
    )
    execute(
        f"CREATE POLICY tenants_update ON evalforge.tenants FOR UPDATE TO evalforge_app USING (id = {tenant} AND {user} IS NOT NULL) WITH CHECK (id = {tenant} AND {user} IS NOT NULL)"
    )
    execute(
        f"CREATE POLICY audit_logs_access ON evalforge.audit_logs FOR ALL TO evalforge_app USING ((tenant_id = {tenant} AND {user} IS NOT NULL) OR (tenant_id IS NULL AND (user_id = {user} OR user_id IS NULL))) WITH CHECK ((tenant_id = {tenant} AND {user} IS NOT NULL) OR (tenant_id IS NULL AND (user_id = {user} OR user_id IS NULL)))"
    )
    for table in TABLES:
        if table == "model_providers":
            continue
        execute(
            f"CREATE POLICY tenant_access ON evalforge.{table} FOR ALL TO evalforge_app USING (tenant_id = {tenant} AND {user} IS NOT NULL) WITH CHECK (tenant_id = {tenant} AND {user} IS NOT NULL)"
        )
    execute(
        "CREATE FUNCTION evalforge.reject_snapshot_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'run snapshots are immutable'; END $$"
    )
    for table in ("experiment_run_items", "experiment_run_models"):
        execute(
            f"CREATE TRIGGER reject_mutation BEFORE UPDATE OR DELETE ON evalforge.{table} FOR EACH ROW EXECUTE FUNCTION evalforge.reject_snapshot_mutation()"
        )


def downgrade() -> None:
    for table in ("experiment_run_items", "experiment_run_models"):
        execute(f"DROP TRIGGER reject_mutation ON evalforge.{table}")
    execute("DROP FUNCTION evalforge.reject_snapshot_mutation()")
    for table, policies in (
        ("tenants", ("tenants_read", "tenants_insert", "tenants_update")),
        ("memberships", ("memberships_read", "memberships_write")),
        ("audit_logs", ("audit_logs_access",)),
    ):
        for policy in policies:
            execute(f"DROP POLICY {policy} ON evalforge.{table}")
    for table in TENANT_TABLES:
        execute(f"ALTER TABLE evalforge.{table} DISABLE ROW LEVEL SECURITY")
        execute(f"ALTER TABLE evalforge.{table} NO FORCE ROW LEVEL SECURITY")
    for table in reversed(TABLES):
        execute(f"DROP TABLE evalforge.{table}")
