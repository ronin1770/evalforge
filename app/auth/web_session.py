"""Server-side browser session records."""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.reset_cutoff import family_started_at, pre_reset_expired
from app.auth.service import TokenPair
from app.core.config import Settings
from app.core.security import digest_refresh_token
from app.db.models import RefreshToken, User, WebSession
from app.db.tenant_context import set_identity


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def create_web_session(
    session: Session, user_id: object, pair: TokenPair, settings: Settings
) -> str:
    raw = secrets.token_urlsafe(32)
    session.add(
        WebSession(
            user_id=user_id,
            session_hash=_hash(raw),
            refresh_hash=digest_refresh_token(pair.refresh_token),
            expires_at=datetime.now(timezone.utc)
            + timedelta(days=settings.refresh_session_days),
        )
    )
    session.commit()
    return raw


def current_web_user(session: Session, raw: str | None) -> User | None:
    if not raw:
        return None
    row = session.execute(
        select(WebSession, RefreshToken, User)
        .join(RefreshToken, RefreshToken.token_hash == WebSession.refresh_hash)
        .join(User, User.id == WebSession.user_id)
        .where(WebSession.session_hash == _hash(raw))
    ).one_or_none()
    if row is None:
        return None
    web, refresh, user = row
    now = datetime.now(timezone.utc)
    if (
        web.expires_at <= now
        or refresh.expires_at <= now
        or refresh.revoked_at is not None
        or not user.is_active
        or pre_reset_expired(
            user.password_reset_at, family_started_at(session, refresh), now
        )
    ):
        return None
    set_identity(session, user.id)
    return user


def delete_web_session(session: Session, raw: str | None) -> None:
    if raw:
        web = session.scalar(
            select(WebSession)
            .where(WebSession.session_hash == _hash(raw))
            .with_for_update()
        )
        if web:
            refresh = session.scalar(
                select(RefreshToken).where(RefreshToken.token_hash == web.refresh_hash)
            )
            if refresh:
                from app.auth.service import _revoke_family

                _revoke_family(session, refresh.family_id, datetime.now(timezone.utc))
            session.delete(web)
    session.commit()
