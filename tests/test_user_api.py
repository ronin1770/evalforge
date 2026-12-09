"""User profile and tenant directory contracts."""

import asyncio
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.db.models import Membership, Role, User
from tests.test_tenant_api import tenant_db  # noqa: F401

PROFILE = "/api/v1/users/me"
DIRECTORY = "/api/v1/tenants/{tenant_id}/users"
DIRECTORY_FIELDS = {"id", "email", "display_name", "is_active"}


def patch(client, path, **kwargs):
    return asyncio.run(client._request("PATCH", path, **kwargs))


def test_user_routes_and_authentication(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert set(paths[PROFILE]) == {"get", "patch"}
    assert set(paths[DIRECTORY]) == {"get"}
    assert set(paths[DIRECTORY + "/{user_id}"]) == {"get"}
    assert "/api/v1/users/{user_id}/status" not in paths
    assert client.get(PROFILE).status_code == 401
    assert patch(client, PROFILE, json={"display_name": "Ada"}).status_code == 401
    assert client.get(DIRECTORY.format(tenant_id=uuid4())).status_code == 401


@pytest.fixture
def authenticated_client(client):
    now = datetime.now(timezone.utc)

    async def current_user():
        return User(
            id=uuid4(),
            email="test@example.test",
            is_active=True,
            created_at=now,
            updated_at=now,
        )

    client.app.dependency_overrides[get_current_user] = current_user
    return client


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"display_name": None},
        {"display_name": True},
        {"display_name": "  "},
        {"display_name": "x" * 256},
        {"display_name": "Alice\x00"},
        *(
            {"display_name": "Alice", field: "protected"}
            for field in (
                "id",
                "email",
                "role",
                "memberships",
                "is_active",
                "password_hash",
            )
        ),
    ],
)
def test_profile_rejects_invalid_updates(authenticated_client, payload):
    response = patch(authenticated_client, PROFILE, json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize(
    "suffix", ["?page=0", "?page=x", "?page_size=0", "?page_size=101", "/bad-id"]
)
def test_directory_rejects_invalid_parameters(authenticated_client, suffix):
    path = DIRECTORY.format(tenant_id=uuid4())
    assert authenticated_client.get(path + suffix).status_code == 422
    assert (
        authenticated_client.get(DIRECTORY.format(tenant_id="invalid")).status_code
        == 422
    )


def test_profile_and_directory_isolation(client, tenant_db):  # noqa: F811
    engine, _, prefix, account = tenant_db
    owner_a_id, owner_a = account()
    owner_b_id, owner_b = account()
    shared_id, shared = account()
    inactive_id, inactive = account(active=False)
    suspended_id, _ = account()

    def create_tenant(suffix, headers):
        response = client.post(
            "/api/v1/tenants",
            headers=headers,
            json={"name": "Research", "slug": prefix + suffix},
        )
        assert response.status_code == 201
        return UUID(response.json()["id"])

    a = create_tenant("-a", owner_a)
    b = create_tenant("-b", owner_b)
    with Session(engine) as session:
        roles = dict(session.execute(select(Role.name, Role.id)).all())
        session.add_all(
            Membership(
                tenant_id=tenant, user_id=user, role_id=roles[role], status=state
            )
            for tenant, user, role, state in [
                (a, shared_id, "admin", "active"),
                (b, shared_id, "viewer", "active"),
                (a, inactive_id, "viewer", "active"),
                (a, suspended_id, "viewer", "suspended"),
            ]
        )
        session.commit()

    original = client.get(PROFILE, headers=shared).json()
    assert original["id"] == str(shared_id)
    assert original["display_name"] is None
    assert client.get(PROFILE, headers=inactive).status_code == 401
    updated = patch(
        client, PROFILE, headers=shared, json={"display_name": "  Ada 100%  "}
    )
    assert updated.status_code == 200
    profile = updated.json()
    assert set(profile) == DIRECTORY_FIELDS | {"created_at", "updated_at"}
    assert profile["created_at"] == original["created_at"]
    assert datetime.fromisoformat(
        profile["updated_at"].replace("Z", "+00:00")
    ) > datetime.fromisoformat(original["updated_at"].replace("Z", "+00:00"))
    assert profile["display_name"] == "Ada 100%"
    assert client.get(PROFILE, headers=shared).json() == profile
    assert client.get(PROFILE, headers=owner_a).json()["display_name"] is None

    path_a = DIRECTORY.format(tenant_id=a)
    path_b = DIRECTORY.format(tenant_id=b)
    for path, headers, expected in [
        (path_a, shared, {owner_a_id, shared_id, inactive_id}),
        (path_b, owner_b, {owner_b_id, shared_id}),
    ]:
        response = client.get(path, headers=headers)
        assert response.status_code == 200
        body = response.json()
        assert body["page"] == 1
        assert body["page_size"] == 20
        assert body["total"] == len(expected)
        assert [item["id"] for item in body["items"]] == sorted(map(str, expected))
        assert all(set(item) == DIRECTORY_FIELDS for item in body["items"])
        detail = client.get(f"{path}/{shared_id}", headers=headers).json()
        assert detail == {field: profile[field] for field in DIRECTORY_FIELDS}

    assert (
        client.get(f"{path_a}/{inactive_id}", headers=owner_a).json()["is_active"]
        is False
    )
    for suffix in ("", "?search=ada", f"/{shared_id}"):
        assert client.get(path_b + suffix, headers=owner_a).status_code == 404
        assert client.get(path_b + suffix, headers=shared).status_code == 403
    missing = client.get(f"{path_a}/{uuid4()}", headers=owner_a)
    assert missing.status_code == 404
    for user_id in (owner_b_id, suspended_id):
        outside = client.get(f"{path_a}/{user_id}", headers=owner_a)
        assert outside.status_code == 404
        assert outside.json() == missing.json()

    for search in ("ADA 100%", "%", profile["email"].upper()):
        body = client.get(path_a, headers=owner_a, params={"search": search}).json()
        assert body["total"] == 1
        assert [item["id"] for item in body["items"]] == [str(shared_id)]
    outsider_email = client.get(PROFILE, headers=owner_b).json()["email"]
    assert (
        client.get(path_a, headers=owner_a, params={"search": outsider_email}).json()[
            "total"
        ]
        == 0
    )
    for page, user_id in enumerate(sorted((owner_a_id, shared_id, inactive_id)), 1):
        body = client.get(f"{path_a}?page={page}&page_size=1", headers=owner_a).json()
        assert body["total"] == 3
        assert body["page"] == page
        assert [item["id"] for item in body["items"]] == [str(user_id)]
    assert client.get(f"{path_a}?page=4&page_size=1", headers=owner_a).json() == {
        "items": [],
        "page": 4,
        "page_size": 1,
        "total": 3,
    }

    for headers in (owner_a, shared):
        assert (
            patch(
                client,
                f"/api/v1/users/{inactive_id}/status",
                headers=headers,
                json={"is_active": True},
            ).status_code
            == 404
        )

    assert (
        client.post(f"/api/v1/tenants/{a}/deactivate", headers=owner_a).status_code
        == 200
    )
    assert client.get(path_a, headers=owner_a).status_code == 404
    assert client.get(f"{path_a}/{shared_id}", headers=shared).status_code == 404
