"""Refresh-token lifecycle service tests."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from app.auth.service import InvalidRefreshToken, logout, rotate_refresh_token
from app.core.config import Settings
from app.core.security import access_token_issued_at
from app.db.models.refresh_token import RefreshToken
from app.db.models.user import User


class FakeSession:
    """Minimal session double for transaction-state assertions."""

    def __init__(self, token: RefreshToken | None, user: User | None = None) -> None:
        self.token = token
        self.user = user
        self.added: list[Any] = []
        self.executed: list[Any] = []
        self.commits = 0
        self.rollbacks = 0

    def scalar(self, _statement: Any) -> Any:
        if "min(" in str(_statement):
            return self.token.created_at if self.token else None
        return self.token

    def get(self, _model: Any, _identifier: Any) -> User | None:
        return self.user

    def add(self, value: Any) -> None:
        self.added.append(value)

    def execute(self, statement: Any) -> None:
        self.executed.append(statement)

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


def settings() -> Settings:
    return Settings(jwt_signing_key="a-secure-test-key-containing-32-bytes")


def refresh_token(*, consumed: bool = False) -> RefreshToken:
    now = datetime.now(timezone.utc)
    return RefreshToken(
        user_id=uuid.uuid4(),
        token_hash="a" * 64,
        family_id=uuid.uuid4(),
        expires_at=now + timedelta(days=2),
        consumed_at=now if consumed else None,
        created_at=now,
    )


def test_rotation_consumes_token_and_preserves_absolute_expiry(
    monkeypatch: object,
) -> None:
    from app.auth import service

    token = refresh_token()
    user = User(
        id=token.user_id,
        email="user@example.com",
        password_hash="hash",
        is_active=True,
    )
    session = FakeSession(token, user)
    monkeypatch.setattr(service, "generate_refresh_token", lambda: "successor")

    pair = rotate_refresh_token(
        session,
        raw_token="original",
        settings=settings(),  # type: ignore[arg-type]
    )

    successor = session.added[0]
    assert token.consumed_at is not None
    assert successor.family_id == token.family_id
    assert successor.expires_at == token.expires_at
    assert pair.refresh_token == "successor"
    assert session.commits == 1


def test_replayed_token_revokes_family_before_error() -> None:
    token = refresh_token(consumed=True)
    session = FakeSession(token)

    with pytest.raises(InvalidRefreshToken):
        rotate_refresh_token(
            session,
            raw_token="replayed",
            settings=settings(),  # type: ignore[arg-type]
        )

    assert len(session.executed) == 1
    assert session.commits == 1
    assert session.rollbacks == 0


def test_rotation_keeps_original_authentication_time(monkeypatch: object) -> None:
    from app.auth import service

    token = refresh_token()
    token.created_at = datetime.now(timezone.utc) - timedelta(hours=1)
    reset_at = token.created_at + timedelta(minutes=30)
    user = User(
        id=token.user_id,
        email="user@example.com",
        password_hash="hash",
        password_reset_at=reset_at,
        is_active=True,
    )
    session = FakeSession(token, user)
    monkeypatch.setattr(service, "generate_refresh_token", lambda: "successor")
    pair = rotate_refresh_token(
        session,
        raw_token="original",
        settings=settings(),  # type: ignore[arg-type]
    )
    assert (
        abs(
            (
                access_token_issued_at(pair.access_token, settings()) - token.created_at
            ).total_seconds()
        )
        < 0.001
    )


def test_unknown_logout_is_idempotent() -> None:
    session = FakeSession(None)

    logout(session, raw_token="unknown")  # type: ignore[arg-type]

    assert session.executed == []
    assert session.commits == 1
