"""Dataset item API validation and tenant behavior."""

import asyncio
from uuid import uuid4

import pytest

from app.api.v1.dataset_items import CreateItem, ItemResponse, UpdateItem
from tests.test_tenant_api import tenant_db as item_db_fixture  # noqa: F401


def test_item_contract(client):
    base = "/api/v1/tenants/{tenant_id}/datasets/{dataset_id}/items"
    paths = client.get("/openapi.json").json()["paths"]
    assert {"get", "post"} <= paths[base].keys()
    assert {"get", "patch", "delete"} <= paths[base + "/{item_id}"].keys()
    assert (
        client.get(f"/api/v1/tenants/{uuid4()}/datasets/{uuid4()}/items").status_code
        == 401
    )
    with pytest.raises(ValueError):
        CreateItem(prompt="  ")
    with pytest.raises(ValueError):
        UpdateItem(prompt=None)
    with pytest.raises(ValueError):
        UpdateItem(metadata=None)
    with pytest.raises(ValueError):
        UpdateItem()
    assert UpdateItem(context=None).model_dump(exclude_unset=True) == {"context": None}


def test_item_response_metadata_name():
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    item = ItemResponse.model_validate(
        {
            "id": uuid4(),
            "tenant_id": uuid4(),
            "dataset_id": uuid4(),
            "ordinal": 0,
            "prompt": "Prompt",
            "context": None,
            "reference_response": None,
            "item_metadata": {"key": "value"},
            "created_at": now,
            "updated_at": now,
        }
    )
    assert item.model_dump(by_alias=True)["metadata"] == {"key": "value"}


def test_item_lifecycle(client, item_db_fixture):  # noqa: F811
    _, _, prefix, user = item_db_fixture
    _, owner = user()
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

    first = tenant(owner, "-items-one")
    second = tenant(outsider, "-items-two")
    membership = client.post(
        f"/api/v1/tenants/{first}/memberships",
        headers=owner,
        json={"user_id": str(viewer_id), "role": "viewer"},
    )
    assert membership.status_code == 201, membership.text
    base = f"/api/v1/tenants/{first}/datasets"
    dataset = client.post(base, headers=owner, json={"name": "Inputs"}).json()["id"]
    other_dataset = client.post(base, headers=owner, json={"name": "Other"}).json()[
        "id"
    ]
    path = f"{base}/{dataset}/items"
    assert client.post(path, headers=owner, json={"prompt": " "}).status_code == 422
    assert (
        client.post(
            path, headers=owner, json={"prompt": "a", "metadata": []}
        ).status_code
        == 422
    )
    assert (
        client.post(path, headers=owner, json={"prompt": "a", "ordinal": 8}).status_code
        == 422
    )
    first_item = client.post(
        path,
        headers=owner,
        json={
            "prompt": "Find SQL injection",
            "context": "code",
            "metadata": {"kind": "security"},
        },
    )
    assert first_item.status_code == 201, first_item.text
    item = first_item.json()
    assert item["metadata"] == {"kind": "security"}
    assert item["ordinal"] == 0
    assert client.get(f"{path}/{item['id']}", headers=viewer).status_code == 200
    assert (
        client.post(path, headers=viewer, json={"prompt": "Denied"}).status_code == 403
    )
    second_item = client.post(
        path, headers=owner, json={"prompt": "Find SQL injection"}
    )
    assert second_item.status_code == 201
    assert second_item.json()["ordinal"] == 1
    assert (
        len(
            client.get(
                path, headers=owner, params={"prompt": "SQL", "limit": 1, "offset": 1}
            ).json()
        )
        == 1
    )
    item_path = f"{path}/{item['id']}"
    assert (
        client.get(
            f"{base}/{other_dataset}/items/{item['id']}", headers=owner
        ).status_code
        == 404
    )
    assert client.get(item_path, headers=outsider).status_code == 404
    assert (
        client.get(
            f"/api/v1/tenants/{second}/datasets/{dataset}/items", headers=outsider
        ).status_code
        == 404
    )
    updated = asyncio.run(
        client._request(
            "PATCH", item_path, headers=owner, json={"context": None, "metadata": {}}
        )
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["context"] is None
    assert updated.json()["metadata"] == {}
    assert (
        asyncio.run(
            client._request("PATCH", item_path, headers=owner, json={"prompt": " "})
        ).status_code
        == 422
    )
    client.post(f"{base}/{dataset}/archive", headers=owner)
    assert client.get(item_path, headers=owner).status_code == 200
    assert client.post(path, headers=owner, json={"prompt": "new"}).status_code == 409
    assert (
        asyncio.run(client._request("DELETE", item_path, headers=owner)).status_code
        == 409
    )
    client.post(f"{base}/{dataset}/restore", headers=owner)
    assert (
        asyncio.run(client._request("DELETE", item_path, headers=owner)).status_code
        == 204
    )
    assert client.get(item_path, headers=owner).status_code == 404
