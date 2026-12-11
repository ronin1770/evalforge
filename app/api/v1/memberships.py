"""Tenant membership management endpoints."""

import asyncio
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import AliasPath, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.db.models import Membership, User
from app.db.session import get_async_db_session
from app.tenancy.memberships import add_membership, list_memberships, update_membership

router = APIRouter(prefix="/tenants/{tenant_id}/memberships", tags=["memberships"])
CurrentUser = Annotated[User, Depends(get_current_user)]
DatabaseSession = Annotated[Session, Depends(get_async_db_session)]
MembershipRole = Literal["owner", "admin", "evaluator", "viewer"]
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
    tenant_id: UUID,
    user: CurrentUser,
    session: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
) -> list[Membership]:
    return await asyncio.to_thread(
        list_memberships, session, user.id, tenant_id, limit, offset
    )


@router.post("", response_model=MembershipResponse, status_code=201)
async def add_member(
    tenant_id: UUID,
    payload: AddMembershipRequest,
    user: CurrentUser,
    session: DatabaseSession,
) -> Membership:
    return await asyncio.to_thread(
        add_membership, session, user.id, tenant_id, payload.user_id, payload.role
    )


@router.patch("/{membership_id}", response_model=MembershipResponse)
async def update_member(
    tenant_id: UUID,
    membership_id: UUID,
    payload: UpdateMembershipRequest,
    user: CurrentUser,
    session: DatabaseSession,
) -> Membership:
    return await asyncio.to_thread(
        update_membership,
        session,
        user.id,
        tenant_id,
        membership_id,
        role=payload.role,
        status=payload.status,
    )
