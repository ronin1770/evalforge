"""Database-backed login, refresh rotation and logout workflows."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import record_event, record_outcome
from app.auth.reset_cutoff import family_started_at, pre_reset_expired
from app.core.config import Settings
from app.core.security import (
    create_access_token,
    digest_refresh_token,
    generate_refresh_token,
    hash_password,
    verify_password,
)
from app.db.models.refresh_token import RefreshToken
from app.db.models.user import User
from app.db.tenant_context import set_identity


class InvalidCredentials(Exception):
    """Raised for every intentionally indistinguishable login failure."""


class InvalidRefreshToken(Exception):
    """Raised when refresh credentials cannot be accepted."""


class EmailAlreadyRegistered(Exception):
    """Raised when normalized email uniqueness prevents registration."""


@dataclass(frozen=True)
class TokenPair:
    """A newly issued bearer and refresh token pair."""

    access_token: str
    refresh_token: str
    expires_in: int


def normalize_email(email: str) -> str:
    """Apply the project's canonical email normalization policy."""
    return email.strip().lower()


def register_user(session: Session, *, email: str, password: str) -> User:
    """Create an active global identity with an Argon2id password hash."""
    user = User(
        email=normalize_email(email),
        password_hash=hash_password(password),
        is_active=True,
    )
    session.add(user)
    try:
        session.flush()
        set_identity(session, user.id)
        record_event(
            session,
            action="user.create",
            resource_type="user",
            status="success",
            user_id=user.id,
            resource_id=user.id,
        )
        session.commit()
    except IntegrityError:
        session.rollback()
        record_outcome(
            session,
            action="user.create",
            resource_type="user",
            status="failure",
            metadata={"reason": "email_conflict"},
        )
        raise EmailAlreadyRegistered from None
    session.refresh(user)
    return user


def _token_pair(
    user_id: uuid.UUID,
    refresh_token: str,
    settings: Settings,
    *,
    auth_time: datetime | None = None,
) -> TokenPair:
    access_token, expires_in = create_access_token(
        user_id, settings, auth_time=auth_time
    )
    return TokenPair(access_token, refresh_token, expires_in)


def login(
    session: Session,
    *,
    email: str,
    password: str,
    settings: Settings,
) -> TokenPair:
    """Verify credentials and establish an independent refresh-token family."""
    normalized = normalize_email(email)
    user = session.scalar(
        select(User).where(func.lower(func.trim(User.email)) == normalized)
    )
    password_valid = verify_password(
        password,
        user.password_hash if user else None,
        max_concurrency=settings.max_argon2_concurrency,
    )
    if not password_valid or user is None or not user.is_active:
        session.rollback()
        record_outcome(
            session,
            action="auth.login",
            resource_type="user",
            status="failure",
            metadata={"reason": "invalid_credentials"},
        )
        raise InvalidCredentials

    raw_refresh = generate_refresh_token()
    now = datetime.now(timezone.utc)
    session.add(
        RefreshToken(
            user_id=user.id,
            token_hash=digest_refresh_token(raw_refresh),
            family_id=uuid.uuid4(),
            expires_at=now + timedelta(days=settings.refresh_session_days),
        )
    )
    set_identity(session, user.id)
    record_event(
        session,
        action="auth.login",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
        status="success",
    )
    try:
        session.commit()
    except Exception:
        session.rollback()
        record_outcome(
            session,
            action="auth.login",
            resource_type="user",
            status="failure",
            user_id=user.id,
            resource_id=user.id,
            metadata={"reason": "operation_failed"},
        )
        raise
    return _token_pair(user.id, raw_refresh, settings)


def _revoke_family(session: Session, family_id: uuid.UUID, now: datetime) -> None:
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id)
        .where(RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def rotate_refresh_token(
    session: Session,
    *,
    raw_token: str,
    settings: Settings,
) -> TokenPair:
    """Consume one refresh token and atomically persist its sole successor."""
    digest = digest_refresh_token(raw_token)
    token = session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == digest).with_for_update()
    )
    if token is None:
        session.rollback()
        raise InvalidRefreshToken

    now = datetime.now(timezone.utc)
    if token.consumed_at is not None:
        _revoke_family(session, token.family_id, now)
        session.commit()
        raise InvalidRefreshToken
    if token.revoked_at is not None or token.expires_at <= now:
        session.rollback()
        raise InvalidRefreshToken

    user = session.get(User, token.user_id)
    if user is None or not user.is_active:
        _revoke_family(session, token.family_id, now)
        session.commit()
        raise InvalidRefreshToken

    family_start = family_started_at(session, token)
    if pre_reset_expired(user.password_reset_at, family_start, now):
        _revoke_family(session, token.family_id, now)
        session.commit()
        raise InvalidRefreshToken

    raw_successor = generate_refresh_token()
    token.consumed_at = now
    session.add(
        RefreshToken(
            user_id=token.user_id,
            token_hash=digest_refresh_token(raw_successor),
            family_id=token.family_id,
            expires_at=token.expires_at,
        )
    )
    session.commit()
    return _token_pair(
        token.user_id,
        raw_successor,
        settings,
        auth_time=family_start,
    )


def logout(session: Session, *, raw_token: str) -> None:
    """Revoke a recognized refresh-token family without revealing its existence."""
    token = session.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == digest_refresh_token(raw_token))
        .with_for_update()
    )
    if token is not None:
        _revoke_family(session, token.family_id, datetime.now(timezone.utc))
    session.commit()
