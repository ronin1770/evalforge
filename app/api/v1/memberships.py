"""Tenant membership management endpoints."""

import asyncio
from datetime import datetime
from functools import partial
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import AliasPath, BaseModel, ConfigDict, Field, model_validator

from app.api.v1.authorization import (
    TENANT_ACCESS_RESPONSES,
    CurrentUser,
    DatabaseSession,
    TenantAuthorization,
    require_permission,
)
from app.audit import audited_write
from app.db.models import Membership
from app.tenancy.memberships import add_membership, list_memberships, update_membership
from app.tenancy.permissions import MembershipRole, Permission

router = APIRouter(
    prefix="/tenants/{tenant_id}/memberships",
    tags=["memberships"],
    responses=TENANT_ACCESS_RESPONSES,
)
MembershipReader = Annotated[
    TenantAuthorization, Depends(require_permission(Permission.MANAGE_MEMBERSHIPS))
]
MembershipEditor = Annotated[
    TenantAuthorization,
    Depends(require_permission(Permission.MANAGE_MEMBERSHIPS, for_update=True)),
]
ManagedStatus = Literal["active", "suspended"]


class AddMembershipRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    role: MembershipRole


class UpdateMembershipRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"minProperties": 1})

    role: MembershipRole | None = None
    status: ManagedStatus | None = None

    @model_validator(mode="after")
    def require_changes(self) -> "UpdateMembershipRequest":
        if self.role is None and self.status is None:
            raise ValueError("Provide a role or status to update")
        return self


class MembershipResponse(BaseModel):
    id: UUID
    tenant_id: UUID
    user_id: UUID
    role: str = Field(validation_alias=AliasPath("role", "name"))
    status: Literal["invited", "active", "suspended"]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


@router.get("", response_model=list[MembershipResponse])
async def list_members(
    access: MembershipReader,
    session: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
) -> list[Membership]:
    """List tenant memberships as an owner or admin."""
    return await asyncio.to_thread(
        list_memberships, session, await access(), limit, offset
    )


@router.post("", response_model=MembershipResponse, status_code=201)
async def add_member(
    payload: AddMembershipRequest,
    user: CurrentUser,
    access: MembershipEditor,
    session: DatabaseSession,
) -> Membership:
    """Add a member as an owner or admin. Only owners can grant ownership."""
    context = await access()
    return await asyncio.to_thread(
        audited_write,
        session,
        partial(
            add_membership, session, context, payload.user_id, payload.role, user.id
        ),
        action="membership.add",
        resource_type="membership",
        tenant_id=context.tenant_id,
        user_id=user.id,
    )


@router.patch("/{membership_id}", response_model=MembershipResponse)
async def update_member(
    membership_id: UUID,
    payload: UpdateMembershipRequest,
    user: CurrentUser,
    access: MembershipEditor,
    session: DatabaseSession,
) -> Membership:
    """Update member roles or status. Only owners can modify owner memberships."""
    context = await access()
    return await asyncio.to_thread(
        audited_write,
        session,
        partial(
            update_membership,
            session,
            context,
            membership_id,
            role=payload.role,
            status=payload.status,
            actor_id=user.id,
        ),
        action="membership.update",
        resource_type="membership",
        resource_id=membership_id,
        tenant_id=context.tenant_id,
        user_id=user.id,
    )
