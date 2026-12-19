"""Human evaluation APIs with separate manager and blind reviewer projections."""

import asyncio
import base64
import hashlib
import json
import secrets
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.authorization import (
    CurrentUser,
    DatabaseSession,
    TenantAuthorization,
    require_permission,
)
from app.audit import record_event
from app.core.exceptions import ApplicationError
from app.db.models import Membership, Role
from app.db.models.epic2 import ExperimentRunItem, ModelResponse
from app.db.models.evaluation import (
    EvaluationAssignment,
    EvaluationDraft,
    EvaluationSubmission,
    EvaluationTask,
    Rubric,
    RubricVersion,
)
from app.tenancy.permissions import Permission, has_permission

router = APIRouter(prefix="/tenants/{tenant_id}", tags=["human-evaluations"])
ManagerRubric = Annotated[
    TenantAuthorization, Depends(require_permission(Permission.MANAGE_RUBRICS))
]
ManagerAssignment = Annotated[
    TenantAuthorization, Depends(require_permission(Permission.MANAGE_ASSIGNMENTS))
]
Reviewer = Annotated[
    TenantAuthorization, Depends(require_permission(Permission.PERFORM_EVALUATIONS))
]


def fail(code: str, message: str, status: int) -> None:
    raise ApplicationError(message, code=code, status_code=status)


def get_row(
    session: Session, model: type, tenant_id: UUID, row_id: UUID, *, lock: bool = False
):
    query = select(model).where(model.tenant_id == tenant_id, model.id == row_id)
    if lock:
        query = query.with_for_update()
    row = session.scalar(query)
    if row is None:
        fail("not_found", "Resource not found.", 404)
    return row


def page(query, session: Session, limit: int, offset: int):
    return list(session.scalars(query.limit(limit).offset(offset)))


def cursor_offset(cursor: str | None, offset: int) -> int:
    if cursor is None:
        return offset
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        if not raw.isdecimal():
            raise ValueError
        return int(raw)
    except (ValueError, UnicodeError, base64.binascii.Error):
        fail("invalid_cursor", "Cursor is invalid.", 422)


def page_with_cursor(query, session: Session, limit: int, offset: int):
    rows = list(session.scalars(query.limit(limit + 1).offset(offset)))
    next_value = (
        base64.urlsafe_b64encode(str(offset + limit).encode()).decode()
        if len(rows) > limit
        else None
    )
    return rows[:limit], next_value


class Criterion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z][a-zA-Z0-9_]*$")
    label: str = Field(min_length=1, max_length=255)
    kind: Literal["numeric", "pass_fail"]
    weight: int = Field(gt=0, le=100)
    required: bool = True
    scale: dict[str, int] | None = None
    allow_na: bool = False
    allow_unable: bool = False
    require_rationale: bool = False
    guidance: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def check_scale(self):
        if self.kind == "numeric":
            if self.scale is None or set(self.scale) != {"min", "max", "step"}:
                raise ValueError("Numeric criterion requires min, max and step")
            lo, hi, step = (self.scale[k] for k in ("min", "max", "step"))
            if lo >= hi or step <= 0 or (hi - lo) % step:
                raise ValueError("Invalid numeric scale")
        elif self.scale is not None:
            raise ValueError("Pass/fail criterion cannot have a scale")
        return self


class RubricCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)


class RubricPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    criteria: list[Criterion] | None = None
    expected_revision: int = Field(ge=1)


class PublishRequest(BaseModel):
    expected_revision: int = Field(ge=1)


class AssignItem(BaseModel):
    response_id: UUID
    reviewer_id: UUID


class AssignmentCreate(BaseModel):
    run_id: UUID
    rubric_version_id: UUID
    items: list[AssignItem] = Field(min_length=1, max_length=100)


class AssignmentChange(BaseModel):
    expected_revision: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=1000)
    reviewer_id: UUID | None = None


class Score(BaseModel):
    model_config = ConfigDict(extra="forbid")
    criterion_key: str
    value: int | float | Literal["pass", "fail", "not_applicable", "unable_to_verify"]
    rationale: str | None = Field(default=None, max_length=4000)


class EvaluationWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    criteria: list[Score]
    feedback: str | None = Field(default=None, max_length=10000)
    expected_revision: int = Field(ge=0)


