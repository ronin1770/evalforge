"""Tenant overview counts and recent persisted activity."""

import asyncio
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.v1.authorization import (
    TENANT_ACCESS_RESPONSES,
    DatabaseSession,
    TenantAuthorization,
    require_browser_permission,
)
from app.db.models import EvaluationSubmission, Experiment, ExperimentRun
from app.tenancy.permissions import Permission, has_permission

router = APIRouter(
    prefix="/tenants/{tenant_id}/overview",
    tags=["overview"],
    responses=TENANT_ACCESS_RESPONSES,
)
Reader = Annotated[
    TenantAuthorization,
    Depends(require_browser_permission(Permission.READ_IDENTITY_RESULTS)),
]
RUN_STATUSES = ("pending", "running", "completed", "failed", "cancelled")


class ExperimentCounts(BaseModel):
    total: int


class RunCounts(BaseModel):
    total: int
    pending: int
    running: int
    completed: int
    failed: int
    cancelled: int


class OverviewSummary(BaseModel):
    experiments: ExperimentCounts
    runs: RunCounts


class ActivityItem(BaseModel):
    type: Literal["run", "review_submission"]
    resource_id: UUID
    experiment_id: UUID | None = None
    occurred_at: datetime
    status: str | None = None
    href: str | None = None


class ActivityPage(BaseModel):
    items: list[ActivityItem]


@router.get("/summary", response_model=OverviewSummary)
async def summary(
    access: Reader, session: DatabaseSession
) -> OverviewSummary:
    context = await access()

    def read() -> OverviewSummary:
        experiment_total = session.scalar(
            select(func.count()).select_from(Experiment).where(
                Experiment.tenant_id == context.tenant_id
            )
        ) or 0
        rows = session.execute(
            select(ExperimentRun.status, func.count())
            .where(ExperimentRun.tenant_id == context.tenant_id)
            .group_by(ExperimentRun.status)
        ).all()
        counts = {status: 0 for status in RUN_STATUSES}
        for status, count in rows:
            if status not in counts:
                raise ValueError(f"Unsupported persisted run status: {status}")
            counts[status] = count
        return OverviewSummary(
            experiments=ExperimentCounts(total=experiment_total),
            runs=RunCounts(total=sum(counts.values()), **counts),
        )

    return await asyncio.to_thread(read)


@router.get("/activity", response_model=ActivityPage)
async def activity(
    access: Reader,
    session: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> ActivityPage:
    context = await access()

    def read() -> ActivityPage:
        milestone = func.greatest(
            ExperimentRun.created_at,
            func.coalesce(ExperimentRun.started_at, ExperimentRun.created_at),
            func.coalesce(ExperimentRun.completed_at, ExperimentRun.created_at),
        )
        runs = session.execute(
            select(ExperimentRun, milestone.label("occurred_at"))
            .where(ExperimentRun.tenant_id == context.tenant_id)
            .order_by(milestone.desc(), ExperimentRun.id.desc())
            .limit(limit)
        ).all()
        items = [
            ActivityItem(
                type="run",
                resource_id=run.id,
                experiment_id=run.experiment_id,
                occurred_at=occurred_at,
                status=run.status,
                href=f"/t/{context.tenant_id}/experiments/{run.experiment_id}/runs/{run.id}",
            )
            for run, occurred_at in runs
        ]
        if has_permission(context.role, Permission.MANAGE_ASSIGNMENTS):
            submissions = session.scalars(
                select(EvaluationSubmission)
                .where(EvaluationSubmission.tenant_id == context.tenant_id)
                .order_by(
                    EvaluationSubmission.submitted_at.desc(),
                    EvaluationSubmission.id.desc(),
                )
                .limit(limit)
            ).all()
            items.extend(
                ActivityItem(
                    type="review_submission",
                    resource_id=row.id,
                    occurred_at=row.submitted_at,
                )
                for row in submissions
            )
        items.sort(
            key=lambda item: (item.occurred_at, item.type, str(item.resource_id)),
            reverse=True,
        )
        return ActivityPage(items=items[:limit])

    return await asyncio.to_thread(read)
