"""Password, access-token and opaque-token security primitives."""

from __future__ import annotations

import hashlib
import secrets
import threading
from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash

from app.core.config import Settings

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_TYPE = "access"
MAX_PASSWORD_CHARACTERS = 128
MAX_PASSWORD_BYTES = 512
MAX_TOKEN_CHARACTERS = 4096

_password_hash = PasswordHash.recommended()
# This valid hash is unrelated to any account and equalizes unknown-user work.
_dummy_hash = _password_hash.hash(secrets.token_urlsafe(32))
_argon2_semaphores: dict[int, threading.BoundedSemaphore] = {}
_semaphore_lock = threading.Lock()


class InvalidAccessToken(Exception):
    """Raised when an access token cannot be safely accepted."""


def validate_password_input(password: str) -> None:
    """Enforce password bounds before invoking Argon2."""
    if (
        not password
        or len(password) > MAX_PASSWORD_CHARACTERS
        or len(password.encode("utf-8")) > MAX_PASSWORD_BYTES
    ):
        raise ValueError("invalid password length")


def hash_password(password: str) -> str:
    """Hash a bounded password with the recommended Argon2id profile."""
    validate_password_input(password)
    return _password_hash.hash(password)


def _argon2_semaphore(concurrency: int) -> threading.BoundedSemaphore:
    with _semaphore_lock:
        return _argon2_semaphores.setdefault(
            concurrency, threading.BoundedSemaphore(concurrency)
        )


def verify_password(
    password: str,
    password_hash: str | None,
    *,
    max_concurrency: int,
) -> bool:
    """Verify a password with bounded Argon2 concurrency and dummy-user work."""
    candidate_hash = password_hash or _dummy_hash
    with _argon2_semaphore(max_concurrency):
        try:
            valid = _password_hash.verify(password, candidate_hash)
        except (TypeError, ValueError):
            valid = False
    return valid and password_hash is not None


def create_access_token(
    user_id: object,
    settings: Settings,
    *,
    now: datetime | None = None,
    auth_time: datetime | None = None,
) -> tuple[str, int]:
    """Create a signed access token and return it with its lifetime in seconds."""
    issued_at = now or datetime.now(timezone.utc)
    lifetime = timedelta(minutes=settings.access_token_minutes)
    expires_at = issued_at + lifetime
    claims = {
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "sub": str(user_id),
        "iat": issued_at,
        "auth_time": (auth_time or issued_at).timestamp(),
        "exp": expires_at,
        "token_type": ACCESS_TOKEN_TYPE,
    }
    encoded = jwt.encode(
        claims,
        settings.jwt_signing_key.get_secret_value(),
        algorithm=JWT_ALGORITHM,
    )
    return encoded, int(lifetime.total_seconds())


def decode_access_token(token: str, settings: Settings) -> str:
    """Validate the complete access-token profile and return its subject."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_signing_key.get_secret_value(),
            algorithms=[JWT_ALGORITHM],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={"require": ["iss", "aud", "sub", "iat", "exp", "token_type"]},
        )
    except jwt.PyJWTError as exc:
        raise InvalidAccessToken from exc
    subject = claims.get("sub")
    if claims.get("token_type") != ACCESS_TOKEN_TYPE or not isinstance(subject, str):
        raise InvalidAccessToken
    return subject


def access_token_issued_at(token: str, settings: Settings) -> datetime:
    """Read the server-signed issuance time after full JWT validation."""
    decode_access_token(token, settings)
    claims = jwt.decode(
        token,
        settings.jwt_signing_key.get_secret_value(),
        algorithms=[JWT_ALGORITHM],
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
    )
    stamp = claims.get("auth_time", claims["iat"])
    if not isinstance(stamp, (int, float)):
        raise InvalidAccessToken
    return datetime.fromtimestamp(stamp, timezone.utc)


def generate_refresh_token() -> str:
    """Create an opaque token containing 256 bits of randomness."""
    return secrets.token_urlsafe(32)


def digest_refresh_token(token: str) -> str:
    """Return the storage-safe SHA-256 hexadecimal digest of an opaque token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
