"""Human evaluation APIs with separate manager and blind reviewer projections."""

import asyncio
import base64
import hashlib
import json
import math
import secrets
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Cookie, Depends, Header, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import exists, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.authorization import (
    DatabaseSession,
    TenantAuthorization,
)
from app.api.v1.web_auth import COOKIE
from app.audit import record_event
from app.auth.csrf import valid_csrf
from app.auth.dependencies import get_current_user, get_request_settings
from app.auth.web_session import current_web_user
from app.core.config import Settings
from app.core.exceptions import ApplicationError
from app.db.models import Membership, Role, User
from app.db.models.epic2 import ExperimentRun, ExperimentRunItem, ModelResponse
from app.db.models.evaluation import (
    EvaluationAssignment,
    EvaluationDraft,
    EvaluationSubmission,
    EvaluationTask,
    Rubric,
    RubricVersion,
)
from app.db.session import get_async_db_session
from app.tenancy.access import require_tenant
from app.tenancy.permissions import Permission

router = APIRouter(prefix="/tenants/{tenant_id}", tags=["human-evaluations"])


async def evaluation_user(
    request: Request,
    session: Annotated[Session, Depends(get_async_db_session)],
    settings: Annotated[Settings, Depends(get_request_settings)],
    raw: Annotated[str | None, Cookie(alias=COOKIE)] = None,
) -> User:
    if request.headers.get("authorization"):
        return await get_current_user(
            session, settings, request.headers["authorization"]
        )
    if not raw:
        fail("unauthorized", "Authentication required.", 401)
    user = current_web_user(session, raw)
    if user is None:
        fail("unauthorized", "Authentication required.", 401)
    if (
        request.method not in ("GET", "HEAD", "OPTIONS")
        and request.headers.get("origin") != settings.frontend_public_origin
    ):
        fail("invalid_origin", "Invalid request origin.", 403)
    if request.method not in ("GET", "HEAD", "OPTIONS") and not valid_csrf(
        raw, request.headers.get("x-csrf-token"), settings
    ):
        fail("invalid_csrf", "Invalid CSRF token.", 403)
    return user


CurrentUser = Annotated[User, Depends(evaluation_user)]


def evaluation_permission(permission: Permission):
    async def authorize(tenant_id: UUID, user: CurrentUser, session: DatabaseSession):
        async def access():
            return await asyncio.to_thread(
                require_tenant, session, user.id, tenant_id, permission=permission
            )

        return access

    return authorize


ManagerRubric = Annotated[
    TenantAuthorization, Depends(evaluation_permission(Permission.MANAGE_RUBRICS))
]
ManagerAssignment = Annotated[
    TenantAuthorization, Depends(evaluation_permission(Permission.MANAGE_ASSIGNMENTS))
]
Reviewer = Annotated[
    TenantAuthorization, Depends(evaluation_permission(Permission.PERFORM_EVALUATIONS))
]
PublishedReader = Annotated[
    TenantAuthorization, Depends(evaluation_permission(Permission.READ_TENANT))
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
    kind: Literal["numeric", "pass_fail", "labeled"]
    weight: int = Field(gt=0, le=100)
    required: bool = True
    scale: dict[str, int] | None = None
    options: list[dict] | None = None
    allow_na: bool = False
    allow_unable: bool = False
    require_rationale: bool = False
    guidance: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def check_scale(self):
        if self.kind == "numeric":
            if (
                self.options is not None
                or self.scale is None
                or set(self.scale) != {"min", "max", "step"}
            ):
                raise ValueError("Numeric criterion requires min, max and step")
            lo, hi, step = (self.scale[k] for k in ("min", "max", "step"))
            if lo >= hi or step <= 0 or (hi - lo) % step:
                raise ValueError("Invalid numeric scale")
        elif self.kind == "labeled":
            if self.scale is not None or not self.options or len(self.options) < 2:
                raise ValueError("Labeled criterion requires at least two options")
            ids = set()
            for option in self.options:
                if (
                    set(option) - {"id", "label", "value", "description"}
                    or not isinstance(option.get("id"), str)
                    or not option["id"].strip()
                    or not isinstance(option.get("label"), str)
                    or not option["label"].strip()
                    or type(option.get("value")) not in (int, float)
                    or not math.isfinite(option["value"])
                ):
                    raise ValueError("Invalid labeled option")
                if option["id"] in ids:
                    raise ValueError("Duplicate labeled option ID")
                ids.add(option["id"])
        elif self.scale is not None or self.options is not None:
            raise ValueError("Pass/fail criterion cannot have a scale or options")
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

    @model_validator(mode="after")
    def single_reviewer(self):
        if len({item.reviewer_id for item in self.items}) != 1:
            raise ValueError("An assignment has exactly one reviewer")
        return self


class AssignmentChange(BaseModel):
    expected_revision: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=1000)
    reviewer_id: UUID | None = None