def rubric_view(row: Rubric) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "description": row.description,
        "criteria": row.criteria,
        "revision": row.revision,
        "status": "draft",
        "updated_at": row.updated_at,
    }


def version_view(row: RubricVersion) -> dict:
    return {
        "id": row.id,
        "rubric_id": row.rubric_id,
        "version": row.version,
        "name": row.name,
        "description": row.description,
        "criteria": row.criteria,
        "published_at": row.published_at,
    }


def check_version(version: RubricVersion, tenant_id: UUID) -> None:
    if version.tenant_id != tenant_id:
        fail("not_found", "Resource not found.", 404)


def validate_criteria(criteria: list[Criterion]) -> None:
    if (
        not criteria
        or len({c.key for c in criteria}) != len(criteria)
        or sum(c.weight for c in criteria) != 100
    ):
        fail(
            "invalid_rubric",
            "Criteria must have unique keys and weights totaling 100.",
            422,
        )


def _create_rubric(
    session: Session, tenant_id: UUID, user_id: UUID, payload: RubricCreate
) -> dict:
    row = Rubric(
        id=uuid4(),
        tenant_id=tenant_id,
        name=payload.name.strip(),
        description=payload.description,
        criteria=[],
        revision=1,
        created_by=user_id,
    )
    session.add(row)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        fail("duplicate_rubric", "A rubric with this name exists.", 409)
    return rubric_view(row)


@router.get("/rubrics")
async def list_rubrics(
    tenant_id: UUID,
    access: ManagerRubric,
    session: DatabaseSession,
    status: Literal["draft", "published"] | None = None,
    search: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
    cursor: str | None = None,
):
    await access()
    offset = cursor_offset(cursor, offset)

    def read():
        query = select(Rubric).where(Rubric.tenant_id == tenant_id)
        if search:
            query = query.where(
                func.lower(Rubric.name).contains(search.strip().lower())
            )
        rows, next_value = page_with_cursor(
            query.order_by(Rubric.updated_at.desc(), Rubric.id), session, limit, offset
        )
        items = []
        for row in rows:
            latest = session.scalar(
                select(func.max(RubricVersion.version)).where(
                    RubricVersion.tenant_id == tenant_id,
                    RubricVersion.rubric_id == row.id,
                )
            )
            item = {
                **rubric_view(row),
                "latest_version": latest,
                "status": "published" if latest else "draft",
            }
            items.append(item)
        return {"items": items, "next_cursor": next_value}

    return await asyncio.to_thread(read)


@router.post("/rubrics", status_code=201)
async def create_rubric(
    tenant_id: UUID,
    payload: RubricCreate,
    user: CurrentUser,
    access: ManagerRubric,
    session: DatabaseSession,
):
    await access()
    return await asyncio.to_thread(_create_rubric, session, tenant_id, user.id, payload)


@router.get("/rubrics/{rubric_id}")
async def read_rubric(
    tenant_id: UUID, rubric_id: UUID, access: ManagerRubric, session: DatabaseSession
):
    await access()
    return await asyncio.to_thread(
        lambda: rubric_view(get_row(session, Rubric, tenant_id, rubric_id))
    )


def _patch_rubric(
    session: Session, tenant_id: UUID, rubric_id: UUID, payload: RubricPatch
) -> dict:
    row = get_row(session, Rubric, tenant_id, rubric_id, lock=True)
    if row.revision != payload.expected_revision:
        fail("stale_revision", "Rubric changed. Reload it.", 412)
    if payload.name is not None:
        row.name = payload.name.strip()
    if "description" in payload.model_fields_set:
        row.description = payload.description
    if payload.criteria is not None:
        row.criteria = [c.model_dump() for c in payload.criteria]
    row.revision += 1
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        fail("duplicate_rubric", "A rubric with this name exists.", 409)
    return rubric_view(row)


@router.patch("/rubrics/{rubric_id}")
async def patch_rubric(
    tenant_id: UUID,
    rubric_id: UUID,
    payload: RubricPatch,
    access: ManagerRubric,
    session: DatabaseSession,
):
    await access()
    return await asyncio.to_thread(
        _patch_rubric, session, tenant_id, rubric_id, payload
    )


