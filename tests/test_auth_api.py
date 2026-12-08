"""Authentication HTTP contract tests without a live database."""

import uuid
from datetime import datetime, timezone

from app.auth.dependencies import get_current_user
from app.auth.service import EmailAlreadyRegistered, TokenPair
from app.core.exceptions import APIContractError
from app.db.models.user import User
from tests.client import ASGITestClient


def test_public_registration_returns_only_user_profile(
    client: ASGITestClient, monkeypatch: object
) -> None:
    from app.api.v1 import auth

    user = User(
        id=uuid.uuid4(),
        email="user@example.com",
        password_hash="not-returned",
        is_active=True,
        created_at=datetime.now(timezone.utc),
    )

    async def allow_request(*args: object, **kwargs: object) -> None:
        return None

    async def create_user(*args: object, **kwargs: object) -> User:
        return user

    monkeypatch.setattr(auth, "_consume_or_reject", allow_request)
    monkeypatch.setattr(auth.asyncio, "to_thread", create_user)
    response = client.post(
        "/api/v1/auth/register",
        json={"email": " User@Example.com ", "password": "valid-password"},
    )

    assert response.status_code == 201
    assert response.json()["email"] == "user@example.com"
    assert set(response.json()) == {"id", "email", "is_active", "created_at"}
    assert "password" not in response.text
    assert "token" not in response.text


def test_duplicate_registration_returns_conflict(
    client: ASGITestClient, monkeypatch: object
) -> None:
    from app.api.v1 import auth

    async def allow_request(*args: object, **kwargs: object) -> None:
        return None

    async def duplicate_user(*args: object, **kwargs: object) -> None:
        raise EmailAlreadyRegistered

    monkeypatch.setattr(auth, "_consume_or_reject", allow_request)
    monkeypatch.setattr(auth.asyncio, "to_thread", duplicate_user)
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "user@example.com", "password": "valid-password"},
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Email already registered"}


def test_login_contract_and_no_store(
    client: ASGITestClient, monkeypatch: object
) -> None:
    from app.api.v1 import auth

    async def allow_request(*args: object, **kwargs: object) -> None:
        return None

    async def successful_login(*args: object, **kwargs: object) -> TokenPair:
        return TokenPair("access", "refresh", 900)

    monkeypatch.setattr(auth, "_consume_or_reject", allow_request)
    monkeypatch.setattr(auth.asyncio, "to_thread", successful_login)
    response = client.post(
        "/api/v1/auth/login",
        json={"email": " User@Example.com ", "password": "valid-password"},
    )

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "access_token": "access",
        "refresh_token": "refresh",
        "token_type": "bearer",
        "expires_in": 900,
    }


def test_auth_validation_error_is_sanitized(client: ASGITestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.com", "password": ""},
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid request"}
    assert "password" not in response.text


def test_rate_limit_contract_includes_retry_after(
    client: ASGITestClient, monkeypatch: object
) -> None:
    from app.api.v1 import auth

    async def reject_request(*args: object, **kwargs: object) -> None:
        raise APIContractError(
            "Too many requests",
            status_code=429,
            headers={"Retry-After": "30"},
        )

    monkeypatch.setattr(auth, "_consume_or_reject", reject_request)
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.com", "password": "valid-password"},
    )

    assert response.status_code == 429
    assert response.headers["retry-after"] == "30"
    assert response.json() == {"detail": "Too many requests"}


def test_request_body_limit_uses_auth_contract(client: ASGITestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        content=b"x" * (16 * 1024 + 1),
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 413
    assert response.json() == {"detail": "Request too large"}


def test_missing_access_token_has_bearer_challenge(client: ASGITestClient) -> None:
    response = client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {"detail": "Invalid or missing access token"}


def test_me_returns_exact_public_fields(client: ASGITestClient) -> None:
    user = User(
        id=uuid.uuid4(),
        email="user@example.com",
        password_hash="not-returned",
        is_active=True,
        created_at=datetime.now(timezone.utc),
    )
    async def current_user() -> User:
        return user

    client.app.dependency_overrides[get_current_user] = current_user

    response = client.get("/api/v1/auth/me")

    assert response.status_code == 200
    assert set(response.json()) == {"id", "email", "is_active", "created_at"}
    assert "password_hash" not in response.text
