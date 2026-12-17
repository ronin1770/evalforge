# ruff: noqa: E501
"""Disposable PostgreSQL checks using the unprivileged runtime role."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.session import create_database_engine


@pytest.fixture
def database_urls():
    runtime = os.getenv("TENANT_TEST_DATABASE_URL")
    admin = os.getenv("TENANT_TEST_ADMIN_DATABASE_URL")
    if not runtime or not admin:
        pytest.skip(
            "Requires a migrated disposable PostgreSQL database and runtime login"
        )
    return runtime, admin


def test_rls_default_deny_and_tenant_separation(database_urls):
    runtime_url, admin_url = database_urls
    admin_engine = create_database_engine(admin_url)
    runtime_engine = create_database_engine(runtime_url)
    tenant_a, tenant_b, user_id = uuid4(), uuid4(), uuid4()
    try:
        with admin_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO evalforge.tenants (id, name, slug) "
                    "VALUES (:a, 'A', :sa), (:b, 'B', :sb)"
                ),
                {
                    "a": tenant_a,
                    "b": tenant_b,
                    "sa": f"rls-{tenant_a.hex}",
                    "sb": f"rls-{tenant_b.hex}",
                },
            )
        with runtime_engine.begin() as conn:
            assert (
                conn.execute(
                    text("SELECT count(*) FROM evalforge.datasets")
                ).scalar_one()
                == 0
            )
            with pytest.raises(DBAPIError), conn.begin_nested():
                conn.execute(
                    text(
                        "INSERT INTO evalforge.datasets (tenant_id, name) "
                        "VALUES (:tenant, 'blocked')"
                    ),
                    {"tenant": tenant_a},
                )
        with runtime_engine.begin() as conn:
            conn.execute(
                text("SELECT set_config('evalforge.user_id', :id, true)"),
                {"id": str(user_id)},
            )
            conn.execute(
                text("SELECT set_config('evalforge.tenant_id', :id, true)"),
                {"id": str(tenant_a)},
            )
            conn.execute(
                text(
                    "INSERT INTO evalforge.datasets (tenant_id, name) "
                    "VALUES (:tenant, 'visible')"
                ),
                {"tenant": tenant_a},
            )
            with pytest.raises(DBAPIError), conn.begin_nested():
                conn.execute(
                    text(
                        "INSERT INTO evalforge.datasets (tenant_id, name) "
                        "VALUES (:tenant, 'cross')"
                    ),
                    {"tenant": tenant_b},
                )
        with runtime_engine.connect() as conn:
            assert (
                conn.execute(
                    text("SELECT count(*) FROM evalforge.datasets")
                ).scalar_one()
                == 0
            )
            conn.execute(
                text("SELECT set_config('evalforge.user_id', :id, true)"),
                {"id": str(user_id)},
            )
            conn.execute(
                text("SELECT set_config('evalforge.tenant_id', :id, true)"),
                {"id": str(tenant_b)},
            )
            assert (
                conn.execute(
                    text("SELECT count(*) FROM evalforge.datasets")
                ).scalar_one()
                == 0
            )
    finally:
        with admin_engine.begin() as conn:
            conn.execute(
                text("DELETE FROM evalforge.tenants WHERE id IN (:a, :b)"),
                {"a": tenant_a, "b": tenant_b},
            )
        runtime_engine.dispose()
        admin_engine.dispose()


def test_response_rejects_cross_run_and_duplicates(database_urls):
    runtime_url, admin_url = database_urls
    admin_engine = create_database_engine(admin_url)
    runtime_engine = create_database_engine(runtime_url)
    tenant, user_id = uuid4(), uuid4()
    dataset, experiment, run_a, run_b = (uuid4() for _ in range(4))
    item_a, item_b, model_a = (uuid4() for _ in range(3))
    try:
        with admin_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO evalforge.tenants (id, name, slug) VALUES (:id, 'RLS', :slug)"
                ),
                {"id": tenant, "slug": f"rls-{tenant.hex}"},
            )
            conn.execute(
                text(
                    "INSERT INTO evalforge.datasets (id, tenant_id, name) VALUES (:id, :tenant, 'D')"
                ),
                {"id": dataset, "tenant": tenant},
            )
            conn.execute(
                text(
                    "INSERT INTO evalforge.experiments (id, tenant_id, dataset_id, name) VALUES (:id, :tenant, :dataset, 'E')"
                ),
                {"id": experiment, "tenant": tenant, "dataset": dataset},
            )
            for run in (run_a, run_b):
                conn.execute(
                    text(
                        "INSERT INTO evalforge.experiment_runs (id, tenant_id, experiment_id, execution_version) VALUES (:id, :tenant, :experiment, 1)"
                    ),
                    {"id": run, "tenant": tenant, "experiment": experiment},
                )
            for item, run in ((item_a, run_a), (item_b, run_b)):
                conn.execute(
                    text(
                        "INSERT INTO evalforge.experiment_run_items (id, tenant_id, experiment_run_id, dataset_item_id, ordinal, prompt) VALUES (:id, :tenant, :run, :source, 0, 'Prompt')"
                    ),
                    {"id": item, "tenant": tenant, "run": run, "source": uuid4()},
                )
            conn.execute(
                text(
                    "INSERT INTO evalforge.experiment_run_models (id, tenant_id, experiment_run_id, experiment_model_id, provider_name, model_name) VALUES (:id, :tenant, :run, :source, 'OpenAI', 'test')"
                ),
                {"id": model_a, "tenant": tenant, "run": run_a, "source": uuid4()},
            )
        with runtime_engine.begin() as conn:
            conn.execute(
                text("SELECT set_config('evalforge.user_id', :id, true)"),
                {"id": str(user_id)},
            )
            conn.execute(
                text("SELECT set_config('evalforge.tenant_id', :id, true)"),
                {"id": str(tenant)},
            )
            statement = text(
                "INSERT INTO evalforge.model_responses (tenant_id, experiment_run_id, experiment_run_item_id, experiment_run_model_id) VALUES (:tenant, :run, :item, :model)"
            )
            with pytest.raises(DBAPIError), conn.begin_nested():
                conn.execute(
                    statement,
                    {"tenant": tenant, "run": run_a, "item": item_b, "model": model_a},
                )
            values = {"tenant": tenant, "run": run_a, "item": item_a, "model": model_a}
            conn.execute(statement, values)
            with pytest.raises(DBAPIError), conn.begin_nested():
                conn.execute(statement, values)
        with admin_engine.begin() as conn:
            with pytest.raises(DBAPIError), conn.begin_nested():
                conn.execute(
                    text(
                        "UPDATE evalforge.experiment_run_items SET prompt = 'Changed' WHERE id = :id"
                    ),
                    {"id": item_a},
                )
    finally:
        with admin_engine.begin() as conn:
            # Immutable snapshots intentionally block cascading deletes; remove
            # only the disposable fixture rows with the trigger temporarily off.
            conn.execute(
                text(
                    "ALTER TABLE evalforge.experiment_run_items DISABLE TRIGGER reject_mutation"
                )
            )
            conn.execute(
                text(
                    "ALTER TABLE evalforge.experiment_run_models DISABLE TRIGGER reject_mutation"
                )
            )
            conn.execute(
                text("DELETE FROM evalforge.tenants WHERE id = :id"), {"id": tenant}
            )
            conn.execute(
                text(
                    "ALTER TABLE evalforge.experiment_run_items ENABLE TRIGGER reject_mutation"
                )
            )
            conn.execute(
                text(
                    "ALTER TABLE evalforge.experiment_run_models ENABLE TRIGGER reject_mutation"
                )
            )
        runtime_engine.dispose()
        admin_engine.dispose()
