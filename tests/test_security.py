"""Authentication security primitive tests."""

from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.core.config import Settings
from app.core.security import (
    InvalidAccessToken,
    create_access_token,
    decode_access_token,
    digest_refresh_token,
    generate_refresh_token,
    hash_password,
    verify_password,
)


def settings() -> Settings:
    return Settings(jwt_signing_key="a-secure-test-key-containing-32-bytes")


def test_password_hash_is_argon2_and_verifies() -> None:
    hashed = hash_password("correct horse battery staple")

    assert hashed.startswith("$argon2id$")
    assert verify_password(
        "correct horse battery staple", hashed, max_concurrency=1
    )
    assert not verify_password("incorrect", hashed, max_concurrency=1)
    assert not verify_password("anything", None, max_concurrency=1)


def test_access_token_round_trip() -> None:
    token, expires_in = create_access_token("user-id", settings())

    assert decode_access_token(token, settings()) == "user-id"
    assert expires_in == 900


@pytest.mark.parametrize(
    "claims_update",
    [
        {"iss": "unexpected"},
        {"aud": "unexpected"},
        {"token_type": "refresh"},
    ],
)
def test_access_token_rejects_invalid_claims(claims_update: dict[str, str]) -> None:
    configured = settings()
    now = datetime.now(timezone.utc)
    claims = {
        "iss": configured.jwt_issuer,
        "aud": configured.jwt_audience,
        "sub": "user-id",
        "iat": now,
        "exp": now + timedelta(minutes=5),
        "token_type": "access",
    }
    claims.update(claims_update)
    token = jwt.encode(
        claims, configured.jwt_signing_key.get_secret_value(), algorithm="HS256"
    )

    with pytest.raises(InvalidAccessToken):
        decode_access_token(token, configured)


def test_refresh_token_has_expected_entropy_and_digest_shape() -> None:
    token = generate_refresh_token()
    digest = digest_refresh_token(token)

    assert len(token) == 43
    assert len(digest) == 64
    assert digest != token
