"""P2-10 experiment contracts and runtime-role integration."""

import asyncio
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select

from app.db.models import (
    DatasetItem,
    ProviderConfiguration,
)
from app.db.tenant_context import set_identity, set_tenant
from tests.test_tenant_api import tenant_db as experiment_db_fixture  # noqa: F401


def patch(client, path, headers, values):
    return asyncio.run(client._request("PATCH", path, headers=headers, json=values))


def delete(client, path, headers):
    return asyncio.run(client._request("DELETE", path, headers=headers))


def test_routes_and_auth(client):
    base = "/api/v1/tenants/{tenant_id}/experiments"
    paths = client.get("/openapi.json").json()["paths"]
    assert {"post", "get"} <= paths[base].keys()
    assert {"get", "patch", "delete"} <= paths[base + "/{experiment_id}"].keys()
    assert client.get(base.replace("{tenant_id}", str(uuid4()))).status_code == 401


def test_status_migration_backfills_runs(monkeypatch):
    path = (
        Path(__file__).parents[1]
        / "alembic/versions/20261216_0010_experiment_status.py"
    )
    spec = spec_from_file_location("experiment_status_migration", path)
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    statements = []
    monkeypatch.setattr(migration.op, "execute", statements.append)
    monkeypatch.setattr(migration.op, "add_column", lambda *a, **kw: None)
    monkeypatch.setattr(migration.op, "create_check_constraint", lambda *a, **kw: None)
    migration.upgrade()
    assert len(statements) == 1
    assert "SET status = 'archived'" in statements[0]
    assert "r.tenant_id = e.tenant_id" in statements[0]
    assert "r.experiment_id = e.id" in statements[0]


def test_crud_lifecycle_and_tenant_isolation(client, experiment_db_fixture):  # noqa: F811
    _, sessions, prefix, user = experiment_db_fixture
    owner_id, owner = user()
    viewer_id, viewer = user()
    _, outsider = user()
    first = client.post(
        "/api/v1/tenants", headers=owner, json={"name": "A", "slug": prefix + "-a"}
    ).json()["id"]
    second = client.post(
        "/api/v1/tenants", headers=outsider, json={"name": "B", "slug": prefix + "-b"}
    ).json()["id"]
    client.post(
        f"/api/v1/tenants/{first}/memberships",
        headers=owner,
        json={"user_id": str(viewer_id), "role": "viewer"},
    )
    datasets = f"/api/v1/tenants/{first}/datasets"
    dataset = client.post(datasets, headers=owner, json={"name": "Data"}).json()
    other_dataset = client.post(
        f"/api/v1/tenants/{second}/datasets", headers=outsider, json={"name": "Other"}
    ).json()
    base = f"/api/v1/tenants/{first}/experiments"
    assert (
        client.post(
            base,
            headers=owner,
            json={"name": "Cross", "dataset_id": other_dataset["id"]},
        ).status_code
        == 404
    )
    assert (
        client.post(
            base, headers=viewer, json={"name": "No", "dataset_id": dataset["id"]}
        ).status_code
        == 403
    )
    created = client.post(
        base, headers=owner, json={"name": "Evaluation", "dataset_id": dataset["id"]}
    )
    assert created.status_code == 201, created.text
    experiment = created.json()
    path = f"{base}/{experiment['id']}"
    assert experiment["status"] == "draft" and experiment["models"] == []
    assert client.get(base, headers=viewer).json()[0]["id"] == experiment["id"]
    assert client.get(path, headers=outsider).status_code == 404
    assert (
        client.get(
            f"/api/v1/tenants/{second}/experiments/{experiment['id']}", headers=outsider
        ).status_code
        == 404
    )
    assert patch(client, path, owner, {"status": "active"}).status_code == 422
    assert (
        patch(client, path, owner, {"description": "Updated"}).json()["description"]
        == "Updated"
    )
    assert delete(client, path, viewer).status_code == 403
    assert delete(client, path, owner).status_code == 204
    assert client.get(path, headers=owner).status_code == 404


def test_association_snapshot_activation_and_delete(client, experiment_db_fixture):  # noqa: F811
    _, sessions, prefix, user = experiment_db_fixture
    owner_id, owner = user()
    tenant = client.post(
        "/api/v1/tenants", headers=owner, json={"name": "A", "slug": prefix + "-a"}
    ).json()["id"]
    dataset = client.post(
        f"/api/v1/tenants/{tenant}/datasets", headers=owner, json={"name": "Data"}
    ).json()
    with sessions() as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(tenant))
        from app.db.models import ModelProvider

        provider_id = session.scalar(
            select(ModelProvider.id).where(ModelProvider.name == "OpenAI")
        )
        configuration = ProviderConfiguration(
            tenant_id=UUID(tenant),
            provider_id=provider_id,
            name="Test",
            model="original",
            temperature=0.4,
            encrypted_credentials=b"test",
            settings={},
        )
        session.add(configuration)
        session.add(
            DatasetItem(
                tenant_id=UUID(tenant),
                dataset_id=UUID(dataset["id"]),
                ordinal=0,
                prompt="Hi",
            )
        )
        session.commit()
        configuration_id = str(configuration.id)
    base = f"/api/v1/tenants/{tenant}/experiments"
    invalid = client.post(
        base,
        headers=owner,
        json={
            "name": "Dup",
            "dataset_id": dataset["id"],
            "provider_configuration_ids": [configuration_id, configuration_id],
        },
    )
    assert invalid.status_code == 422
    created = client.post(
        base,
        headers=owner,
        json={
            "name": "Test",
            "dataset_id": dataset["id"],
            "provider_configuration_ids": [configuration_id],
        },
    )
    assert created.status_code == 201, created.text
    path = f"{base}/{created.json()['id']}"
    assert created.json()["models"][0]["model_name"] == "original"
    assert created.json()["models"][0]["parameters"] == {"temperature": 0.4}
    with sessions() as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(tenant))
        configuration = session.scalar(
            select(ProviderConfiguration).where(
                ProviderConfiguration.id == UUID(configuration_id)
            )
        )
        configuration.model = "changed"
        session.commit()
    assert (
        client.get(path, headers=owner).json()["models"][0]["model_name"] == "original"
    )
    active = patch(client, path, owner, {"status": "active"})
    assert active.status_code == 200, active.text
    assert active.json()["models"][0]["model_name"] == "original"
    assert (
        patch(client, path, owner, {"provider_configuration_ids": []}).status_code
        == 409
    )
    assert delete(client, path, owner).status_code == 409
    assert patch(client, path, owner, {"status": "archived"}).status_code == 200
    assert patch(client, path, owner, {"name": "No"}).status_code == 409
    assert delete(client, path, owner).status_code == 409


