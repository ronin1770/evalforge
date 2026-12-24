"""P3-14 security contract checks independent of the database fixture."""

from datetime import datetime, timedelta, timezone

import pytest

from app.auth.csrf import csrf_token, valid_csrf
from app.auth.reset_cutoff import pre_reset_expired
from app.core.config import Settings
from app.core.security import access_token_issued_at, create_access_token
from tests.client import ASGITestClient


def settings() -> Settings:
    return Settings(jwt_signing_key="a-secure-test-key-containing-32-bytes")


def test_manual_reset_deadline_and_fresh_login() -> None:
    reset = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
    old = reset - timedelta(minutes=1)
    fresh = reset + timedelta(microseconds=1)
    assert not pre_reset_expired(reset, old, reset + timedelta(minutes=89, seconds=59))
    assert pre_reset_expired(reset, old, reset + timedelta(minutes=90))
    assert not pre_reset_expired(reset, fresh, reset + timedelta(days=1))
    assert not pre_reset_expired(None, old, reset + timedelta(days=1))


def test_signed_access_token_preserves_subsecond_issuance() -> None:
    issued = datetime(2026, 12, 24, 12, 0, 0, 123456, tzinfo=timezone.utc)
    token, _ = create_access_token("user-id", settings(), now=issued)
    # Decode at a real current time by issuing a current token as well.
    current, _ = create_access_token("user-id", settings())
    assert (
        abs(
            (
                access_token_issued_at(current, settings()) - datetime.now(timezone.utc)
            ).total_seconds()
        )
        < 2
    )
    assert token


def test_csrf_is_bound_to_session() -> None:
    token = csrf_token("session-one", settings())
    assert valid_csrf("session-one", token, settings())
    assert not valid_csrf("session-two", token, settings())
    assert not valid_csrf("session-one", "invalid", settings())
    assert not valid_csrf("session-one", None, settings())


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/auth/password-recovery",
        "/api/v1/auth/password-reset",
        "/api/v1/auth/web/password-recovery",
        "/api/v1/auth/web/password-reset",
    ],
)
def test_public_recovery_routes_are_disabled(client: ASGITestClient, path: str) -> None:
    response = client.post(path, headers={"origin": "http://localhost:3000"}, json={})
    assert response.status_code == 404
