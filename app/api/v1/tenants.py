"""Versioned tenant metadata and lifecycle endpoints."""

import asyncio
from datetime import datetime, timezone
from functools import partial
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_serializer,
)

from app.api.v1.authorization import (
    TENANT_ACCESS_RESPONSES,
    CurrentUser,
    DatabaseSession,
    TenantAuthorization,
    require_permission,
)
from app.audit import audited_write
from app.db.models import Tenant
from app.tenancy.access import visible_tenants
from app.tenancy.permissions import Permission
from app.tenancy.service import create_tenant, set_tenant_active, update_tenant

router = APIRouter(prefix="/tenants", tags=["tenants"])
TenantReader = Annotated[
    TenantAuthorization,
    Depends(require_permission(Permission.READ_TENANT, allow_inactive=True)),
]
TenantEditor = Annotated[
    TenantAuthorization,
    Depends(require_permission(Permission.UPDATE_TENANT, for_update=True)),
]
TenantLifecycleManager = Annotated[
    TenantAuthorization,
    Depends(
        require_permission(
            Permission.MANAGE_TENANT_LIFECYCLE, allow_inactive=True, for_update=True
        )
    ),
]


def reject_nul(value: str) -> str:
    if "\x00" in value:
        raise ValueError("NUL characters are not allowed")
    return value


Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=150),
    AfterValidator(reject_nul),
]
Description = Annotated[str, Field(max_length=2000), AfterValidator(reject_nul)]
Slug = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        max_length=100,
        pattern=r"^[A-Za-z0-9]+(-[A-Za-z0-9]+)*$",
    ),
    AfterValidator(str.lower),
]


class CreateTenantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    slug: Slug
    description: Description | None = None


class UpdateTenantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name = Field(default_factory=str)
    description: Description | None = None


class TenantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    deactivated_at: datetime | None

    @field_serializer("created_at", "updated_at", "deactivated_at")
    def serialize_timestamp(self, value: datetime | None) -> datetime | None:
        return value.astimezone(timezone.utc) if value is not None else None


@router.post("", response_model=TenantResponse, status_code=status.HTTP_201_CREATED)
async def create(
    payload: CreateTenantRequest, user: CurrentUser, session: DatabaseSession
) -> Tenant:
    """Create an active tenant and assign the caller its Owner role."""
    return await asyncio.to_thread(
        create_tenant,
        session,
        user.id,
        name=payload.name,
        slug=payload.slug,
        description=payload.description,
    )


@router.get("", response_model=list[TenantResponse])
async def list_tenants(
    user: CurrentUser,
    session: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
) -> list[Tenant]:
    """List tenant metadata visible to the caller in creation order."""
    query = (
        visible_tenants(user.id)
        .order_by(Tenant.created_at, Tenant.id)
        .limit(limit)
        .offset(offset)
    )
    return await asyncio.to_thread(lambda: list(session.scalars(query)))


@router.get(
    "/{tenant_id}", response_model=TenantResponse, responses=TENANT_ACCESS_RESPONSES
)
async def retrieve(access: TenantReader) -> Tenant:
    """Read tenant metadata. Only owners can read inactive tenant metadata."""
    return (await access()).tenant


@router.patch(
    "/{tenant_id}", response_model=TenantResponse, responses=TENANT_ACCESS_RESPONSES
)
async def update(
    payload: UpdateTenantRequest,
    user: CurrentUser,
    access: TenantEditor,
    session: DatabaseSession,
) -> Tenant:
    """Update an active tenant's metadata as an owner or admin."""
    context = await access()
    return await asyncio.to_thread(
        audited_write,
        session,
        partial(
            update_tenant,
            session,
            context.tenant,
            changes=payload.model_dump(exclude_unset=True),
            user_id=user.id,
        ),
        action="tenant.update",
        resource_type="tenant",
        resource_id=context.tenant_id,
        tenant_id=context.tenant_id,
        user_id=user.id,
    )


@router.post(
    "/{tenant_id}/deactivate",
    response_model=TenantResponse,
    responses=TENANT_ACCESS_RESPONSES,
)
async def deactivate(
    user: CurrentUser, access: TenantLifecycleManager, session: DatabaseSession
) -> Tenant:
    """Deactivate a tenant as an owner."""
    context = await access()
    return await asyncio.to_thread(
        audited_write,
        session,
        partial(
            set_tenant_active, session, context.tenant, active=False, user_id=user.id
        ),
        action="tenant.deactivate",
        resource_type="tenant",
        resource_id=context.tenant_id,
        tenant_id=context.tenant_id,
        user_id=user.id,
    )


@router.post(
    "/{tenant_id}/reactivate",
    response_model=TenantResponse,
    responses=TENANT_ACCESS_RESPONSES,
)
async def reactivate(
    user: CurrentUser, access: TenantLifecycleManager, session: DatabaseSession
) -> Tenant:
    """Reactivate a tenant as an owner."""
    context = await access()
    return await asyncio.to_thread(
        audited_write,
        session,
        partial(
            set_tenant_active, session, context.tenant, active=True, user_id=user.id
        ),
        action="tenant.reactivate",
        resource_type="tenant",
        resource_id=context.tenant_id,
        tenant_id=context.tenant_id,
        user_id=user.id,
    )
