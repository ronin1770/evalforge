"""Self-service profiles and tenant-scoped user directories."""

import asyncio
from datetime import datetime, timezone
from functools import partial
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, StringConstraints, field_serializer
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.api.v1.authorization import (
    TENANT_ACCESS_RESPONSES,
    CurrentUser,
    DatabaseSession,
    TenantAuthorization,
    require_permission,
)
from app.audit import audited_write, record_event
from app.core.exceptions import ApplicationError
from app.db.models import Membership, User
from app.tenancy.access import TenantContext, tenant_scoped
from app.tenancy.permissions import Permission

router = APIRouter(tags=["users"])
DirectoryReader = Annotated[
    TenantAuthorization, Depends(require_permission(Permission.READ_DIRECTORY))
]
NO_NUL_PATTERN = r"^[^\x00]*$"


class UpdateProfileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=255, pattern=NO_NUL_PATTERN
        ),
    ]


class DirectoryUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    display_name: str | None
    email: str
    is_active: bool


class UserProfile(DirectoryUser):
    created_at: datetime
    updated_at: datetime

    @field_serializer("created_at", "updated_at")
    def serialize_timestamp(self, value: datetime) -> datetime:
        return value.astimezone(timezone.utc)


class DirectoryPage(BaseModel):
    items: list[DirectoryUser]
    page: int
    page_size: int
    total: int


@router.get("/users/me", response_model=UserProfile)
async def get_profile(user: CurrentUser) -> User:
    """Retrieve the authenticated user's profile."""
    return user


def save_display_name(session: Session, user: User, display_name: str) -> UserProfile:
    user.display_name = display_name
    session.flush()
    record_event(
        session,
        action="user.update",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
        status="success",
    )
    profile = UserProfile.model_validate(user)
    session.commit()
    return profile


@router.patch("/users/me", response_model=UserProfile)
async def update_profile(
    payload: UpdateProfileRequest, user: CurrentUser, session: DatabaseSession
) -> UserProfile:
    """Update the authenticated user's display name."""
    return await asyncio.to_thread(
        audited_write,
        session,
        partial(save_display_name, session, user, payload.display_name),
        action="user.update",
        resource_type="user",
        resource_id=user.id,
        tenant_id=None,
        user_id=user.id,
    )


def directory_users(context: TenantContext) -> Select[tuple[User]]:
    return tenant_scoped(
        select(User)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.status == "active"),
        Membership,
        context,
    )


def read_directory(
    session: Session,
    context: TenantContext,
    search: str | None,
    page: int,
    page_size: int,
) -> DirectoryPage:
    query = directory_users(context)
    if search:
        query = query.where(
            or_(
                User.display_name.icontains(search, autoescape=True),
                User.email.icontains(search, autoescape=True),
            )
        )

    total = session.execute(query.with_only_columns(func.count(User.id))).scalar_one()
    offset = (page - 1) * page_size
    items = []
    if offset < total:
        users = session.scalars(query.order_by(User.id).offset(offset).limit(page_size))
        items = [DirectoryUser.model_validate(user) for user in users]
    return DirectoryPage(items=items, page=page, page_size=page_size, total=total)


@router.get(
    "/tenants/{tenant_id}/users",
    response_model=DirectoryPage,
    responses=TENANT_ACCESS_RESPONSES,
)
async def list_users(
    access: DirectoryReader,
    session: DatabaseSession,
    search: Annotated[str | None, Query(pattern=NO_NUL_PATTERN)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> DirectoryPage:
    """List active members of an active tenant as Owner or Admin."""
    return await asyncio.to_thread(
        read_directory, session, await access(), search, page, page_size
    )


def read_directory_user(
    session: Session, context: TenantContext, user_id: UUID
) -> User:
    query = directory_users(context)
    user = session.scalars(query.where(User.id == user_id)).one_or_none()
    if user is None:
        raise ApplicationError(
            "User not found.", code="user_not_found", status_code=404
        )
    return user


@router.get(
    "/tenants/{tenant_id}/users/{user_id}",
    response_model=DirectoryUser,
    responses=TENANT_ACCESS_RESPONSES,
)
async def get_directory_user(
    user_id: UUID, access: DirectoryReader, session: DatabaseSession
) -> User:
    """Retrieve an active member of an active tenant as Owner or Admin."""
    return await asyncio.to_thread(
        read_directory_user, session, await access(), user_id
    )
