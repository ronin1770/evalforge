"""Experiment run creation, progress, and results."""

import asyncio
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from app.api.v1.authorization import (
    TENANT_ACCESS_RESPONSES,
    CurrentUser,
    DatabaseSession,
    TenantAuthorization,
    require_permission,
)
from app.tenancy.experiment_runs import (
    create_run,
    get_result,
    get_run,
    list_results,
    list_runs,
)
from app.tenancy.permissions import Permission

router = APIRouter(
    prefix="/tenants/{tenant_id}/experiments/{experiment_id}/runs",
    tags=["experiment-runs"],
    responses=TENANT_ACCESS_RESPONSES,
)
Writer = Annotated[
    TenantAuthorization,
    Depends(require_permission(Permission.MANAGE_EXPERIMENTS, for_update=True)),
]
Reader = Annotated[
    TenantAuthorization, Depends(require_permission(Permission.READ_IDENTITY_RESULTS))
]


class RunResponse(BaseModel):
    id: UUID
    tenant_id: UUID
    experiment_id: UUID
    status: str
    execution_version: int
    total_combinations: int
    completed_combinations: int
    successful_combinations: int
    failed_combinations: int
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    failure_summary: str | None


class ResultResponse(BaseModel):
    id: UUID
    dataset_item_id: UUID
    experiment_model_id: UUID
    experiment_run_item_id: UUID
    experiment_run_model_id: UUID
    status: str
    response_text: str | None
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    latency_ms: int | None
    finish_reason: str | None
    provider_response_id: str | None
    attempt_count: int
    error_code: str | None
    error_message: str | None


@router.post("", status_code=202, response_model=RunResponse)
async def create(
    experiment_id: UUID,
    user: CurrentUser,
    access: Writer,
    session: DatabaseSession,
    request: Request,
) -> RunResponse:
    context = await access()
    settings = request.app.state.settings
    run = await asyncio.to_thread(
        create_run,
        session,
        context,
        user.id,
        experiment_id,
        settings.max_experiment_combinations,
        settings.model_adapter_timeout_seconds,
    )
    return RunResponse.model_validate(run, from_attributes=True)


@router.get("", response_model=list[RunResponse])
async def list_all(
    experiment_id: UUID,
    access: Reader,
    session: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[RunResponse]:
    context = await access()
    rows = await asyncio.to_thread(
        list_runs, session, context, experiment_id, limit, offset
    )
    return [RunResponse.model_validate(row, from_attributes=True) for row in rows]


@router.get("/{run_id}", response_model=RunResponse)
async def retrieve(
    experiment_id: UUID, run_id: UUID, access: Reader, session: DatabaseSession
) -> RunResponse:
    context = await access()
    row = await asyncio.to_thread(get_run, session, context, experiment_id, run_id)
    return RunResponse.model_validate(row, from_attributes=True)


@router.get("/{run_id}/results", response_model=list[ResultResponse])
async def results(
    experiment_id: UUID,
    run_id: UUID,
    access: Reader,
    session: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    dataset_item_id: UUID | None = None,
    experiment_model_id: UUID | None = None,
    status: Literal["completed", "failed"] | None = None,
) -> list[ResultResponse]:
    context = await access()
    rows = await asyncio.to_thread(
        list_results,
        session,
        context,
        experiment_id,
        run_id,
        limit,
        offset,
        dataset_item_id,
        experiment_model_id,
        status,
    )
    return [ResultResponse.model_validate(row, from_attributes=True) for row in rows]


@router.get("/{run_id}/results/{result_id}", response_model=ResultResponse)
async def result(
    experiment_id: UUID,
    run_id: UUID,
    result_id: UUID,
    access: Reader,
    session: DatabaseSession,
) -> ResultResponse:
    context = await access()
    row = await asyncio.to_thread(
        get_result, session, context, experiment_id, run_id, result_id
    )
    return ResultResponse.model_validate(row, from_attributes=True)
