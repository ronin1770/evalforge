"""Cookie-based browser auth for the same-origin frontend proxy."""

import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.auth import (
    CurrentMembership,
    CurrentMembershipsResponse,
    LoginRequest,
    RecoveryRequest,
    ResetRequest,
    SignupRequest,
    _consume_or_reject,
)
from app.auth.dependencies import get_request_settings
from app.auth.recovery import consume_reset, delivery_ready, issue_reset, send_reset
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


@router.post("/logout", status_code=204, dependencies=[Depends(valid_origin)])
async def web_logout(
    response: Response,
    session: Annotated[Session, Depends(get_async_db_session)],
    raw: Annotated[str | None, Cookie(alias=COOKIE)] = None,
) -> None:
    await asyncio.to_thread(delete_web_session, session, raw)
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    response.headers["Cache-Control"] = "no-store"


@router.post(
    "/password-recovery", status_code=202, dependencies=[Depends(valid_origin)]
)
async def web_recovery(
    payload: RecoveryRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    session: Annotated[Session, Depends(get_async_db_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> dict[str, str]:
    if not delivery_ready(settings):
        raise APIContractError("Recovery unavailable", status_code=503)
    await _consume_or_reject(
        session,
        scope="recovery_ip",
        identity=client_ip(request, settings),
        limit=settings.recovery_rate_limit_per_ip,
    )
    delivery = await asyncio.to_thread(issue_reset, session, payload.email)
    if delivery:
        background_tasks.add_task(send_reset, settings, *delivery)
    return {"message": "If the address is registered, a reset link will be sent."}


@router.post("/password-reset", status_code=204, dependencies=[Depends(valid_origin)])
async def web_reset(
    payload: ResetRequest,
    response: Response,
    session: Annotated[Session, Depends(get_async_db_session)],
) -> None:
    if not await asyncio.to_thread(
        consume_reset, session, payload.token, payload.password
    ):
        raise APIContractError("Invalid or expired reset link", status_code=400)
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="lax")
