"""Existing bearer or HttpOnly browser-session authentication for tenant APIs."""

from typing import Annotated

from fastapi import Cookie, Depends, Request
from sqlalchemy.orm import Session

from app.api.v1.web_auth import COOKIE
from app.auth.csrf import valid_csrf
from app.auth.dependencies import get_current_user, get_request_settings
from app.auth.web_session import current_web_user
from app.core.config import Settings
from app.core.exceptions import ApplicationError
from app.db.models import User
from app.db.session import get_async_db_session


async def browser_api_user(
    request: Request,
    session: Annotated[Session, Depends(get_async_db_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
    raw: Annotated[str | None, Cookie(alias=COOKIE)] = None,
) -> User:
    if request.headers.get("authorization"):
        return await get_current_user(
            session, settings, request.headers["authorization"]
        )
    if not raw:
        raise ApplicationError(
            "Authentication required.", code="unauthorized", status_code=401
        )
    user = current_web_user(session, raw)
    if user is None:
        raise ApplicationError(
            "Authentication required.", code="unauthorized", status_code=401
        )
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get("origin") != settings.frontend_public_origin:
            raise ApplicationError(
                "Invalid request origin.", code="invalid_origin", status_code=403
            )
        if not valid_csrf(raw, request.headers.get("x-csrf-token"), settings):
            raise ApplicationError(
                "Invalid CSRF token.", code="invalid_csrf", status_code=403
            )
    return user
