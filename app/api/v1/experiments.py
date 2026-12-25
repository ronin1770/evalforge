"""Tenant experiment management API."""

import asyncio
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.api.v1.authorization import (
    TENANT_ACCESS_RESPONSES,
    BrowserCurrentUser,
    CurrentUser,
    DatabaseSession,
    TenantAuthorization,
    require_browser_permission,
    require_permission,
)
from app.tenancy.experiments import (
    create_experiment,
    delete_experiment,
    experiment_detail,
    get_experiment,
    list_experiments,
    update_experiment,
)
from app.tenancy.permissions import Permission

router = APIRouter(
    prefix="/tenants/{tenant_id}/experiments",
    tags=["experiments"],
    responses=TENANT_ACCESS_RESPONSES,
)
Reader = Annotated[
    TenantAuthorization,
    Depends(require_browser_permission(Permission.READ_IDENTITY_RESULTS)),
]
Editor = Annotated[
    TenantAuthorization,
    Depends(require_permission(Permission.MANAGE_EXPERIMENTS, for_update=True)),
]
BrowserEditor = Annotated[
    TenantAuthorization,
    Depends(require_browser_permission(Permission.MANAGE_EXPERIMENTS, for_update=True)),
]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]
Status = Literal["draft", "active", "archived"]


class CreateExperiment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    description: str | None = Field(default=None, max_length=2000)
    dataset_id: UUID
    provider_configuration_ids: list[UUID] = Field(default_factory=list)


class UpdateExperiment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name | None = None
    description: str | None = Field(default=None, max_length=2000)
    dataset_id: UUID | None = None
    provider_configuration_ids: list[UUID] | None = None
    status: Status | None = None

    @model_validator(mode="after")
    def valid_patch(self):
        if not self.model_fields_set or any(
            key in self.model_fields_set and getattr(self, key) is None
            for key in ("name", "dataset_id", "provider_configuration_ids", "status")
        ):
            raise ValueError("Provide valid experiment changes")
        return self


class ModelSummary(BaseModel):
    id: UUID
    provider_configuration_id: UUID
    configuration_name: str
    provider: str
    model_name: str
    parameters: dict


class ExperimentResponse(BaseModel):
    id: UUID
    tenant_id: UUID
    name: str
    description: str | None
    dataset_id: UUID
    dataset_name: str
    status: Status
    created_at: datetime
    updated_at: datetime
    models: list[ModelSummary]


@router.post("", response_model=ExperimentResponse, status_code=201)
async def create(
    payload: CreateExperiment,
    request: Request,
    user: BrowserCurrentUser,
    access: BrowserEditor,
    session: DatabaseSession,
) -> dict:
    context = await access()

    def operation():
        experiment = create_experiment(
            session, context, user.id, payload.model_dump(), request.app.state.settings
        )
        return experiment_detail(session, context, experiment)

    return await asyncio.to_thread(operation)


@router.get("", response_model=list[ExperimentResponse])
async def list_all(
    access: Reader,
    session: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    status_filter: Annotated[Status | None, Query(alias="status")] = None,
) -> list[dict]:
    context = await access()

    def operation():
        return [
            experiment_detail(session, context, item)
            for item in list_experiments(session, context, limit, offset, status_filter)
        ]

    return await asyncio.to_thread(operation)


@router.get("/{experiment_id}", response_model=ExperimentResponse)
async def retrieve(
    experiment_id: UUID, access: Reader, session: DatabaseSession
) -> dict:
    context = await access()
    return await asyncio.to_thread(
        lambda: experiment_detail(
            session, context, get_experiment(session, context, experiment_id)
        )
    )


@router.patch("/{experiment_id}", response_model=ExperimentResponse)
async def update(
    experiment_id: UUID,
    payload: UpdateExperiment,
    request: Request,
    user: BrowserCurrentUser,
    access: BrowserEditor,
    session: DatabaseSession,
) -> dict:
    context = await access()

    def operation():
        experiment = update_experiment(
            session,
            context,
            user.id,
            experiment_id,
            payload.model_dump(exclude_unset=True),
            request.app.state.settings,
        )
        return experiment_detail(session, context, experiment)

    return await asyncio.to_thread(operation)


@router.delete("/{experiment_id}", status_code=204)
async def delete(
    experiment_id: UUID,
    user: CurrentUser,
    access: Editor,
    session: DatabaseSession,
) -> Response:
    await asyncio.to_thread(
        delete_experiment, session, await access(), user.id, experiment_id
    )
    return Response(status_code=204)