def _publish(
    session: Session,
    tenant_id: UUID,
    rubric_id: UUID,
    user_id: UUID,
    payload: PublishRequest,
) -> dict:
    row = get_row(session, Rubric, tenant_id, rubric_id, lock=True)
    if row.revision != payload.expected_revision:
        fail("stale_revision", "Rubric changed. Reload it.", 412)
    criteria = [Criterion.model_validate(c) for c in row.criteria]
    validate_criteria(criteria)
    version_number = (
        session.scalar(
            select(func.coalesce(func.max(RubricVersion.version), 0)).where(
                RubricVersion.tenant_id == tenant_id,
                RubricVersion.rubric_id == rubric_id,
            )
        )
        + 1
    )
    version = RubricVersion(
        id=uuid4(),
        tenant_id=tenant_id,
        rubric_id=rubric_id,
        version=version_number,
        name=row.name,
        description=row.description,
        criteria=[c.model_dump() for c in criteria],
        published_by=user_id,
    )
    session.add(version)
    row.revision += 1
    record_event(
        session,
        action="rubric.publish",
        resource_type="rubric_version",
        resource_id=version.id,
        tenant_id=tenant_id,
        user_id=user_id,
        status="success",
    )
    session.commit()
    return version_view(version)


@router.post("/rubrics/{rubric_id}/publish", status_code=201)
async def publish_rubric(
    tenant_id: UUID,
    rubric_id: UUID,
    payload: PublishRequest,
    user: CurrentUser,
    access: ManagerRubric,
    session: DatabaseSession,
):
    await access()
    return await asyncio.to_thread(
        _publish, session, tenant_id, rubric_id, user.id, payload
    )


@router.get("/rubrics/{rubric_id}/versions/{version}")
async def read_rubric_version(
    tenant_id: UUID,
    rubric_id: UUID,
    version: int,
    user: CurrentUser,
    access: Reviewer,
    session: DatabaseSession,
):
    context = await access()

    def read():
        row = session.scalar(
            select(RubricVersion).where(
                RubricVersion.tenant_id == tenant_id,
                RubricVersion.rubric_id == rubric_id,
                RubricVersion.version == version,
            )
        )
        if row is None:
            fail("not_found", "Resource not found.", 404)
        if not has_permission(context.role, Permission.MANAGE_RUBRICS):
            own = session.scalar(
                select(EvaluationTask.id)
                .join(
                    EvaluationAssignment,
                    EvaluationAssignment.id == EvaluationTask.assignment_id,
                )
                .where(
                    EvaluationTask.tenant_id == tenant_id,
                    EvaluationTask.reviewer_id == user.id,
                    EvaluationAssignment.rubric_version_id == row.id,
                )
                .limit(1)
            )
            if own is None:
                fail("not_found", "Resource not found.", 404)
        return version_view(row)

    return await asyncio.to_thread(read)


def neutral_label(position: int) -> str:
    letters = ""
    while position:
        position, digit = divmod(position - 1, 26)
        letters = chr(65 + digit) + letters
    return f"Response {letters}"


def admin_task(row: EvaluationTask) -> dict:
    return {
        "id": row.id,
        "response_id": row.response_id,
        "reviewer_id": row.reviewer_id,
        "state": row.state,
        "neutral_label": row.neutral_label,
        "presentation_ordinal": row.presentation_ordinal,
        "revision": row.revision,
    }


