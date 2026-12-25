"""PostgreSQL-backed P3-20 trigger and replica concurrency checks."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from uuid import UUID

from sqlalchemy import select, text

import app.auth.browser_api as browser_api
from app.db.models import (
    DatasetItem,
    ExperimentModel,
    ExperimentRun,
    ExperimentRunItem,
    ExperimentRunModel,
    ModelProvider,
    ModelResponse,
    ProviderConfiguration,
)
from app.db.session import get_async_db_session
from app.db.tenant_context import set_identity, set_tenant
from app.main import create_app
from tests.client import ASGITestClient
from tests.test_tenant_api import tenant_db as run_db_fixture  # noqa: F401


def test_run_create_uses_browser_origin_and_csrf(client, monkeypatch):
    user_id = UUID("00000000-0000-0000-0000-000000000001")
    monkeypatch.setattr(
        browser_api,
        "current_web_user",
        lambda session, raw: SimpleNamespace(id=user_id),
    )

    async def session():
        yield None

    client.app.dependency_overrides[get_async_db_session] = session
    try:
        path = (
            "/api/v1/tenants/00000000-0000-0000-0000-000000000002/"
            "experiments/00000000-0000-0000-0000-000000000003/runs"
        )
        headers = {"Cookie": "__Host-evalforge_session=opaque"}
        assert client.post(path, headers=headers, json={}).status_code == 403
        headers["Origin"] = client.app.state.settings.frontend_public_origin
        assert client.post(path, headers=headers, json={}).status_code == 403
    finally:
        client.app.dependency_overrides.pop(get_async_db_session, None)


def patch(client, path, headers, values):
    return asyncio.run(client._request("PATCH", path, headers=headers, json=values))


def setup(client, sessions, prefix, user):
    owner_id, owner = user()
    viewer_id, viewer = user()
    _, outsider = user()
    tenant = client.post(
        "/api/v1/tenants",
        headers=owner,
        json={"name": "Run guard", "slug": prefix + "-run"},
    ).json()["id"]
    membership = client.post(
        f"/api/v1/tenants/{tenant}/memberships",
        headers=owner,
        json={"user_id": str(viewer_id), "role": "viewer"},
    )
    assert membership.status_code == 201, membership.text
    dataset = client.post(
        f"/api/v1/tenants/{tenant}/datasets",
        headers=owner,
        json={"name": "Questions"},
    ).json()["id"]
    with sessions() as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(tenant))
        provider_id = session.scalar(
            select(ModelProvider.id).where(ModelProvider.name == "OpenAI")
        )
        configuration = ProviderConfiguration(
            tenant_id=UUID(tenant),
            provider_id=provider_id,
            name="Run model",
            model="test-model",
            encrypted_credentials=b"test",
            settings={},
        )
        session.add(configuration)
        session.add(
            DatasetItem(
                tenant_id=UUID(tenant),
                dataset_id=UUID(dataset),
                ordinal=0,
                prompt="Hello",
            )
        )
        session.commit()
        configuration_id = str(configuration.id)

    def experiment(name):
        created = client.post(
            f"/api/v1/tenants/{tenant}/experiments",
            headers=owner,
            json={
                "name": name,
                "dataset_id": dataset,
                "provider_configuration_ids": [configuration_id],
            },
        )
        assert created.status_code == 201, created.text
        path = f"/api/v1/tenants/{tenant}/experiments/{created.json()['id']}"
        activated = patch(client, path, owner, {"status": "active"})
        assert activated.status_code == 200, activated.text
        return f"{path}/runs"

    return tenant, owner_id, owner, viewer, outsider, experiment


def test_active_cooldown_boundary_and_independent_experiments(
    client,
    run_db_fixture,  # noqa: F811
):
    _, sessions, prefix, user = run_db_fixture
    tenant, owner_id, owner, viewer, outsider, experiment = setup(
        client, sessions, prefix, user
    )
    first_path = experiment("First")
    second_path = experiment("Second")
    assert client.post(first_path, headers=outsider, json={}).status_code == 404
    assert client.post(first_path, headers=viewer, json={}).status_code == 403
    first = client.post(first_path, headers=owner, json={})
    assert first.status_code == 202, first.text
    assert first.json()["status"] == "pending"
    active = client.post(first_path, headers=owner, json={})
    assert active.status_code == 409
    assert active.json()["error"]["code"] == "experiment_run_active"
    assert client.post(second_path, headers=owner, json={}).status_code == 202
    with sessions() as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(tenant))
        session.execute(
            text(
                "UPDATE evalforge.experiment_runs SET status='completed', "
                "created_at=clock_timestamp() - interval '4 seconds' WHERE id=:id"
            ),
            {"id": UUID(first.json()["id"])},
        )
        session.commit()
    too_soon = client.post(first_path, headers=owner, json={})
    assert too_soon.status_code == 409
    assert too_soon.json()["error"]["code"] == "experiment_run_too_soon"
    with sessions() as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(tenant))
        session.execute(
            text(
                "UPDATE evalforge.experiment_runs SET "
                "created_at=clock_timestamp() - interval '5 seconds' WHERE id=:id"
            ),
            {"id": UUID(first.json()["id"])},
        )
        session.commit()
    assert client.post(first_path, headers=owner, json={}).status_code == 202


def test_separate_api_instances_serialize_triggers(
    client,
    run_db_fixture,  # noqa: F811
):
    _, sessions, prefix, user = run_db_fixture
    _, _, owner, _, _, experiment = setup(client, sessions, prefix, user)
    path = experiment("Concurrent")
    other = ASGITestClient(create_app(client.app.state.settings))

    async def override_session():
        with sessions() as session:
            yield session

    other.app.dependency_overrides[get_async_db_session] = override_session
    gate = Barrier(2)

    def trigger(api):
        gate.wait(timeout=10)
        return api.post(path, headers=owner, json={}).status_code

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(trigger, api) for api in (client, other)]
            assert sorted(f.result(timeout=20) for f in futures) == [202, 409]
    finally:
        other.app.dependency_overrides.clear()


def test_combinations_snapshot_mapping_filters_and_permissions(
    client,
    run_db_fixture,  # noqa: F811
    monkeypatch,
):
    _, sessions, prefix, user = run_db_fixture
    tenant, owner_id, owner, viewer, outsider, experiment = setup(
        client, sessions, prefix, user
    )
    evaluator_id, evaluator = user()
    assert (
        client.post(
            f"/api/v1/tenants/{tenant}/memberships",
            headers=owner,
            json={"user_id": str(evaluator_id), "role": "evaluator"},
        ).status_code
        == 201
    )
    path = experiment("Combinations")
    experiment_id = UUID(path.split("/")[-2])
    with sessions() as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(tenant))
        from app.db.models import Experiment

        dataset_id = session.scalar(
            select(Experiment.dataset_id).where(Experiment.id == experiment_id)
        )
        session.add(
            DatasetItem(
                tenant_id=UUID(tenant),
                dataset_id=dataset_id,
                ordinal=1,
                prompt="Second prompt",
                context="Second context",
                reference_response="Second reference",
            )
        )
        second_config = ProviderConfiguration(
            tenant_id=UUID(tenant),
            provider_id=session.scalar(
                select(ModelProvider.id).where(ModelProvider.name == "OpenAI")
            ),
            name="Second run model",
            model="other-model",
            encrypted_credentials=b"test",
            settings={},
        )
        session.add(second_config)
        session.flush()
        session.add(
            ExperimentModel(
                tenant_id=UUID(tenant),
                experiment_id=experiment_id,
                provider_configuration_id=second_config.id,
                model_name="other-model",
                parameters={},
            )
        )
        session.commit()
    created = client.post(path, headers=owner, json={})
    assert created.status_code == 202, created.text
    run_id = created.json()["id"]
    history = client.get(path + "/history?limit=1&offset=0", headers=viewer)
    assert history.status_code == 200
    assert history.json()["total"] == 1
    assert history.json()["items"][0]["id"] == run_id
    with sessions() as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(tenant))
        source = session.scalar(
            select(DatasetItem).where(
                DatasetItem.dataset_id == dataset_id, DatasetItem.ordinal == 1
            )
        )
        source.prompt = "Changed after run"
        session.commit()
    url = f"{path}/{run_id}/combinations"
    assert client.get(url, headers=outsider).status_code == 404
    assert client.get(url, headers=evaluator).status_code == 403
    first = client.get(url + "?limit=2", headers=viewer)
    assert first.status_code == 200, first.text
    assert first.json()["total"] == 4
    assert len(first.json()["items"]) == 2
    assert all(row["status"] == "pending" for row in first.json()["items"])
    second = client.get(url + "?limit=2&offset=2", headers=viewer).json()
    assert second["total"] == 4
    assert second["items"][0]["prompt"] == "Second prompt"
    assert second["items"][0]["context"] == "Second context"
    assert second["items"][0]["reference_response"] == "Second reference"
    assert {row["model_name"] for row in first.json()["items"]} == {
        "test-model",
        "other-model",
    }
    with sessions() as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(tenant))
        item = session.scalar(
            select(ExperimentRunItem).where(
                ExperimentRunItem.experiment_run_id == UUID(run_id),
                ExperimentRunItem.ordinal == 0,
            )
        )
        models = list(
            session.scalars(
                select(ExperimentRunModel)
                .where(ExperimentRunModel.experiment_run_id == UUID(run_id))
                .order_by(ExperimentRunModel.id)
            )
        )
        first_model_id = models[0].experiment_model_id
        run_model_ids = [model.id for model in models]
        session.add_all(
            [
                ModelResponse(
                    tenant_id=UUID(tenant),
                    experiment_run_id=UUID(run_id),
                    experiment_run_item_id=item.id,
                    experiment_run_model_id=models[0].id,
                    status="completed",
                    response_text="Answer",
                    attempt_count=1,
                    total_tokens=7,
                ),
                ModelResponse(
                    tenant_id=UUID(tenant),
                    experiment_run_id=UUID(run_id),
                    experiment_run_item_id=item.id,
                    experiment_run_model_id=models[1].id,
                    status="running",
                    attempt_count=2,
                ),
            ]
        )
        session.commit()
    rows = client.get(url, headers=viewer).json()["items"]
    assert {row["status"] for row in rows} == {"completed", "running", "pending"}
    assert client.get(url + "?status=running", headers=viewer).json()["total"] == 1
    assert client.get(url + "?status=pending", headers=viewer).json()["total"] == 2
    assert (
        client.get(
            url + f"?experiment_model_id={first_model_id}", headers=viewer
        ).json()["total"]
        == 2
    )
    assert (
        client.get(f"{path}/{run_id}/summary", headers=viewer).json()["total_tokens"]
        == 7
    )
    with sessions() as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(tenant))
        second_item = session.scalar(
            select(ExperimentRunItem).where(
                ExperimentRunItem.experiment_run_id == UUID(run_id),
                ExperimentRunItem.ordinal == 1,
            )
        )
        active_response = session.scalar(
            select(ModelResponse).where(
                ModelResponse.experiment_run_id == UUID(run_id),
                ModelResponse.experiment_run_model_id == run_model_ids[1],
            )
        )
        active_response.status = "failed"
        active_response.error_code = "timeout"
        active_response.error_message = "raw diagnostics must not leak"
        for model_id in run_model_ids:
            session.add(
                ModelResponse(
                    tenant_id=UUID(tenant),
                    experiment_run_id=UUID(run_id),
                    experiment_run_item_id=second_item.id,
                    experiment_run_model_id=model_id,
                    status="completed",
                    response_text="Later answer",
                    attempt_count=1,
                )
            )
        persisted_run = session.get(ExperimentRun, UUID(run_id))
        persisted_run.status = "completed"
        persisted_run.completed_combinations = 4
        persisted_run.successful_combinations = 3
        persisted_run.failed_combinations = 1
        session.commit()
    failed = client.get(url + "?status=failed", headers=viewer).json()
    assert failed["total"] == 1
    assert failed["items"][0]["error_message"] == "The model request timed out."
    assert (
        client.get(f"{path}/{run_id}", headers=viewer).json()["status"] == "completed"
    )
    assert (
        client.get(f"{path}/{run_id}", headers=viewer).json()["failed_combinations"]
        == 1
    )
    monkeypatch.setattr(
        browser_api,
        "current_web_user",
        lambda session, raw: SimpleNamespace(id=owner_id),
    )
    cookie = {"Cookie": "__Host-evalforge_session=opaque"}
    assert client.get(url, headers=cookie).status_code == 200
