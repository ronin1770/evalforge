"""Reusable FastAPI authentication dependencies."""

from __future__ import annotations

import asyncio
import uuid
from typing import Annotated

from fastapi import Depends, Header, Request, status
from sqlalchemy.orm import Session

from app.auth.reset_cutoff import pre_reset_expired
from app.core.config import Settings
from app.core.exceptions import APIContractError
from app.core.security import (
    InvalidAccessToken,
    access_token_issued_at,
    decode_access_token,
)
from app.db.models.user import User
from app.db.session import get_async_db_session
from app.db.tenant_context import set_identity


async def get_request_settings(request: Request) -> Settings:
    """Return the immutable settings attached to the application."""
    return request.app.state.settings


def invalid_access_token() -> APIContractError:
    """Build the uniform protected-resource authentication error."""
    return APIContractError(
        "Invalid or missing access token",
        status_code=status.HTTP_401_UNAUTHORIZED,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user(
    session: Annotated[Session, Depends(get_async_db_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
    authorization: Annotated[str | None, Header()] = None,
) -> User:
    """Validate a bearer token and re-check current account status."""
    if not authorization:
        raise invalid_access_token()
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not token:
        raise invalid_access_token()
    try:
        subject = decode_access_token(token, settings)
        user_id = uuid.UUID(subject)
    except (InvalidAccessToken, ValueError):
        raise invalid_access_token() from None
    user = await asyncio.to_thread(session.get, User, user_id)
    if user is None or not user.is_active:
        raise invalid_access_token()
    try:
        if pre_reset_expired(
            user.password_reset_at, access_token_issued_at(token, settings)
        ):
            raise invalid_access_token()
    except (InvalidAccessToken, ValueError, OverflowError):
        raise invalid_access_token() from None
    await asyncio.to_thread(set_identity, session, user_id)
    return user