def test_configuration_locks_are_ordered_and_eligibility_is_checked(monkeypatch):
    from types import SimpleNamespace

    import pytest

    from app.core.exceptions import ApplicationError
    from app.tenancy import experiments as service

    first, second = sorted([uuid4(), uuid4()])
    values = {
        first: SimpleNamespace(
            id=first,
            is_active=True,
            model="model-a",
            settings={},
            provider_id=uuid4(),
            max_output_tokens=10,
            temperature=None,
        ),
        second: SimpleNamespace(
            id=second,
            is_active=True,
            model="model-b",
            settings={},
            provider_id=uuid4(),
            max_output_tokens=10,
            temperature=None,
        ),
    }
    locked = []

    def get_locked(_session, _context, configuration_id, *, lock=False):
        assert lock
        locked.append(configuration_id)
        return values[configuration_id]

    monkeypatch.setattr(service, "get_configuration", get_locked)
    session = SimpleNamespace(scalar=lambda statement: "OpenAI")
    assert len(service._configurations(session, None, [second, first])) == 2
    assert locked == [first, second]
    values[first].is_active = False
    with pytest.raises(ApplicationError) as error:
        service._configurations(session, None, [first])
    assert error.value.status_code == 422
    values[first].is_active = True
    values[first].model = "  "
    with pytest.raises(ApplicationError) as error:
        service._configurations(session, None, [first])
    assert error.value.status_code == 422
    values[first].model = None
    with pytest.raises(ApplicationError) as error:
        service._configurations(session, None, [first])
    assert error.value.status_code == 422


def test_concurrent_configuration_disable_blocks_activation(
    client, experiment_db_fixture  # noqa: F811
):
    from threading import Event, Thread

    from app.db.models import ModelProvider, Tenant

    _, sessions, prefix, user = experiment_db_fixture
    owner_id, owner = user()
    tenant = client.post(
        "/api/v1/tenants",
        headers=owner,
        json={"name": "Race", "slug": prefix + "-race"},
    ).json()["id"]
    dataset = client.post(
        f"/api/v1/tenants/{tenant}/datasets",
        headers=owner,
        json={"name": "Data"},
    ).json()
    with sessions() as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(tenant))
        provider_id = session.scalar(
            select(ModelProvider.id).where(ModelProvider.name == "OpenAI")
        )
        configuration = ProviderConfiguration(
            tenant_id=UUID(tenant),
            provider_id=provider_id,
            name="Race",
            model="model",
            encrypted_credentials=b"test",
            settings={},
        )
        session.add(configuration)
        session.add(
            DatasetItem(
                tenant_id=UUID(tenant),
                dataset_id=UUID(dataset["id"]),
                ordinal=0,
                prompt="Hi",
            )
        )
        session.commit()
        configuration_id = configuration.id
    base = f"/api/v1/tenants/{tenant}/experiments"
    created = client.post(
        base,
        headers=owner,
        json={
            "name": "Race",
            "dataset_id": dataset["id"],
            "provider_configuration_ids": [str(configuration_id)],
        },
    )
    assert created.status_code == 201, created.text
    entered, release = Event(), Event()

    def disable():
        with sessions() as session:
            set_identity(session, owner_id)
            set_tenant(session, UUID(tenant))
            session.scalar(
                select(Tenant.id).where(Tenant.id == UUID(tenant)).with_for_update()
            )
            configuration = session.scalar(
                select(ProviderConfiguration)
                .where(ProviderConfiguration.id == configuration_id)
                .with_for_update()
            )
            configuration.is_active = False
            entered.set()
            assert release.wait(10)
            session.commit()

    worker = Thread(target=disable)
    worker.start()
    assert entered.wait(10)
    try:
        # The update waits on the same tenant row, then sees the committed disable.
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(
                patch,
                client,
                f"{base}/{created.json()['id']}",
                owner,
                {"status": "active"},
            )
            release.set()
            response = pending.result(timeout=15)
        assert response.status_code == 422, response.text
        assert (
            client.get(f"{base}/{created.json()['id']}", headers=owner).json()["status"]
            == "draft"
        )
    finally:
        release.set()
        worker.join(timeout=10)
