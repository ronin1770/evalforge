"""Cookie-based browser auth for the same-origin frontend proxy."""

import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.auth import (
    CurrentMembership,
    CurrentMembershipsResponse,
    LoginRequest,
    SignupRequest,
    _consume_or_reject,
)
from app.auth.csrf import csrf_token, valid_csrf
from app.auth.dependencies import get_request_settings
from app.auth.service import EmailAlreadyRegistered, InvalidCredentials, login
from app.auth.signup import signup
from app.auth.web_session import (
    create_web_session,
    current_web_user,
    delete_web_session,
)
from app.core.config import Settings
from app.core.exceptions import APIContractError
from app.core.rate_limit import client_ip
from app.core.security import decode_access_token
from app.db.models import Membership, Role, Tenant
from app.db.session import get_async_db_session

router = APIRouter(prefix="/auth/web", tags=["browser authentication"])
COOKIE = "__Host-evalforge_session"


async def valid_origin(
    request: Request,
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> None:
    if request.headers.get("origin") != settings.frontend_public_origin:
        raise APIContractError("Invalid request origin", status_code=403)


def set_cookie(response: Response, raw: str, settings: Settings) -> None:
    response.set_cookie(
        COOKIE,
        raw,
        secure=True,
        httponly=True,
        samesite="lax",
        path="/",
        max_age=settings.refresh_session_days * 86400,
    )
    response.headers["Cache-Control"] = "no-store"


@router.post("/login", dependencies=[Depends(valid_origin)])
async def web_login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_async_db_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
    previous: Annotated[str | None, Cookie(alias=COOKIE)] = None,
) -> dict[str, bool]:
    ip = client_ip(request, settings)
    await _consume_or_reject(
        session, scope="login_ip", identity=ip, limit=settings.login_rate_limit_per_ip
    )
    await _consume_or_reject(
        session,
        scope="login_email_ip",
        identity=f"{payload.email}\0{ip}",
        limit=settings.login_rate_limit_per_email_ip,
    )
    try:
        pair = await asyncio.to_thread(
            login,
            session,
            email=payload.email,
            password=payload.password,
            settings=settings,
        )
    except InvalidCredentials:
        raise APIContractError("Invalid credentials", status_code=401) from None
    if previous:
        await asyncio.to_thread(delete_web_session, session, previous)
    raw = await asyncio.to_thread(
        create_web_session,
        session,
        UUID(decode_access_token(pair.access_token, settings)),
        pair,
        settings,
    )
    set_cookie(response, raw, settings)
    response.headers["X-CSRF-Token"] = csrf_token(raw, settings)
    return {"authenticated": True}


@router.post("/signup", status_code=201, dependencies=[Depends(valid_origin)])
async def web_signup(
    payload: SignupRequest,
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_async_db_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> dict[str, str | bool]:
    await _consume_or_reject(
        session,
        scope="register_ip",
        identity=client_ip(request, settings),
        limit=settings.registration_rate_limit_per_ip,
    )
    try:
        user, tenant = await asyncio.to_thread(
            signup,
            session,
            name=payload.name.strip(),
            email=payload.email,
            password=payload.password,
            workspace_name=payload.workspace_name.strip(),
        )
    except EmailAlreadyRegistered:
        raise APIContractError("Email already registered", status_code=409) from None
    authenticated = False
    try:
        pair = await asyncio.to_thread(
            login,
            session,
            email=payload.email,
            password=payload.password,
            settings=settings,
        )
        raw = await asyncio.to_thread(
            create_web_session, session, user.id, pair, settings
        )
        set_cookie(response, raw, settings)
        response.headers["X-CSRF-Token"] = csrf_token(raw, settings)
        authenticated = True
    except Exception:
        session.rollback()
    return {"tenant_id": str(tenant.id), "authenticated": authenticated}


@router.get("/me/tenants")
async def web_memberships(
    session: Annotated[Session, Depends(get_async_db_session)],
    raw: Annotated[str | None, Cookie(alias=COOKIE)] = None,
) -> dict:
    user = await asyncio.to_thread(current_web_user, session, raw)
    if user is None:
        raise APIContractError("Not authenticated", status_code=401)
    rows = await asyncio.to_thread(
        lambda: session.execute(
            select(Tenant.id, Tenant.name, Role.name)
            .join(Membership, Membership.tenant_id == Tenant.id)
            .join(Role, Role.id == Membership.role_id)
            .where(
                Membership.user_id == user.id,
                Membership.status == "active",
                Tenant.is_active.is_(True),
            )
            .order_by(Tenant.created_at, Tenant.id)
        ).all()
    )
    memberships = CurrentMembershipsResponse(
        items=[
            CurrentMembership(tenant_id=str(id), tenant_name=name, role=role)
            for id, name, role in rows
        ]
    )
    return {"user_id": str(user.id), "items": memberships.model_dump()["items"]}


@router.get("/csrf")
async def web_csrf(
    session: Annotated[Session, Depends(get_async_db_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
    raw: Annotated[str | None, Cookie(alias=COOKIE)] = None,
) -> dict[str, str]:
    if current_web_user(session, raw) is None or raw is None:
        raise APIContractError("Not authenticated", status_code=401)
    return {"csrf_token": csrf_token(raw, settings)}


@router.post("/logout", status_code=204, dependencies=[Depends(valid_origin)])
async def web_logout(
    response: Response,
    session: Annotated[Session, Depends(get_async_db_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
    request: Request,
    raw: Annotated[str | None, Cookie(alias=COOKIE)] = None,
) -> None:
    if raw and not valid_csrf(raw, request.headers.get("x-csrf-token"), settings):
        raise APIContractError("Invalid CSRF token", status_code=403)
    await asyncio.to_thread(delete_web_session, session, raw)
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    response.headers["Cache-Control"] = "no-store"