class Score(BaseModel):
    model_config = ConfigDict(extra="forbid")
    criterion_key: str
    value: (
        int
        | float
        | Literal["pass", "fail", "not_applicable", "unable_to_verify"]
        | None
    ) = None
    rationale: str | None = Field(default=None, max_length=4000)
    selected_option_id: str | None = None
    numeric_value: float | None = None


class EvaluationWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    criteria: list[Score]
    feedback: str | None = Field(default=None, max_length=10000)


class DraftWrite(EvaluationWrite):
    expected_draft_revision: int = Field(ge=0)


class SubmissionWrite(EvaluationWrite):
    expected_draft_revision: int = Field(ge=0)
    expected_task_revision: int = Field(ge=1)


def rubric_view(row: Rubric) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "description": row.description,
        "criteria": row.criteria,
        "revision": row.revision,
        "status": "draft",
        "lifecycle_status": row.status,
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


def canonical_definition(criteria: list[dict]) -> str:
    """Compare ordered scoring definitions without metadata or timestamps."""
    return hashlib.sha256(
        json.dumps(
            criteria, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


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
    record_event(
        session,
        action="rubric.create",
        resource_type="rubric",
        resource_id=row.id,
        tenant_id=tenant_id,
        user_id=user_id,
        status="success",
    )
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
        published_exists = exists(
            select(RubricVersion.id).where(
                RubricVersion.tenant_id == Rubric.tenant_id,
                RubricVersion.rubric_id == Rubric.id,
            )
        )
        if status == "published":
            query = query.where(published_exists)
        elif status == "draft":
            query = query.where(~published_exists)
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
    session: Session,
    tenant_id: UUID,
    rubric_id: UUID,
    payload: RubricPatch,
    user_id: UUID,
) -> dict:
    row = get_row(session, Rubric, tenant_id, rubric_id, lock=True)
    if row.status == "archived":
        fail("rubric_archived", "Archived rubric cannot be edited.", 409)
    if row.revision != payload.expected_revision:
        fail("stale_revision", "Rubric changed. Reload it.", 412)
    if payload.name is not None:
        row.name = payload.name.strip()
    if "description" in payload.model_fields_set:
        row.description = payload.description
    if payload.criteria is not None:
        row.criteria = [c.model_dump() for c in payload.criteria]
    row.revision += 1
    record_event(
        session,
        action="rubric.update",
        resource_type="rubric",
        resource_id=row.id,
        tenant_id=tenant_id,
        user_id=user_id,
        status="success",
    )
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
    user: CurrentUser,
    access: ManagerRubric,
    session: DatabaseSession,
):
    await access()
    return await asyncio.to_thread(
        _patch_rubric, session, tenant_id, rubric_id, payload, user.id
    )


def _publish(
    session: Session,
    tenant_id: UUID,
    rubric_id: UUID,
    user_id: UUID,
    payload: PublishRequest,
    idempotency_key: str | None = None,
) -> dict:
    request_hash = hashlib.sha256(str(payload.expected_revision).encode()).hexdigest()
    key_hash = (
        hashlib.sha256(idempotency_key.encode()).hexdigest()
        if idempotency_key
        else None
    )
    row = get_row(session, Rubric, tenant_id, rubric_id, lock=True)
    if key_hash:
        replay = session.execute(
            text(
                "SELECT request_hash, version_id "
                "FROM evalforge.rubric_publish_idempotency "
                "WHERE tenant_id=:tenant AND rubric_id=:rubric AND key_hash=:key"
            ),
            {"tenant": tenant_id, "rubric": rubric_id, "key": key_hash},
        ).one_or_none()
        if replay:
            if replay.request_hash != request_hash:
                fail(
                    "idempotency_conflict",
                    "Idempotency key was used with another request.",
                    409,
                )
            return version_view(
                get_row(session, RubricVersion, tenant_id, replay.version_id)
            ), False
    if row.status == "archived":
        fail("rubric_archived", "Archived rubric cannot be published.", 409)
    if row.revision != payload.expected_revision:
        fail("stale_revision", "Rubric changed. Reload it.", 412)
    criteria = [Criterion.model_validate(c) for c in row.criteria]
    validate_criteria(criteria)
    latest = session.scalar(
        select(RubricVersion)
        .where(
            RubricVersion.tenant_id == tenant_id, RubricVersion.rubric_id == rubric_id
        )
        .order_by(RubricVersion.version.desc())
        .limit(1)
    )
    if latest is not None and canonical_definition(
        latest.criteria
    ) == canonical_definition(row.criteria):
        if key_hash:
            session.execute(
                text(
                    "INSERT INTO evalforge.rubric_publish_idempotency "
                    "(tenant_id,rubric_id,key_hash,request_hash,version_id) "
                    "VALUES (:tenant,:rubric,:key,:request,:version)"
                ),
                {
                    "tenant": tenant_id,
                    "rubric": rubric_id,
                    "key": key_hash,
                    "request": request_hash,
                    "version": latest.id,
                },
            )
            session.commit()
        return version_view(latest), False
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
    session.flush()
    if key_hash:
        session.execute(
            text(
                "INSERT INTO evalforge.rubric_publish_idempotency "
                "(tenant_id,rubric_id,key_hash,request_hash,version_id) "
                "VALUES (:tenant,:rubric,:key,:request,:version)"
            ),
            {
                "tenant": tenant_id,
                "rubric": rubric_id,
                "key": key_hash,
                "request": request_hash,
                "version": version.id,
            },
        )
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
    return version_view(version), True


