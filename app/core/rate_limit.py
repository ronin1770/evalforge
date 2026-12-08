"""PostgreSQL-backed authentication rate limiting."""

from __future__ import annotations

import hashlib
import ipaddress
from datetime import datetime, timedelta, timezone

from fastapi import Request
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models.auth_rate_limit import AuthRateLimit


def client_ip(request: Request, settings: Settings) -> str:
    """Resolve a client IP without trusting spoofable forwarding headers."""
    peer = request.client.host if request.client else "unknown"
    if peer not in settings.trusted_proxy_ip_set:
        return peer
    forwarded = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
    try:
        return str(ipaddress.ip_address(forwarded))
    except ValueError:
        return peer


def consume_rate_limit(
    session: Session,
    *,
    scope: str,
    identity: str,
    limit: int,
    now: datetime | None = None,
) -> tuple[bool, int]:
    """Atomically consume one fixed-minute attempt across all workers."""
    current = now or datetime.now(timezone.utc)
    window = current.replace(second=0, microsecond=0)
    key_hash = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    session.execute(
        delete(AuthRateLimit).where(
            AuthRateLimit.window_started_at < window - timedelta(minutes=2)
        )
    )
    statement = insert(AuthRateLimit).values(
        scope=scope,
        key_hash=key_hash,
        window_started_at=window,
        attempts=1,
    )
    statement = statement.on_conflict_do_update(
        constraint="uq_auth_rate_window",
        set_={"attempts": AuthRateLimit.attempts + 1},
    ).returning(AuthRateLimit.attempts)
    attempts = session.execute(statement).scalar_one()
    session.commit()
    retry_after = max(1, 60 - current.second)
    return attempts <= limit, retry_after