def _create_assignment(
    session: Session, tenant_id: UUID, user_id: UUID, payload: AssignmentCreate
) -> dict:
    version = get_row(session, RubricVersion, tenant_id, payload.rubric_version_id)
    if len({i.response_id for i in payload.items}) != len(payload.items):
        fail("duplicate_response", "A response appears twice.", 422)
    # Validate run through the tenant-scoped snapshot relation.
    from app.db.models.epic2 import ExperimentRun

    if (
        session.scalar(
            select(ExperimentRun.id).where(
                ExperimentRun.tenant_id == tenant_id, ExperimentRun.id == payload.run_id
            )
        )
        is None
    ):
        fail("not_found", "Run not found.", 404)
    assignment = EvaluationAssignment(
        id=uuid4(),
        tenant_id=tenant_id,
        run_id=payload.run_id,
        rubric_version_id=version.id,
        status="open",
        revision=1,
        created_by=user_id,
    )
    session.add(assignment)
    tasks = []
    ordered_items = list(payload.items)
    secrets.SystemRandom().shuffle(ordered_items)
    for position, item in enumerate(ordered_items, 1):
        member = session.scalar(
            select(Membership)
            .join(Role, Role.id == Membership.role_id)
            .where(
                Membership.tenant_id == tenant_id,
                Membership.user_id == item.reviewer_id,
                Membership.status == "active",
                Role.name.in_(["owner", "admin", "evaluator"]),
            )
        )
        if member is None:
            fail("invalid_reviewer", "Reviewer is not an active evaluator.", 422)
        response = session.scalar(
            select(ModelResponse)
            .where(
                ModelResponse.tenant_id == tenant_id,
                ModelResponse.id == item.response_id,
                ModelResponse.experiment_run_id == payload.run_id,
            )
            .with_for_update()
        )
        if response is None:
            fail("not_found", "Response not found.", 404)
        if (
            response.status != "completed"
            or not response.response_text
            or not response.response_text.strip()
        ):
            fail("ineligible_response", "Response is not eligible for evaluation.", 400)
        snapshot = session.scalar(
            select(ExperimentRunItem).where(
                ExperimentRunItem.tenant_id == tenant_id,
                ExperimentRunItem.id == response.experiment_run_item_id,
            )
        )
        if snapshot is None:
            fail("not_found", "Response snapshot not found.", 404)
        task = EvaluationTask(
            id=uuid4(),
            tenant_id=tenant_id,
            assignment_id=assignment.id,
            response_id=response.id,
            reviewer_id=item.reviewer_id,
            state="pending",
            presentation_ordinal=position,
            neutral_label=neutral_label(position),
            revision=1,
            prompt=snapshot.prompt,
            context=snapshot.context,
            response_text=response.response_text,
        )
        session.add(task)
        tasks.append(task)
    record_event(
        session,
        action="evaluation_assignment.create",
        resource_type="evaluation_assignment",
        resource_id=assignment.id,
        tenant_id=tenant_id,
        user_id=user_id,
        status="success",
    )
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        fail(
            "duplicate_assignment",
            "A response already has an active or submitted review.",
            409,
        )
    return {
        "id": assignment.id,
        "created_at": assignment.created_at,
        "task_count": len(tasks),
    }


@router.post("/evaluation-assignments", status_code=201)
async def create_assignment(
    tenant_id: UUID,
    payload: AssignmentCreate,
    user: CurrentUser,
    access: ManagerAssignment,
    session: DatabaseSession,
):
    await access()
    return await asyncio.to_thread(
        _create_assignment, session, tenant_id, user.id, payload
    )


@router.get("/evaluation-assignments")
async def list_assignments(
    tenant_id: UUID,
    access: ManagerAssignment,
    session: DatabaseSession,
    status: Literal["open", "completed", "cancelled"] | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
    cursor: str | None = None,
):
    await access()
    offset = cursor_offset(cursor, offset)

    def read():
        query = select(EvaluationAssignment).where(
            EvaluationAssignment.tenant_id == tenant_id
        )
        if status:
            query = query.where(EvaluationAssignment.status == status)
        rows, next_value = page_with_cursor(
            query.order_by(
                EvaluationAssignment.created_at.desc(), EvaluationAssignment.id
            ),
            session,
            limit,
            offset,
        )
        return {
            "items": [
                {
                    "id": row.id,
                    "run_id": row.run_id,
                    "rubric_version_id": row.rubric_version_id,
                    "status": row.status,
                    "revision": row.revision,
                    "created_at": row.created_at,
                }
                for row in rows
            ],
            "next_cursor": next_value,
        }

    return await asyncio.to_thread(read)


@router.get("/evaluation-assignments/{assignment_id}")
async def read_assignment(
    tenant_id: UUID,
    assignment_id: UUID,
    access: ManagerAssignment,
    session: DatabaseSession,
):
    await access()

    def read():
        a = get_row(session, EvaluationAssignment, tenant_id, assignment_id)
        tasks = list(
            session.scalars(
                select(EvaluationTask)
                .where(
                    EvaluationTask.tenant_id == tenant_id,
                    EvaluationTask.assignment_id == a.id,
                )
                .order_by(EvaluationTask.presentation_ordinal)
            )
        )
        return {
            "id": a.id,
            "run_id": a.run_id,
            "rubric_version_id": a.rubric_version_id,
            "status": a.status,
            "revision": a.revision,
            "tasks": [admin_task(t) for t in tasks],
        }

    return await asyncio.to_thread(read)


