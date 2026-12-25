"""Tenant dataset management API."""

import asyncio
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.api.v1.authorization import (
    TENANT_ACCESS_RESPONSES,
    BrowserCurrentUser,
    DatabaseSession,
    TenantAuthorization,
    require_browser_permission,
)
from app.db.models import Dataset
from app.tenancy.datasets import (
    create_dataset,
    delete_dataset,
    get_dataset,
    list_datasets,
    set_dataset_status,
    update_dataset,
)
from app.tenancy.permissions import Permission

router = APIRouter(
    prefix="/tenants/{tenant_id}/datasets",
    tags=["datasets"],
    responses=TENANT_ACCESS_RESPONSES,
)
Reader = Annotated[
    TenantAuthorization,
    Depends(require_browser_permission(Permission.READ_EXPERIMENTS)),
]
Editor = Annotated[
    TenantAuthorization,
    Depends(require_browser_permission(Permission.MANAGE_EXPERIMENTS, for_update=True)),
]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]


class CreateDataset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    description: str | None = Field(default=None, max_length=2000)


class UpdateDataset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name | None = None
    description: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_changes(self):
        if not self.model_fields_set or (
            "name" in self.model_fields_set and self.name is None
        ):
            raise ValueError("Provide valid metadata to update")
        return self


class DatasetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    tenant_id: UUID
    name: str
    description: str | None
    status: Literal["active", "archived"]
    created_by: UUID | None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


@router.post("", response_model=DatasetResponse, status_code=status.HTTP_201_CREATED)
async def create(
    payload: CreateDataset,
    user: BrowserCurrentUser,
    access: Editor,
    session: DatabaseSession,
) -> Dataset:
    context = await access()
    return await asyncio.to_thread(
        create_dataset, session, context, user.id, payload.name, payload.description
    )


@router.get("", response_model=list[DatasetResponse])
async def list_all(
    access: Reader,
    session: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    name: str | None = None,
    status_filter: Annotated[
        Literal["active", "archived"] | None, Query(alias="status")
    ] = None,
) -> list[Dataset]:
    context = await access()
    return await asyncio.to_thread(
        list_datasets, session, context, limit, offset, name, status_filter
    )


@router.get("/{dataset_id}", response_model=DatasetResponse)
async def retrieve(
    dataset_id: UUID, access: Reader, session: DatabaseSession
) -> Dataset:
    return await asyncio.to_thread(get_dataset, session, await access(), dataset_id)


@router.patch("/{dataset_id}", response_model=DatasetResponse)
async def update(
    dataset_id: UUID,
    payload: UpdateDataset,
    user: BrowserCurrentUser,
    access: Editor,
    session: DatabaseSession,
) -> Dataset:
    return await asyncio.to_thread(
        update_dataset,
        session,
        await access(),
        user.id,
        dataset_id,
        payload.model_dump(exclude_unset=True),
    )


@router.post("/{dataset_id}/archive", response_model=DatasetResponse)
async def archive(
    dataset_id: UUID, user: BrowserCurrentUser, access: Editor, session: DatabaseSession
) -> Dataset:
    return await asyncio.to_thread(
        set_dataset_status, session, await access(), user.id, dataset_id, "archived"
    )


@router.post("/{dataset_id}/restore", response_model=DatasetResponse)
async def restore(
    dataset_id: UUID, user: BrowserCurrentUser, access: Editor, session: DatabaseSession
) -> Dataset:
    return await asyncio.to_thread(
        set_dataset_status, session, await access(), user.id, dataset_id, "active"
    )


@router.delete("/{dataset_id}", status_code=204)
async def delete(
    dataset_id: UUID, user: BrowserCurrentUser, access: Editor, session: DatabaseSession
) -> Response:
    await asyncio.to_thread(
        delete_dataset, session, await access(), user.id, dataset_id
    )
    return Response(status_code=204)
