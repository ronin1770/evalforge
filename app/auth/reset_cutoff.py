"""Expiry cap for credentials established before a manual password reset."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import RefreshToken, User

WINDOW = timedelta(minutes=90)


def pre_reset_expired(
    reset_at: datetime | None, issued_at: datetime, now: datetime | None = None
) -> bool:
    if reset_at is None or issued_at > reset_at:
        return False
    return (now or datetime.now(timezone.utc)) >= reset_at + WINDOW


def family_started_at(session: Session, token: RefreshToken) -> datetime:
    return (
        session.scalar(
            select(func.min(RefreshToken.created_at)).where(
                RefreshToken.family_id == token.family_id
            )
        )
        or token.created_at
    )


def manual_password_reset(session: Session, user: User, password_hash: str) -> None:
    """Call inside the same transaction as the password change; use database time."""
    reset_at = session.scalar(select(func.clock_timestamp()))
    user.password_hash = password_hash
    user.password_reset_at = reset_at
    session.flush()