def _change_assignment(
    session: Session,
    tenant_id: UUID,
    assignment_id: UUID,
    payload: AssignmentChange,
    actor_id: UUID,
    task_id: UUID | None = None,
) -> dict:
    a = get_row(session, EvaluationAssignment, tenant_id, assignment_id, lock=True)
    if a.revision != payload.expected_revision:
        fail("stale_revision", "Assignment changed. Reload it.", 412)
    if task_id is None:
        if a.status != "open":
            fail("invalid_state", "Assignment is not open.", 409)
        for task in session.scalars(
            select(EvaluationTask)
            .where(
                EvaluationTask.tenant_id == tenant_id,
                EvaluationTask.assignment_id == a.id,
                EvaluationTask.state == "pending",
            )
            .with_for_update()
        ):
            task.state = "cancelled"
            task.closed_at = datetime.now(timezone.utc)
        a.status = "cancelled"
        a.revision += 1
        record_event(
            session,
            action="evaluation_assignment.cancel",
            resource_type="evaluation_assignment",
            resource_id=a.id,
            tenant_id=tenant_id,
            user_id=actor_id,
            status="success",
        )
        session.commit()
        return {"id": a.id, "status": a.status, "revision": a.revision}
    task = get_row(session, EvaluationTask, tenant_id, task_id, lock=True)
    if task.assignment_id != a.id or task.state != "pending":
        fail("invalid_state", "Task cannot be reassigned.", 409)
    if payload.reviewer_id is None:
        fail("invalid_reviewer", "Reviewer is required.", 422)
    member = session.scalar(
        select(Membership)
        .join(Role, Role.id == Membership.role_id)
        .where(
            Membership.tenant_id == tenant_id,
            Membership.user_id == payload.reviewer_id,
            Membership.status == "active",
            Role.name.in_(["owner", "admin", "evaluator"]),
        )
    )
    if member is None:
        fail("invalid_reviewer", "Reviewer is not an active evaluator.", 422)
    task.state = "reassigned"
    task.closed_at = datetime.now(timezone.utc)
    session.flush()
    replacement = EvaluationTask(
        id=uuid4(),
        tenant_id=tenant_id,
        assignment_id=a.id,
        response_id=task.response_id,
        reviewer_id=payload.reviewer_id,
        state="pending",
        presentation_ordinal=task.presentation_ordinal,
        neutral_label=task.neutral_label,
        revision=1,
        prompt=task.prompt,
        context=task.context,
        response_text=task.response_text,
    )
    session.add(replacement)
    a.revision += 1
    record_event(
        session,
        action="evaluation_assignment.reassign",
        resource_type="evaluation_task",
        resource_id=replacement.id,
        tenant_id=tenant_id,
        user_id=actor_id,
        status="success",
    )
    session.commit()
    return admin_task(replacement)


@router.post("/evaluation-assignments/{assignment_id}/cancel")
async def cancel_assignment(
    tenant_id: UUID,
    assignment_id: UUID,
    payload: AssignmentChange,
    user: CurrentUser,
    access: ManagerAssignment,
    session: DatabaseSession,
):
    await access()
    return await asyncio.to_thread(
        _change_assignment, session, tenant_id, assignment_id, payload, user.id
    )


@router.post("/evaluation-assignments/{assignment_id}/tasks/{task_id}/reassign")
async def reassign_task(
    tenant_id: UUID,
    assignment_id: UUID,
    task_id: UUID,
    payload: AssignmentChange,
    user: CurrentUser,
    access: ManagerAssignment,
    session: DatabaseSession,
):
    await access()
    return await asyncio.to_thread(
        _change_assignment, session, tenant_id, assignment_id, payload, user.id, task_id
    )


def blind_summary(task: EvaluationTask, version: RubricVersion) -> dict:
    return {
        "task_id": task.id,
        "assignment_id": task.assignment_id,
        "neutral_label": task.neutral_label,
        "status": task.state,
        "rubric": {"id": version.id, "name": version.name, "version": version.version},
        "updated_at": task.created_at,
    }


