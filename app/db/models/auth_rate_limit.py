"""Shared fixed-window authentication rate-limit counters."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.mixins import UUIDPrimaryKeyMixin


class AuthRateLimit(UUIDPrimaryKeyMixin, Base):
    """A cross-worker authentication attempt counter."""

    __tablename__ = "auth_rate_limits"
    __table_args__ = (
        UniqueConstraint(
            "scope", "key_hash", "window_started_at", name="uq_auth_rate_window"
        ),
        Index("ix_auth_rate_limits_window_started_at", "window_started_at"),
    )

    scope: Mapped[str] = mapped_column(String(32), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    window_started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
