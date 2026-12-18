"""Versioned authentication HTTP endpoints."""

from __future__ import annotations

import asyncio
import re
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user, get_request_settings
from app.auth.recovery import consume_reset, delivery_ready, issue_reset, send_reset
from app.auth.service import (
    EmailAlreadyRegistered,
    InvalidCredentials,
    InvalidRefreshToken,
    TokenPair,
    normalize_email,
    register_user,
    rotate_refresh_token,
)
from app.auth.service import login as authenticate_user
from app.auth.service import logout as revoke_session
from app.auth.signup import signup as provision_signup
from app.core.config import Settings
from app.core.exceptions import APIContractError
from app.core.rate_limit import client_ip, consume_rate_limit
from app.core.security import MAX_TOKEN_CHARACTERS, validate_password_input
from app.db.models import Membership, Role, Tenant
from app.db.models.user import User
from app.db.session import get_async_db_session

router = APIRouter(prefix="/auth", tags=["authentication"])


class LoginRequest(BaseModel):
    """Credentials accepted by the login endpoint."""

    model_config = ConfigDict(extra="forbid")
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        normalized = normalize_email(value)
        if not normalized or len(normalized) > 320:
            raise ValueError("invalid email")
        return normalized

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        validate_password_input(value)
        return value


class RefreshRequest(BaseModel):
    """Opaque refresh credential accepted by refresh and logout."""

    model_config = ConfigDict(extra="forbid")
    refresh_token: str

    @field_validator("refresh_token")
    @classmethod
    def validate_token_field(cls, value: str) -> str:
        if not value or len(value) > MAX_TOKEN_CHARACTERS:
            raise ValueError("invalid token field")
        return value


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int

    @classmethod
    def from_pair(cls, pair: TokenPair) -> TokenResponse:
        return cls(
            access_token=pair.access_token,
            refresh_token=pair.refresh_token,
            expires_in=pair.expires_in,
        )


class UserResponse(BaseModel):
    id: str
    email: str
    is_active: bool
    created_at: datetime


class SignupRequest(LoginRequest):
    name: str = Field(min_length=1, max_length=255)
    workspace_name: str = Field(min_length=1, max_length=255)

    @field_validator("name", "workspace_name")
    @classmethod
    def nonblank_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized or "\x00" in normalized:
            raise ValueError("invalid name")
        return normalized

    @field_validator("email")
    @classmethod
    def signup_email(cls, value: str) -> str:
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("invalid email")
        return value


class SignupResponse(BaseModel):
    user_id: str
    tenant_id: str
    tenant_name: str


class CurrentMembership(BaseModel):
    tenant_id: str
    tenant_name: str
    role: Literal["owner", "admin", "evaluator", "viewer"]
    status: Literal["active"] = "active"


class CurrentMembershipsResponse(BaseModel):
    items: list[CurrentMembership]


class RecoveryRequest(BaseModel):
    email: str


class ResetRequest(BaseModel):
    token: str = Field(min_length=1, max_length=MAX_TOKEN_CHARACTERS)
    password: str

    @field_validator("password")
    @classmethod
    def valid_password(cls, value: str) -> str:
        validate_password_input(value)
        return value


def _rate_limit_error(retry_after: int) -> APIContractError:
    return APIContractError(
        "Too many requests",
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        headers={"Retry-After": str(retry_after)},
    )