def blind_detail(
    task: EvaluationTask,
    version: RubricVersion,
    draft: EvaluationDraft | None = None,
    total: int = 1,
) -> dict:
    result = {
        **blind_summary(task, version),
        "position": task.presentation_ordinal,
        "total": total,
        "prompt": task.prompt,
        "context": task.context,
        "response_text": task.response_text,
        "criteria": version.criteria,
        "revision": task.revision,
    }
    if draft is not None:
        result["draft"] = {
            "criteria": draft.scores,
            "feedback": draft.feedback,
            "revision": draft.revision,
            "updated_at": draft.updated_at,
        }
    return result


def own_task(
    session: Session,
    tenant_id: UUID,
    task_id: UUID,
    user_id: UUID,
    *,
    lock: bool = False,
) -> EvaluationTask:
    query = select(EvaluationTask).where(
        EvaluationTask.tenant_id == tenant_id,
        EvaluationTask.id == task_id,
        EvaluationTask.reviewer_id == user_id,
    )
    if lock:
        query = query.with_for_update()
    task = session.scalar(query)
    if task is None:
        fail("not_found", "Task not found.", 404)
    return task


def task_version(session: Session, task: EvaluationTask) -> RubricVersion:
    assignment = get_row(
        session, EvaluationAssignment, task.tenant_id, task.assignment_id
    )
    return get_row(session, RubricVersion, task.tenant_id, assignment.rubric_version_id)


@router.get("/evaluation-queue/summary")
async def queue_summary(
    tenant_id: UUID, user: CurrentUser, access: Reviewer, session: DatabaseSession
):
    await access()

    def read():
        rows = session.execute(
            select(EvaluationTask.state, func.count())
            .where(
                EvaluationTask.tenant_id == tenant_id,
                EvaluationTask.reviewer_id == user.id,
            )
            .group_by(EvaluationTask.state)
        ).all()
        counts = dict(rows)
        return {
            "pending": counts.get("pending", 0),
            "submitted": counts.get("submitted", 0),
            "in_progress": session.scalar(
                select(func.count())
                .select_from(EvaluationDraft)
                .join(EvaluationTask, EvaluationTask.id == EvaluationDraft.task_id)
                .where(
                    EvaluationDraft.tenant_id == tenant_id,
                    EvaluationTask.reviewer_id == user.id,
                    EvaluationTask.state == "pending",
                )
            )
            or 0,
        }

    return await asyncio.to_thread(read)


@router.get("/evaluation-queue/tasks")
async def queue_tasks(
    tenant_id: UUID,
    user: CurrentUser,
    access: Reviewer,
    session: DatabaseSession,
    status: Literal["pending", "submitted"] | None = None,
    rubric_id: UUID | None = None,
    search: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
    cursor: str | None = None,
):
    await access()
    offset = cursor_offset(cursor, offset)

    def read():
        query = select(EvaluationTask).where(
            EvaluationTask.tenant_id == tenant_id,
            EvaluationTask.reviewer_id == user.id,
            EvaluationTask.state.in_(["pending", "submitted"]),
        )
        if status:
            query = query.where(EvaluationTask.state == status)
        if rubric_id or search:
            query = query.join(
                EvaluationAssignment,
                EvaluationAssignment.id == EvaluationTask.assignment_id,
            ).join(
                RubricVersion,
                RubricVersion.id == EvaluationAssignment.rubric_version_id,
            )
            if rubric_id:
                query = query.where(RubricVersion.rubric_id == rubric_id)
            if search:
                q = search.strip().lower()
                query = query.where(
                    func.lower(EvaluationTask.neutral_label).contains(q)
                    | func.lower(RubricVersion.name).contains(q)
                )
        tasks, next_value = page_with_cursor(
            query.order_by(
                EvaluationTask.assignment_id, EvaluationTask.presentation_ordinal
            ),
            session,
            limit,
            offset,
        )
        return {
            "items": [blind_summary(t, task_version(session, t)) for t in tasks],
            "next_cursor": next_value,
        }

    return await asyncio.to_thread(read)


