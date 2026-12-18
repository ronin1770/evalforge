"""P3-03 public auth contract checks without a database."""

from types import SimpleNamespace
from uuid import uuid4

from app.api.v1 import auth
from tests.client import ASGITestClient


def test_signup_requires_workspace_name(client: ASGITestClient) -> None:
    response = client.post(
        "/api/v1/auth/signup",
        json={
            "name": "Person",
            "email": "person@example.com",
            "password": "valid-password",
        },
    )
    assert response.status_code == 422
    assert "password" not in response.text


def test_signup_returns_only_server_provisioned_ids(
    client: ASGITestClient, monkeypatch: object
) -> None:
    user_id, tenant_id = uuid4(), uuid4()

    async def allow(*args: object, **kwargs: object) -> None:
        return None

    async def provision(*args: object, **kwargs: object):
        return SimpleNamespace(id=user_id), SimpleNamespace(id=tenant_id, name="Team")

    monkeypatch.setattr(auth, "_consume_or_reject", allow)
    monkeypatch.setattr(auth.asyncio, "to_thread", provision)
    response = client.post(
        "/api/v1/auth/signup",
        json={
            "name": "Person",
            "workspace_name": "Team",
            "email": "person@example.com",
            "password": "valid-password",
        },
    )
    assert response.status_code == 201
    assert response.json() == {
        "user_id": str(user_id),
        "tenant_id": str(tenant_id),
        "tenant_name": "Team",
    }
    assert "password" not in response.text


def test_web_mutations_require_expected_origin(client: ASGITestClient) -> None:
    response = client.post(
        "/api/v1/auth/web/login",
        headers={"origin": "https://other.example"},
        json={"email": "person@example.com", "password": "valid-password"},
    )
    assert response.status_code == 403