async def _consume_or_reject(
    session: Session, *, scope: str, identity: str, limit: int
) -> None:
    allowed, retry_after = await asyncio.to_thread(
        consume_rate_limit,
        session,
        scope=scope,
        identity=identity,
        limit=limit,
    )
    if not allowed:
        raise _rate_limit_error(retry_after)


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(
    payload: LoginRequest,
    request: Request,
    session: Annotated[Session, Depends(get_async_db_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> UserResponse:
    """Create an active user identity through the public registration API."""
    await _consume_or_reject(
        session,
        scope="register_ip",
        identity=client_ip(request, settings),
        limit=settings.registration_rate_limit_per_ip,
    )
    try:
        user = await asyncio.to_thread(
            register_user,
            session,
            email=payload.email,
            password=payload.password,
        )
    except EmailAlreadyRegistered:
        raise APIContractError(
            "Email already registered", status_code=status.HTTP_409_CONFLICT
        ) from None
    return UserResponse(
        id=str(user.id),
        email=user.email,
        is_active=user.is_active,
        created_at=user.created_at,
    )


@router.post("/signup", response_model=SignupResponse, status_code=201)
async def signup(
    payload: SignupRequest,
    request: Request,
    session: Annotated[Session, Depends(get_async_db_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> SignupResponse:
    await _consume_or_reject(
        session,
        scope="register_ip",
        identity=client_ip(request, settings),
        limit=settings.registration_rate_limit_per_ip,
    )
    try:
        user, tenant = await asyncio.to_thread(
            provision_signup,
            session,
            name=payload.name.strip(),
            email=payload.email,
            password=payload.password,
            workspace_name=payload.workspace_name.strip(),
        )
    except EmailAlreadyRegistered:
        raise APIContractError("Email already registered", status_code=409) from None
    return SignupResponse(
        user_id=str(user.id), tenant_id=str(tenant.id), tenant_name=tenant.name
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_async_db_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> TokenResponse:
    ip = client_ip(request, settings)
    await _consume_or_reject(
        session,
        scope="login_ip",
        identity=ip,
        limit=settings.login_rate_limit_per_ip,
    )
    await _consume_or_reject(
        session,
        scope="login_email_ip",
        identity=f"{payload.email}\0{ip}",
        limit=settings.login_rate_limit_per_email_ip,
    )
    try:
        pair = await asyncio.to_thread(
            authenticate_user,
            session,
            email=payload.email,
            password=payload.password,
            settings=settings,
        )
    except InvalidCredentials:
        raise APIContractError(
            "Invalid credentials", status_code=status.HTTP_401_UNAUTHORIZED
        ) from None
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse.from_pair(pair)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    payload: RefreshRequest,
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_async_db_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> TokenResponse:
    await _consume_or_reject(
        session,
        scope="refresh_ip",
        identity=client_ip(request, settings),
        limit=settings.refresh_rate_limit_per_ip,
    )
    try:
        pair = await asyncio.to_thread(
            rotate_refresh_token,
            session,
            raw_token=payload.refresh_token,
            settings=settings,
        )
    except InvalidRefreshToken:
        raise APIContractError(
            "Invalid refresh token", status_code=status.HTTP_401_UNAUTHORIZED
        ) from None
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse.from_pair(pair)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    payload: RefreshRequest,
    request: Request,
    session: Annotated[Session, Depends(get_async_db_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> Response:
    await _consume_or_reject(
        session,
        scope="logout_ip",
        identity=client_ip(request, settings),
        limit=settings.logout_rate_limit_per_ip,
    )
    await asyncio.to_thread(revoke_session, session, raw_token=payload.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserResponse)
async def me(user: Annotated[User, Depends(get_current_user)]) -> UserResponse:
    return UserResponse(
        id=str(user.id),
        email=user.email,
        is_active=user.is_active,
        created_at=user.created_at,
    )


@router.get("/me/tenants", response_model=CurrentMembershipsResponse)
async def current_memberships(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_async_db_session)],
) -> CurrentMembershipsResponse:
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
    return CurrentMembershipsResponse(
        items=[
            CurrentMembership(tenant_id=str(id), tenant_name=name, role=role)
            for id, name, role in rows
        ]
    )


@router.post("/password-recovery", status_code=202)
async def request_recovery(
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


@router.post("/password-reset", status_code=204)
async def reset_password(
    payload: ResetRequest,
    session: Annotated[Session, Depends(get_async_db_session)],
) -> Response:
    if not await asyncio.to_thread(
        consume_reset, session, payload.token, payload.password
    ):
        raise APIContractError("Invalid or expired reset link", status_code=400)
    return Response(status_code=204)
