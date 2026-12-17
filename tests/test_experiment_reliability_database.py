# ruff: noqa: E501
"""Disposable PostgreSQL proofs using the real worker and claim roles."""

import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.db.session import create_database_engine


@pytest.fixture
def reliability_engines():
    admin_url = os.getenv("TENANT_TEST_ADMIN_DATABASE_URL")
    worker_url = os.getenv("TENANT_TEST_WORKER_DATABASE_URL")
    if not admin_url or not worker_url:
        pytest.skip("Requires disposable migrated PostgreSQL admin and worker URLs")
    admin = create_database_engine(admin_url)
    worker = create_database_engine(worker_url)
    try:
        yield admin, worker
    finally:
        admin.dispose()
        worker.dispose()


def test_concurrent_claim_reclaim_and_worker_rls(reliability_engines):
    admin, worker = reliability_engines
    tenant_a, tenant_b, dataset, experiment, run, provider, configuration = (
        uuid4() for _ in range(7)
    )
    try:
        with admin.begin() as conn:
            for tenant in (tenant_a, tenant_b):
                conn.execute(
                    text(
                        "INSERT INTO evalforge.tenants (id, name, slug) VALUES (:id, 'Reliability', :slug)"
                    ),
                    {"id": tenant, "slug": f"reliability-{tenant.hex}"},
                )
            conn.execute(
                text(
                    "INSERT INTO evalforge.model_providers (id, name) VALUES (:id, :name)"
                ),
                {"id": provider, "name": f"reliability-{provider.hex}"},
            )
            conn.execute(
                text(
                    "INSERT INTO evalforge.provider_configurations "
                    "(id, tenant_id, provider_id, name, encrypted_credentials) "
                    "VALUES (:id, :tenant, :provider, 'test', :secret)"
                ),
                {
                    "id": configuration,
                    "tenant": tenant_a,
                    "provider": provider,
                    "secret": b"test-only",
                },
            )
            conn.execute(
                text(
                    "INSERT INTO evalforge.datasets (id, tenant_id, name) VALUES (:id, :tenant, 'D')"
                ),
                {"id": dataset, "tenant": tenant_a},
            )
            conn.execute(
                text(
                    "INSERT INTO evalforge.experiments (id, tenant_id, dataset_id, name) VALUES (:id, :tenant, :dataset, 'E')"
                ),
                {"id": experiment, "tenant": tenant_a, "dataset": dataset},
            )
            conn.execute(
                text(
                    "INSERT INTO evalforge.experiment_runs (id, tenant_id, experiment_id, execution_version) VALUES (:id, :tenant, :experiment, 2)"
                ),
                {"id": run, "tenant": tenant_a, "experiment": experiment},
            )

        def claim():
            with worker.begin() as conn:
                return conn.execute(
                    text(
                        "SELECT run_id, tenant_id, token FROM evalforge.claim_next_experiment_run(120)"
                    )
                ).first()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: claim(), range(2)))
        ours = [row for row in results if row is not None and row.run_id == run]
        assert len(ours) == 1
        old_token = ours[0].token

        with worker.begin() as conn:
            conn.execute(
                text("SELECT set_config('evalforge.user_id', :id, true)"),
                {"id": str(uuid4())},
            )
            conn.execute(
                text("SELECT set_config('evalforge.tenant_id', :id, true)"),
                {"id": str(tenant_b)},
            )
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM evalforge.experiment_runs WHERE id = :id"
                    ),
                    {"id": run},
                ).scalar_one()
                == 0
            )
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM evalforge.provider_configurations WHERE tenant_id = :id"
                    ),
                    {"id": tenant_a},
                ).scalar_one()
                == 0
            )
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM evalforge.model_responses WHERE experiment_run_id = :id"
                    ),
                    {"id": run},
                ).scalar_one()
                == 0
            )

        with admin.begin() as conn:
            conn.execute(
                text(
                    "UPDATE evalforge.experiment_runs SET lease_expires_at = now() - interval '1 second' WHERE id = :id"
                ),
                {"id": run},
            )
        reclaimed = claim()
        assert reclaimed is not None and reclaimed.run_id == run
        assert reclaimed.token != old_token
        with admin.begin() as conn:
            assert (
                conn.execute(
                    text(
                        "SELECT claim_count FROM evalforge.experiment_runs WHERE id = :id"
                    ),
                    {"id": run},
                ).scalar_one()
                == 2
            )
    finally:
        with admin.begin() as conn:
            conn.execute(
                text("DELETE FROM evalforge.experiment_runs WHERE id = :id"),
                {"id": run},
            )
            conn.execute(
                text("DELETE FROM evalforge.experiments WHERE id = :id"),
                {"id": experiment},
            )
            conn.execute(
                text("DELETE FROM evalforge.datasets WHERE id = :id"), {"id": dataset}
            )
            conn.execute(
                text("DELETE FROM evalforge.tenants WHERE id IN (:a, :b)"),
                {"a": tenant_a, "b": tenant_b},
            )
            conn.execute(
                text("DELETE FROM evalforge.model_providers WHERE id = :id"),
                {"id": provider},
            )