@router.post("/rubrics/{rubric_id}/publish", status_code=201)
async def publish_rubric(
    tenant_id: UUID,
    rubric_id: UUID,
    payload: PublishRequest,
    user: CurrentUser,
    access: ManagerRubric,
    session: DatabaseSession,
    response: Response,
    idempotency_key: Annotated[str | None, Header(max_length=255)] = None,
):
    await access()
    result, created = await asyncio.to_thread(
        _publish, session, tenant_id, rubric_id, user.id, payload, idempotency_key
    )
    response.status_code = 201 if created else 200
    return result


@router.get("/rubrics/{rubric_id}/versions/{version}")
async def read_rubric_version(
    tenant_id: UUID,
    rubric_id: UUID,
    version: int,
    user: CurrentUser,
    access: PublishedReader,
    session: DatabaseSession,
):
    await access()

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
        return version_view(row)

    return await asyncio.to_thread(read)


@router.get("/published-rubrics")
async def list_published_rubrics(
    tenant_id: UUID,
    access: PublishedReader,
    session: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
    cursor: str | None = None,
):
    await access()
    offset = cursor_offset(cursor, offset)

    def read():
        latest = (
            select(
                RubricVersion.rubric_id, func.max(RubricVersion.version).label("latest")
            )
            .where(RubricVersion.tenant_id == tenant_id)
            .group_by(RubricVersion.rubric_id)
            .subquery()
        )
        query = (
            select(RubricVersion)
            .join(
                latest,
                (RubricVersion.rubric_id == latest.c.rubric_id)
                & (RubricVersion.version == latest.c.latest),
            )
            .where(RubricVersion.tenant_id == tenant_id)
            .order_by(RubricVersion.name, RubricVersion.rubric_id)
        )
        rows, next_cursor = page_with_cursor(query, session, limit, offset)
        return {
            "items": [version_view(row) for row in rows],
            "next_cursor": next_cursor,
        }

    return await asyncio.to_thread(read)


