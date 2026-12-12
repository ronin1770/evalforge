"""Dataset API contract and tenant isolation."""

import asyncio
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Experiment
from app.db.tenant_context import set_identity, set_tenant
from tests.test_tenant_api import tenant_db as dataset_db_fixture  # noqa: F401


def test_dataset_openapi(client):
    paths = client.get("/openapi.json").json()["paths"]
    base = "/api/v1/tenants/{tenant_id}/datasets"
    assert {"get", "post"} <= paths[base].keys()
    assert {"get", "patch", "delete"} <= paths[base + "/{dataset_id}"].keys()
    assert "post" in paths[base + "/{dataset_id}/archive"]
    assert "post" in paths[base + "/{dataset_id}/restore"]
    assert client.get(f"/api/v1/tenants/{uuid4()}/datasets").status_code == 401


def test_dataset_lifecycle_and_isolation(client, dataset_db_fixture):  # noqa: F811
    engine, _, prefix, user = dataset_db_fixture
    owner_id, owner = user()
    viewer_id, viewer = user()
    _, outsider = user()

    def tenant(headers, suffix):
        response = client.post(
            "/api/v1/tenants",
            headers=headers,
            json={"name": "Workspace", "slug": prefix + suffix},
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    first = tenant(owner, "-one")
    second = tenant(outsider, "-two")
    membership = client.post(
        f"/api/v1/tenants/{first}/memberships",
        headers=owner,
        json={"user_id": str(viewer_id), "role": "viewer"},
    )
    assert membership.status_code == 201, membership.text
    base = f"/api/v1/tenants/{first}/datasets"
    other = f"/api/v1/tenants/{second}/datasets"

    assert client.post(base, headers=owner, json={"name": " "}).status_code == 422
    assert (
        client.post(
            base, headers=owner, json={"name": "A", "tenant_id": second}
        ).status_code
        == 422
    )
    created = client.post(base, headers=owner, json={"name": "Alpha"})
    assert created.status_code == 201, created.text
    item = created.json()
    assert item["tenant_id"] == first
    assert item["created_by"] == str(owner_id)
    path = f"{base}/{item['id']}"
    assert client.post(base, headers=owner, json={"name": "Alpha"}).status_code == 409
    assert (
        client.post(other, headers=outsider, json={"name": "Alpha"}).status_code == 201
    )
    assert client.get(base, headers=viewer).json()[0]["id"] == item["id"]
    assert client.post(base, headers=viewer, json={"name": "Denied"}).status_code == 403
    assert client.get(base, headers=outsider).status_code == 404
    assert client.get(path, headers=outsider).status_code == 404
    assert client.get(f"{other}/{item['id']}", headers=outsider).status_code == 404
    assert client.get(
        base, headers=owner, params={"name": "alp", "status": "active", "limit": 1}
    ).json() == [item]
    assert (
        asyncio.run(
            client._request("PATCH", path, headers=owner, json={"tenant_id": second})
        ).status_code
        == 422
    )
    updated = asyncio.run(
        client._request("PATCH", path, headers=owner, json={"description": "Test"})
    )
    assert updated.status_code == 200
    assert updated.json()["description"] == "Test"
    archived = client.post(path + "/archive", headers=owner)
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    assert archived.json()["archived_at"] is not None
    assert client.get(base, headers=owner, params={"status": "active"}).json() == []
    assert (
        asyncio.run(
            client._request("PATCH", path, headers=owner, json={"name": "New"})
        ).status_code
        == 409
    )
    assert client.post(base, headers=owner, json={"name": "Alpha"}).status_code == 409
    assert client.post(path + "/restore", headers=owner).json()["status"] == "active"

    with Session(engine) as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(first))
        session.add(
            Experiment(
                tenant_id=UUID(first), dataset_id=UUID(item["id"]), name="Dependency"
            )
        )
        session.commit()
    assert (
        asyncio.run(client._request("DELETE", path, headers=owner)).status_code == 409
    )
    with Session(engine) as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(first))
        dependency = session.scalar(
            select(Experiment).where(Experiment.dataset_id == UUID(item["id"]))
        )
        session.delete(dependency)
        session.commit()
    assert (
        asyncio.run(client._request("DELETE", path, headers=owner)).status_code == 204
    )
    assert client.get(path, headers=owner).status_code == 404
