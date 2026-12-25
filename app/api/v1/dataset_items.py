"""Dataset item management API."""

import asyncio
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.api.v1.authorization import (
    TENANT_ACCESS_RESPONSES,
    BrowserCurrentUser,
    DatabaseSession,
    TenantAuthorization,
    require_browser_permission,
)
from app.db.models import DatasetItem
from app.tenancy.dataset_items import (
    create_item,
    delete_item,
    get_item,
    list_items,
    update_item,
)
from app.tenancy.permissions import Permission

router = APIRouter(
    prefix="/tenants/{tenant_id}/datasets/{dataset_id}/items",
    tags=["dataset items"],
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


class CreateItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str
    context: str | None = None
    reference_response: str | None = None
    metadata: dict = Field(default_factory=dict)

    @field_validator("prompt")
    @classmethod
    def prompt_required(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Prompt must not be empty")
        return value


class UpdateItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str | None = None
    context: str | None = None
    reference_response: str | None = None
    metadata: dict | None = None

    @model_validator(mode="after")
    def valid_changes(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        if "prompt" in self.model_fields_set and (
            self.prompt is None or not self.prompt.strip()
        ):
            raise ValueError("Prompt must not be empty")
        if "metadata" in self.model_fields_set and self.metadata is None:
            raise ValueError("Metadata must be a JSON object")
        return self


class ItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    tenant_id: UUID
    dataset_id: UUID
    ordinal: int
    prompt: str
    context: str | None
    reference_response: str | None
    metadata: dict = Field(
        validation_alias="item_metadata", serialization_alias="metadata"
    )
    created_at: datetime
    updated_at: datetime


@router.post("", response_model=ItemResponse, status_code=201)
async def create(
    dataset_id: UUID,
    payload: CreateItem,
    user: BrowserCurrentUser,
    access: Editor,
    session: DatabaseSession,
) -> DatasetItem:
    return await asyncio.to_thread(
        create_item, session, await access(), user.id, dataset_id, payload.model_dump()
    )


@router.get("", response_model=list[ItemResponse])
async def list_all(
    dataset_id: UUID,
    access: Reader,
    session: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    prompt: str | None = None,
) -> list[DatasetItem]:
    return await asyncio.to_thread(
        list_items, session, await access(), dataset_id, limit, offset, prompt
    )


@router.get("/{item_id}", response_model=ItemResponse)
async def retrieve(
    dataset_id: UUID, item_id: UUID, access: Reader, session: DatabaseSession
) -> DatasetItem:
    return await asyncio.to_thread(
        get_item, session, await access(), dataset_id, item_id
    )


@router.patch("/{item_id}", response_model=ItemResponse)
async def update(
    dataset_id: UUID,
    item_id: UUID,
    payload: UpdateItem,
    user: BrowserCurrentUser,
    access: Editor,
    session: DatabaseSession,
) -> DatasetItem:
    return await asyncio.to_thread(
        update_item,
        session,
        await access(),
        user.id,
        dataset_id,
        item_id,
        payload.model_dump(exclude_unset=True),
    )


@router.delete("/{item_id}", status_code=204)
async def delete(
    dataset_id: UUID,
    item_id: UUID,
    user: BrowserCurrentUser,
    access: Editor,
    session: DatabaseSession,
) -> Response:
    await asyncio.to_thread(
        delete_item, session, await access(), user.id, dataset_id, item_id
    )
    return Response(status_code=204)