@router.get("/rubrics/{rubric_id}/versions")
async def list_rubric_versions(
    tenant_id: UUID,
    rubric_id: UUID,
    access: PublishedReader,
    session: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    await access()

    def read():
        query = (
            select(RubricVersion)
            .where(
                RubricVersion.tenant_id == tenant_id,
                RubricVersion.rubric_id == rubric_id,
            )
            .order_by(RubricVersion.version.desc())
        )
        rows, next_cursor = page_with_cursor(query, session, limit, offset)
        return {
            "items": [version_view(row) for row in rows],
            "next_cursor": next_cursor,
        }

    return await asyncio.to_thread(read)


@router.post("/rubrics/{rubric_id}/archive")
async def archive_rubric(
    tenant_id: UUID,
    rubric_id: UUID,
    user: CurrentUser,
    access: ManagerRubric,
    session: DatabaseSession,
):
    await access()

    def archive():
        row = get_row(session, Rubric, tenant_id, rubric_id, lock=True)
        if row.status == "archived":
            return rubric_view(row)
        active = session.scalar(
            select(EvaluationAssignment.id)
            .join(
                RubricVersion,
                EvaluationAssignment.rubric_version_id == RubricVersion.id,
            )
            .where(
                EvaluationAssignment.tenant_id == tenant_id,
                RubricVersion.rubric_id == rubric_id,
                EvaluationAssignment.status == "open",
            )
            .limit(1)
        )
        if active is not None:
            fail(
                "RUBRIC_HAS_ACTIVE_ASSIGNMENTS",
                "Cancel or complete active assignments before archiving.",
                409,
            )
        row.status = "archived"
        row.revision += 1
        record_event(
            session,
            action="rubric.archive",
            resource_type="rubric",
            resource_id=row.id,
            tenant_id=tenant_id,
            user_id=user.id,
            status="success",
        )
        session.commit()
        return rubric_view(row)

    return await asyncio.to_thread(archive)


def neutral_label(position: int) -> str:
    letters = ""
    while position:
        position, digit = divmod(position - 1, 26)
        letters = chr(65 + digit) + letters
    return f"Response {letters}"


def admin_task(row: EvaluationTask) -> dict:
    return {
        "id": row.id,
        "assignment_id": row.assignment_id,
        "response_id": row.response_id,
        "reviewer_id": row.reviewer_id,
        "state": row.state,
        "neutral_label": row.neutral_label,
        "presentation_ordinal": row.presentation_ordinal,
        "revision": row.revision,
    }


def assignment_counts(session: Session, tenant_id: UUID, assignment_id: UUID) -> dict:
    tasks = list(
        session.scalars(
            select(EvaluationTask.id).where(
                EvaluationTask.tenant_id == tenant_id,
                EvaluationTask.assignment_id == assignment_id,
                EvaluationTask.state.in_(["pending", "submitted"]),
            )
        )
    )
    submitted = (
        session.scalar(
            select(func.count())
            .select_from(EvaluationSubmission)
            .where(
                EvaluationSubmission.tenant_id == tenant_id,
                EvaluationSubmission.task_id.in_(tasks),
            )
        )
        if tasks
        else 0
    )
    return {
        "task_count": len(tasks),
        "submitted_count": submitted or 0,
        "completion_percent": round(100 * (submitted or 0) / len(tasks), 1)
        if tasks
        else 0.0,
    }


def derived_assignment_status(row: EvaluationAssignment, counts: dict) -> str:
    if row.status == "cancelled":
        return "cancelled"
    if counts["task_count"] and counts["task_count"] == counts["submitted_count"]:
        return "completed"
    return "open"


def assignment_request_hash(payload: AssignmentCreate) -> str:
    return hashlib.sha256(
        json.dumps(
            {
                "run_id": str(payload.run_id),
                "rubric_version_id": str(payload.rubric_version_id),
                "items": sorted(
                    (str(i.response_id), str(i.reviewer_id)) for i in payload.items
                ),
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def _create_assignment(
    session: Session,
    tenant_id: UUID,
    user_id: UUID,
    payload: AssignmentCreate,
    idempotency_key: str | None = None,
) -> dict:
    key_hash = (
        hashlib.sha256(idempotency_key.encode()).hexdigest()
        if idempotency_key
        else None
    )
    body_hash = assignment_request_hash(payload)
    # Serialize same-tenant creation and replay checks, including concurrent retries.
    from app.db.models import Tenant

    session.scalar(select(Tenant.id).where(Tenant.id == tenant_id).with_for_update())
    if key_hash:
        replay = session.scalar(
            select(EvaluationAssignment).where(
                EvaluationAssignment.tenant_id == tenant_id,
                EvaluationAssignment.created_by == user_id,
                EvaluationAssignment.idempotency_key_hash == key_hash,
            )
        )
        if replay:
            if replay.idempotency_payload_hash != body_hash:
                fail(
                    "idempotency_conflict",
                    "Key was reused with different content.",
                    409,
                )
            return {
                "id": replay.id,
                "created_at": replay.created_at,
                "task_count": replay.initial_task_count,
            }
    version = get_row(session, RubricVersion, tenant_id, payload.rubric_version_id)
    rubric = get_row(session, Rubric, tenant_id, version.rubric_id, lock=True)
    if rubric.status == "archived":
        fail("rubric_archived", "Archived rubric cannot be assigned.", 409)
    if len({i.response_id for i in payload.items}) != len(payload.items):
        fail("duplicate_response", "A response appears twice.", 422)
    # Validate run through the tenant-scoped snapshot relation.
    if (
        session.scalar(
            select(ExperimentRun.id).where(
                ExperimentRun.tenant_id == tenant_id,
                ExperimentRun.id == payload.run_id,
                ExperimentRun.status == "completed",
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
        initial_task_count=len(payload.items),
        revision=1,
        created_by=user_id,
        idempotency_key_hash=key_hash,
        idempotency_payload_hash=body_hash if key_hash else None,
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
            rubric_version_id=version.id,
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
            "assignment_conflict",
            "A response already has an active or submitted review.",
            409,
        )
    return {
        "id": assignment.id,
        "created_at": assignment.created_at,
        "task_count": len(tasks),
    }


@router.get("/evaluation-eligible-responses")
async def eligible_responses(
    tenant_id: UUID,
    access: ManagerAssignment,
    session: DatabaseSession,
    run_id: UUID | None = None,
    rubric_version_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
    cursor: str | None = None,
):
    await access()
    offset = cursor_offset(cursor, offset)

    def read():
        if rubric_version_id:
            get_row(session, RubricVersion, tenant_id, rubric_version_id)
        reserved = exists(
            select(EvaluationTask.id).where(
                EvaluationTask.tenant_id == tenant_id,
                EvaluationTask.response_id == ModelResponse.id,
                EvaluationTask.state.in_(["pending", "submitted"]),
                EvaluationTask.rubric_version_id == rubric_version_id
                if rubric_version_id
                else True,
            )
        )
        query = (
            select(ModelResponse)
            .join(
                ExperimentRun,
                (ExperimentRun.id == ModelResponse.experiment_run_id)
                & (ExperimentRun.tenant_id == ModelResponse.tenant_id),
            )
            .where(
                ModelResponse.tenant_id == tenant_id,
                ModelResponse.status == "completed",
                ModelResponse.response_text.is_not(None),
                func.length(func.trim(ModelResponse.response_text)) > 0,
                ExperimentRun.status == "completed",
                ~reserved,
            )
        )
        if run_id:
            query = query.where(ModelResponse.experiment_run_id == run_id)
        rows, next_cursor = page_with_cursor(
            query.order_by(ModelResponse.created_at, ModelResponse.id),
            session,
            limit,
            offset,
        )
        return {
            "items": [
                {
                    "response_id": row.id,
                    "run_id": row.experiment_run_id,
                    "dataset_item_id": session.scalar(
                        select(ExperimentRunItem.dataset_item_id).where(
                            ExperimentRunItem.tenant_id == tenant_id,
                            ExperimentRunItem.id == row.experiment_run_item_id,
                        )
                    ),
                    "outcome": row.status,
                    "eligible": True,
                    "ineligibility_reason": None,
                }
                for row in rows
            ],
            "next_cursor": next_cursor,
        }

    return await asyncio.to_thread(read)


@router.get("/evaluation-reviewers")
async def evaluation_reviewers(
    tenant_id: UUID,
    access: ManagerAssignment,
    session: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
    cursor: str | None = None,
):
    await access()
    offset = cursor_offset(cursor, offset)

    def read():
        rows = session.execute(
            select(Membership.user_id, Role.name)
            .join(Role, Role.id == Membership.role_id)
            .where(
                Membership.tenant_id == tenant_id,
                Membership.status == "active",
                Role.name.in_(["owner", "admin", "evaluator"]),
            )
            .order_by(Membership.user_id)
            .limit(limit + 1)
            .offset(offset)
        ).all()
        next_cursor = (
            base64.urlsafe_b64encode(str(offset + limit).encode()).decode()
            if len(rows) > limit
            else None
        )
        return {
            "items": [{"user_id": uid, "role": role} for uid, role in rows[:limit]],
            "next_cursor": next_cursor,
        }

    return await asyncio.to_thread(read)


@router.post("/evaluation-assignments", status_code=201)
async def create_assignment(
    tenant_id: UUID,
    payload: AssignmentCreate,
    user: CurrentUser,
    access: ManagerAssignment,
    session: DatabaseSession,
    idempotency_key: Annotated[str | None, Header(max_length=255)] = None,
):
    await access()
    return await asyncio.to_thread(
        _create_assignment, session, tenant_id, user.id, payload, idempotency_key
    )


@router.get("/evaluation-assignments")
async def list_assignments(
    tenant_id: UUID,
    access: ManagerAssignment,
    session: DatabaseSession,
    status: Literal["open", "completed", "cancelled"] | None = None,
    reviewer_id: UUID | None = None,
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
        active_task = exists(
            select(EvaluationTask.id).where(
                EvaluationTask.tenant_id == tenant_id,
                EvaluationTask.assignment_id == EvaluationAssignment.id,
                EvaluationTask.state.in_(["pending", "submitted"]),
            )
        )
        missing_submission = exists(
            select(EvaluationTask.id).where(
                EvaluationTask.tenant_id == tenant_id,
                EvaluationTask.assignment_id == EvaluationAssignment.id,
                EvaluationTask.state.in_(["pending", "submitted"]),
                ~exists(
                    select(EvaluationSubmission.id).where(
                        EvaluationSubmission.tenant_id == tenant_id,
                        EvaluationSubmission.task_id == EvaluationTask.id,
                    )
                ),
            )
        )
        if status == "cancelled":
            query = query.where(EvaluationAssignment.status == "cancelled")
        elif status == "completed":
            query = query.where(
                EvaluationAssignment.status != "cancelled",
                active_task,
                ~missing_submission,
            )
        elif status == "open":
            query = query.where(
                EvaluationAssignment.status != "cancelled",
                ~active_task | missing_submission,
            )
        if reviewer_id:
            query = query.where(
                exists(
                    select(EvaluationTask.id).where(
                        EvaluationTask.tenant_id == tenant_id,
                        EvaluationTask.assignment_id == EvaluationAssignment.id,
                        EvaluationTask.reviewer_id == reviewer_id,
                        EvaluationTask.state.in_(["pending", "submitted"]),
                    )
                )
            )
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
                    "reviewer_id": session.scalar(
                        select(EvaluationTask.reviewer_id)
                        .where(
                            EvaluationTask.tenant_id == tenant_id,
                            EvaluationTask.assignment_id == row.id,
                            EvaluationTask.state.in_(["pending", "submitted"]),
                        )
                        .order_by(EvaluationTask.presentation_ordinal)
                        .limit(1)
                    ),
                    "status": derived_assignment_status(
                        row, assignment_counts(session, tenant_id, row.id)
                    ),
                    "revision": row.revision,
                    "created_at": row.created_at,
                    **assignment_counts(session, tenant_id, row.id),
                }
                for row in rows
            ],
            "next_cursor": next_value,
        }

    return await asyncio.to_thread(read)


@router.get("/evaluation-progress")
async def evaluation_progress(
    tenant_id: UUID,
    access: ManagerAssignment,
    session: DatabaseSession,
    reviewer_id: UUID | None = None,
    rubric_version_id: UUID | None = None,
    run_id: UUID | None = None,
):
    await access()

    def read():
        submitted = exists(
            select(EvaluationSubmission.id).where(
                EvaluationSubmission.tenant_id == tenant_id,
                EvaluationSubmission.task_id == EvaluationTask.id,
            )
        )
        query = (
            select(EvaluationTask.reviewer_id, submitted.label("done"))
            .join(
                EvaluationAssignment,
                (EvaluationAssignment.id == EvaluationTask.assignment_id)
                & (EvaluationAssignment.tenant_id == EvaluationTask.tenant_id),
            )
            .where(
                EvaluationTask.tenant_id == tenant_id,
                EvaluationTask.state.in_(["pending", "submitted"]),
            )
        )
        if reviewer_id:
            query = query.where(EvaluationTask.reviewer_id == reviewer_id)
        if rubric_version_id:
            query = query.where(
                EvaluationAssignment.rubric_version_id == rubric_version_id
            )
        if run_id:
            query = query.where(EvaluationAssignment.run_id == run_id)
        rows = session.execute(query).all()
        by_reviewer: dict[UUID, dict] = {}
        for reviewer, done in rows:
            group = by_reviewer.setdefault(
                reviewer,
                {"reviewer_id": reviewer, "total_tasks": 0, "submitted_tasks": 0},
            )
            group["total_tasks"] += 1
            group["submitted_tasks"] += int(done)
        total = len(rows)
        completed = sum(int(done) for _, done in rows)
        return {
            "total_tasks": total,
            "submitted_tasks": completed,
            "remaining_tasks": total - completed,
            "completion_percent": round(100 * completed / total, 1) if total else 0.0,
            "by_reviewer": sorted(
                by_reviewer.values(), key=lambda group: str(group["reviewer_id"])
            ),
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
            "reviewer_id": next(
                (t.reviewer_id for t in tasks if t.state in ("pending", "submitted")),
                None,
            ),
            "status": derived_assignment_status(
                a, assignment_counts(session, tenant_id, a.id)
            ),
            "revision": a.revision,
            "tasks": [admin_task(t) for t in tasks],
            **assignment_counts(session, tenant_id, a.id),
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
    locked_task = (
        get_row(session, EvaluationTask, tenant_id, task_id, lock=True)
        if task_id is not None
        else None
    )
    if task_id is None:
        pending_tasks = list(
            session.scalars(
                select(EvaluationTask)
                .where(
                    EvaluationTask.tenant_id == tenant_id,
                    EvaluationTask.assignment_id == assignment_id,
                    EvaluationTask.state == "pending",
                )
                .order_by(EvaluationTask.id)
                .with_for_update()
            )
        )
    a = get_row(session, EvaluationAssignment, tenant_id, assignment_id, lock=True)
    if a.revision != payload.expected_revision:
        fail("stale_revision", "Assignment changed. Reload it.", 412)
    if task_id is None:
        if a.status != "open":
            fail("invalid_state", "Assignment is not open.", 409)
        for task in pending_tasks:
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
    task = locked_task
    if (
        session.scalar(
            select(EvaluationSubmission.id).where(
                EvaluationSubmission.tenant_id == tenant_id,
                EvaluationSubmission.task_id == task.id,
            )
        )
        is not None
    ):
        fail("already_submitted", "Task has already been submitted.", 409)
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
    previous_reviewer = task.reviewer_id
    draft = session.scalar(
        select(EvaluationDraft).where(
            EvaluationDraft.tenant_id == tenant_id,
            EvaluationDraft.task_id == task.id,
        )
    )
    if draft is not None:
        session.delete(draft)
    new_assignment = EvaluationAssignment(
        id=uuid4(),
        tenant_id=tenant_id,
        run_id=a.run_id,
        rubric_version_id=a.rubric_version_id,
        status="open",
        initial_task_count=1,
        revision=1,
        created_by=actor_id,
    )
    session.add(new_assignment)
    session.flush()
    task.assignment_id = new_assignment.id
    task.reviewer_id = payload.reviewer_id
    task.revision += 1
    a.revision += 1
    record_event(
        session,
        action="evaluation_assignment.reassign",
        resource_type="evaluation_task",
        resource_id=task.id,
        tenant_id=tenant_id,
        user_id=actor_id,
        status="success",
        metadata={
            "old_reviewer_id": str(previous_reviewer),
            "new_reviewer_id": str(payload.reviewer_id),
            "reassignment_reason": payload.reason,
        },
    )
    session.commit()
    return admin_task(task)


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


def blind_summary(
    task: EvaluationTask, version: RubricVersion, *, status: str | None = None
) -> dict:
    return {
        "task_id": task.id,
        "assignment_id": task.assignment_id,
        "neutral_label": task.neutral_label,
        "status": status or task.state,
        "rubric": {"id": version.id, "name": version.name, "version": version.version},
        "updated_at": task.created_at,
    }


def blind_detail(
    task: EvaluationTask,
    version: RubricVersion,
    draft: EvaluationDraft | None = None,
    total: int = 1,
    submission: EvaluationSubmission | None = None,
) -> dict:
    result = {
        **blind_summary(
            task,
            version,
            status="submitted" if submission else "in_progress" if draft else "pending",
        ),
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
    if submission is not None:
        result["submission"] = {
            "id": submission.id,
            "criteria": submission.scores,
            "feedback": submission.feedback,
            "submitted_at": submission.submitted_at,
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
        base = select(EvaluationTask.id).where(
            EvaluationTask.tenant_id == tenant_id,
            EvaluationTask.reviewer_id == user.id,
            EvaluationTask.state.in_(["pending", "submitted"]),
        )
        submitted = exists(
            select(EvaluationSubmission.id).where(
                EvaluationSubmission.tenant_id == tenant_id,
                EvaluationSubmission.task_id == EvaluationTask.id,
            )
        )
        total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
        completed = (
            session.scalar(
                select(func.count())
                .select_from(EvaluationTask)
                .where(
                    EvaluationTask.tenant_id == tenant_id,
                    EvaluationTask.reviewer_id == user.id,
                    EvaluationTask.state.in_(["pending", "submitted"]),
                    submitted,
                )
            )
            or 0
        )
        in_progress = (
            session.scalar(
                select(func.count())
                .select_from(EvaluationDraft)
                .join(EvaluationTask, EvaluationTask.id == EvaluationDraft.task_id)
                .where(
                    EvaluationDraft.tenant_id == tenant_id,
                    EvaluationTask.reviewer_id == user.id,
                    EvaluationTask.state == "pending",
                    ~submitted,
                )
            )
            or 0
        )
        return {
            "pending": total - completed - in_progress,
            "submitted": completed,
            "in_progress": in_progress,
        }

    return await asyncio.to_thread(read)


@router.get("/evaluation-queue/tasks")
async def queue_tasks(
    tenant_id: UUID,
    user: CurrentUser,
    access: Reviewer,
    session: DatabaseSession,
    status: Literal["pending", "in_progress", "submitted"] | None = None,
    rubric_id: UUID | None = None,
    search: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
    cursor: str | None = None,
):
    await access()
    offset = cursor_offset(cursor, offset)

    def read():
        submitted = exists(
            select(EvaluationSubmission.id).where(
                EvaluationSubmission.tenant_id == tenant_id,
                EvaluationSubmission.task_id == EvaluationTask.id,
            )
        )
        has_draft = exists(
            select(EvaluationDraft.id).where(
                EvaluationDraft.tenant_id == tenant_id,
                EvaluationDraft.task_id == EvaluationTask.id,
            )
        )
        query = select(EvaluationTask).where(
            EvaluationTask.tenant_id == tenant_id,
            EvaluationTask.reviewer_id == user.id,
            EvaluationTask.state.in_(["pending", "submitted"]),
        )
        if status == "submitted":
            query = query.where(submitted)
        elif status == "in_progress":
            query = query.where(~submitted, has_draft)
        elif status == "pending":
            query = query.where(~submitted, ~has_draft)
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
        items = []
        for task in tasks:
            has_submission = (
                session.scalar(
                    select(EvaluationSubmission.id).where(
                        EvaluationSubmission.tenant_id == tenant_id,
                        EvaluationSubmission.task_id == task.id,
                    )
                )
                is not None
            )
            has_draft = (
                session.scalar(
                    select(EvaluationDraft.id).where(
                        EvaluationDraft.tenant_id == tenant_id,
                        EvaluationDraft.task_id == task.id,
                    )
                )
                is not None
            )
            items.append(
                blind_summary(
                    task,
                    task_version(session, task),
                    status="submitted"
                    if has_submission
                    else "in_progress"
                    if has_draft
                    else "pending",
                )
            )
        return {"items": items, "next_cursor": next_value}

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
        submission = session.scalar(
            select(EvaluationSubmission).where(
                EvaluationSubmission.tenant_id == tenant_id,
                EvaluationSubmission.task_id == task_id,
            )
        )
        return blind_detail(task, task_version(session, task), draft, total, submission)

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
        if score.numeric_value is not None:
            fail("validation_error", "Numeric mapping is assigned by the server.", 422)
        if value == "not_applicable":
            valid = criterion["allow_na"] and score.selected_option_id is None
        elif value == "unable_to_verify":
            valid = criterion["allow_unable"] and score.selected_option_id is None
        elif criterion["kind"] == "pass_fail":
            valid = value in ("pass", "fail") and score.selected_option_id is None
        elif criterion["kind"] == "labeled":
            valid = value is None and any(
                o["id"] == score.selected_option_id for o in criterion["options"]
            )
        else:
            scale = criterion["scale"]
            valid = (
                score.selected_option_id is None
                and value is not None
                and type(value) in (int, float)
                and scale["min"] <= value <= scale["max"]
                and (value - scale["min"]) % scale["step"] == 0
            )
        if not valid or (
            final
            and criterion["require_rationale"]
            and not (score.rationale or "").strip()
        ):
            fail("validation_error", "Score or rationale is invalid.", 422)


def stored_scores(version: RubricVersion, scores: list[Score]) -> list[dict]:
    criteria = {c["key"]: c for c in version.criteria}
    result = []
    for score in scores:
        item = score.model_dump(exclude_none=True)
        criterion = criteria[score.criterion_key]
        if criterion["kind"] == "labeled" and score.selected_option_id:
            option = next(
                o for o in criterion["options"] if o["id"] == score.selected_option_id
            )
            item["numeric_value"] = option["value"]
            item["score_type"] = "labeled"
        result.append(item)
    return result


def _save_draft(
    session: Session,
    tenant_id: UUID,
    task_id: UUID,
    user_id: UUID,
    payload: DraftWrite,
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
    if current != payload.expected_draft_revision:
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
    draft.scores = stored_scores(version, payload.criteria)
    draft.feedback = payload.feedback
    draft.revision += 1
    session.commit()
    return {"revision": draft.revision, "updated_at": draft.updated_at}


@router.put("/evaluation-queue/tasks/{task_id}/draft")
async def save_draft(
    tenant_id: UUID,
    task_id: UUID,
    payload: DraftWrite,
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
    payload: SubmissionWrite,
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
    if task.revision != payload.expected_task_revision:
        fail("stale_revision", "Task changed. Reload it.", 412)
    draft = session.scalar(
        select(EvaluationDraft).where(
            EvaluationDraft.tenant_id == tenant_id,
            EvaluationDraft.task_id == task_id,
        )
    )
    if (draft.revision if draft else 0) != payload.expected_draft_revision:
        fail("stale_revision", "Draft changed. Reload it.", 412)
    version = task_version(session, task)
    validate_scores(version, payload.criteria, final=True)
    submission = EvaluationSubmission(
        id=uuid4(),
        tenant_id=tenant_id,
        task_id=task_id,
        author_id=user_id,
        scores=stored_scores(version, payload.criteria),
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
    payload: SubmissionWrite,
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