@router.get("/evaluation-queue/tasks/{task_id}")
async def read_task(
    tenant_id: UUID,
    task_id: UUID,
    user: CurrentUser,
    access: Reviewer,
    session: DatabaseSession,
):
    await access()

    def read():
        task = own_task(session, tenant_id, task_id, user.id)
        if task.state not in ("pending", "submitted"):
            fail("not_found", "Task not found.", 404)
        draft = session.scalar(
            select(EvaluationDraft).where(
                EvaluationDraft.tenant_id == tenant_id,
                EvaluationDraft.task_id == task_id,
            )
        )
        total = (
            session.scalar(
                select(
                    func.count(func.distinct(EvaluationTask.presentation_ordinal))
                ).where(
                    EvaluationTask.tenant_id == tenant_id,
                    EvaluationTask.assignment_id == task.assignment_id,
                    EvaluationTask.reviewer_id == user.id,
                )
            )
            or 1
        )
        return blind_detail(task, task_version(session, task), draft, total)

    return await asyncio.to_thread(read)


def validate_scores(
    version: RubricVersion, scores: list[Score], *, final: bool
) -> None:
    expected = {c["key"]: c for c in version.criteria}
    given = {s.criterion_key: s for s in scores}
    if len(given) != len(scores) or any(key not in expected for key in given):
        fail("validation_error", "Unknown or duplicate criterion.", 422)
    for key, criterion in expected.items():
        score = given.get(key)
        if score is None:
            if final and criterion["required"]:
                fail("validation_error", "Required score is missing.", 422)
            continue
        value = score.value
        if value == "not_applicable":
            valid = criterion["allow_na"]
        elif value == "unable_to_verify":
            valid = criterion["allow_unable"]
        elif criterion["kind"] == "pass_fail":
            valid = value in ("pass", "fail")
        else:
            scale = criterion["scale"]
            valid = (
                type(value) in (int, float)
                and scale["min"] <= value <= scale["max"]
                and (value - scale["min"]) % scale["step"] == 0
            )
        if not valid or (
            final
            and criterion["require_rationale"]
            and not (score.rationale or "").strip()
        ):
            fail("validation_error", "Score or rationale is invalid.", 422)


def _save_draft(
    session: Session,
    tenant_id: UUID,
    task_id: UUID,
    user_id: UUID,
    payload: EvaluationWrite,
) -> dict:
    task = own_task(session, tenant_id, task_id, user_id, lock=True)
    if task.state != "pending":
        fail("invalid_state", "Task is no longer editable.", 409)
    version = task_version(session, task)
    validate_scores(version, payload.criteria, final=False)
    draft = session.scalar(
        select(EvaluationDraft)
        .where(
            EvaluationDraft.tenant_id == tenant_id, EvaluationDraft.task_id == task_id
        )
        .with_for_update()
    )
    current = draft.revision if draft else 0
    if current != payload.expected_revision:
        fail("stale_revision", "Draft changed. Reload it.", 412)
    if draft is None:
        draft = EvaluationDraft(
            id=uuid4(),
            tenant_id=tenant_id,
            task_id=task_id,
            author_id=user_id,
            scores=[],
            revision=0,
        )
        session.add(draft)
    draft.scores = [s.model_dump() for s in payload.criteria]
    draft.feedback = payload.feedback
    draft.revision += 1
    session.commit()
    return {"revision": draft.revision, "updated_at": draft.updated_at}


@router.put("/evaluation-queue/tasks/{task_id}/draft")
async def save_draft(
    tenant_id: UUID,
    task_id: UUID,
    payload: EvaluationWrite,
    user: CurrentUser,
    access: Reviewer,
    session: DatabaseSession,
):
    await access()
    return await asyncio.to_thread(
        _save_draft, session, tenant_id, task_id, user.id, payload
    )


