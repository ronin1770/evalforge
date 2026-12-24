"""Password recovery tokens and SMTP delivery."""

import hashlib
import logging
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from urllib.parse import urlencode

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.audit import record_event
from app.auth.reset_cutoff import manual_password_reset
from app.auth.service import normalize_email
from app.core.config import Settings
from app.core.security import hash_password
from app.db.models import PasswordResetToken, RefreshToken, User
from app.db.tenant_context import set_identity

logger = logging.getLogger(__name__)


def delivery_ready(settings: Settings) -> bool:
    if not (
        settings.smtp_host
        and settings.smtp_from_address
        and settings.password_reset_base_url
    ):
        return False
    return not (
        settings.environment in {"staging", "production"}
        and not settings.password_reset_base_url.startswith("https://")
    )


def _digest(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def issue_reset(session: Session, email: str) -> tuple[str, str] | None:
    user = session.scalar(
        select(User).where(
            User.email == normalize_email(email), User.is_active.is_(True)
        )
    )
    if user is None:
        session.rollback()
        return None
    raw = secrets.token_urlsafe(32)
    session.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=_digest(raw),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=60),
        )
    )
    session.commit()
    return user.email, raw


def send_reset(settings: Settings, email: str, raw: str) -> None:
    if not delivery_ready(settings):
        logger.error("Password recovery email configuration is incomplete")
        return
    url = (
        settings.password_reset_base_url.rstrip("/")
        + "/reset-password?"
        + urlencode({"token": raw})
    )
    message = EmailMessage()
    message["Subject"] = "Reset your EvalForge password"
    message["From"] = settings.smtp_from_address
    message["To"] = email
    message.set_content(
        f"Use this link within 60 minutes to reset your password:\n{url}\n"
    )
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            if settings.smtp_use_tls:
                smtp.starttls()
            if settings.smtp_username and settings.smtp_password:
                smtp.login(
                    settings.smtp_username, settings.smtp_password.get_secret_value()
                )
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException):
        logger.error("Password recovery email delivery failed")


def consume_reset(session: Session, raw: str, password: str) -> bool:
    token = session.scalar(
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == _digest(raw))
        .with_for_update()
    )
    now = datetime.now(timezone.utc)
    if token is None or token.consumed_at is not None or token.expires_at <= now:
        session.rollback()
        return False
    user = session.get(User, token.user_id)
    if user is None or not user.is_active:
        session.rollback()
        return False
    set_identity(session, user.id)
    manual_password_reset(session, user, hash_password(password))
    token.consumed_at = now
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    record_event(
        session,
        action="auth.password_reset",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
        status="success",
    )
    session.commit()
    return True