def _submit(
    session: Session,
    tenant_id: UUID,
    task_id: UUID,
    user_id: UUID,
    payload: EvaluationWrite,
    key: str,
) -> dict:
    task = own_task(session, tenant_id, task_id, user_id, lock=True)
    body = payload.model_dump(mode="json")
    body_hash = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    key_hash = hashlib.sha256(key.encode()).hexdigest()
    previous = session.scalar(
        select(EvaluationSubmission).where(
            EvaluationSubmission.tenant_id == tenant_id,
            EvaluationSubmission.task_id == task_id,
        )
    )
    if previous is not None:
        if previous.idempotency_key_hash == key_hash:
            if previous.body_hash != body_hash:
                fail(
                    "idempotency_conflict",
                    "Key was reused with different content.",
                    409,
                )
            return {
                "submission_id": previous.id,
                "submitted_at": previous.submitted_at,
                "status": "submitted",
            }
        fail("already_submitted", "Task has already been submitted.", 409)
    if task.state != "pending":
        fail("invalid_state", "Task is no longer editable.", 409)
    if task.revision != payload.expected_revision:
        fail("stale_revision", "Task changed. Reload it.", 412)
    version = task_version(session, task)
    validate_scores(version, payload.criteria, final=True)
    submission = EvaluationSubmission(
        id=uuid4(),
        tenant_id=tenant_id,
        task_id=task_id,
        author_id=user_id,
        scores=[s.model_dump() for s in payload.criteria],
        feedback=payload.feedback,
        idempotency_key_hash=key_hash,
        body_hash=body_hash,
    )
    session.add(submission)
    task.state = "submitted"
    task.revision += 1
    task.closed_at = datetime.now(timezone.utc)
    assignment = get_row(
        session, EvaluationAssignment, tenant_id, task.assignment_id, lock=True
    )
    session.flush()
    pending = session.scalar(
        select(EvaluationTask.id)
        .where(
            EvaluationTask.tenant_id == tenant_id,
            EvaluationTask.assignment_id == assignment.id,
            EvaluationTask.state == "pending",
        )
        .limit(1)
    )
    if pending is None:
        assignment.status = "completed"
    record_event(
        session,
        action="evaluation.submit",
        resource_type="evaluation_submission",
        resource_id=submission.id,
        tenant_id=tenant_id,
        user_id=user_id,
        status="success",
    )
    session.commit()
    return {
        "submission_id": submission.id,
        "submitted_at": submission.submitted_at,
        "status": "submitted",
    }


@router.post("/evaluation-queue/tasks/{task_id}/submissions", status_code=201)
async def submit(
    tenant_id: UUID,
    task_id: UUID,
    payload: EvaluationWrite,
    user: CurrentUser,
    access: Reviewer,
    session: DatabaseSession,
    idempotency_key: Annotated[str, Header(min_length=1, max_length=200)],
):
    await access()
    return await asyncio.to_thread(
        _submit, session, tenant_id, task_id, user.id, payload, idempotency_key
    )


@router.get("/evaluation-history")
async def history(
    tenant_id: UUID,
    user: CurrentUser,
    access: Reviewer,
    session: DatabaseSession,
    rubric_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
    cursor: str | None = None,
):
    await access()
    offset = cursor_offset(cursor, offset)

    def read():
        query = select(EvaluationSubmission).where(
            EvaluationSubmission.tenant_id == tenant_id,
            EvaluationSubmission.author_id == user.id,
        )
        if rubric_id:
            query = (
                query.join(
                    EvaluationTask, EvaluationTask.id == EvaluationSubmission.task_id
                )
                .join(
                    EvaluationAssignment,
                    EvaluationAssignment.id == EvaluationTask.assignment_id,
                )
                .join(
                    RubricVersion,
                    RubricVersion.id == EvaluationAssignment.rubric_version_id,
                )
                .where(RubricVersion.rubric_id == rubric_id)
            )
        rows, next_value = page_with_cursor(
            query.order_by(
                EvaluationSubmission.submitted_at.desc(), EvaluationSubmission.id
            ),
            session,
            limit,
            offset,
        )
        items = []
        for row in rows:
            task = own_task(session, tenant_id, row.task_id, user.id)
            items.append(
                {
                    "submission_id": row.id,
                    "submitted_at": row.submitted_at,
                    **blind_summary(task, task_version(session, task)),
                }
            )
        return {"items": items, "next_cursor": next_value}

    return await asyncio.to_thread(read)


@router.get("/evaluation-history/{submission_id}")
async def history_detail(
    tenant_id: UUID,
    submission_id: UUID,
    user: CurrentUser,
    access: Reviewer,
    session: DatabaseSession,
):
    await access()

    def read():
        row = session.scalar(
            select(EvaluationSubmission).where(
                EvaluationSubmission.tenant_id == tenant_id,
                EvaluationSubmission.id == submission_id,
                EvaluationSubmission.author_id == user.id,
            )
        )
        if row is None:
            fail("not_found", "Submission not found.", 404)
        task = own_task(session, tenant_id, row.task_id, user.id)
        return {
            "submission_id": row.id,
            "submitted_at": row.submitted_at,
            "scores": row.scores,
            "feedback": row.feedback,
            **blind_detail(task, task_version(session, task)),
        }

    return await asyncio.to_thread(read)
