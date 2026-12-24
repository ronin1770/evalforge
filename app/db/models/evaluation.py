"""Tenant-scoped human evaluation persistence."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.mixins import UUIDPrimaryKeyMixin

S = "evalforge"


class Rubric(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "rubrics"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_rubrics_tenant_id"),
        UniqueConstraint("tenant_id", "name", name="uq_rubrics_tenant_name"),
        CheckConstraint("revision > 0", name="revision_positive"),
        Index("ix_rubrics_tenant_updated", "tenant_id", "updated_at", "id"),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{S}.tenants.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    criteria: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{S}.users.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class RubricVersion(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "rubric_versions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "rubric_id"],
            [f"{S}.rubrics.tenant_id", f"{S}.rubrics.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_rubric_versions_tenant_id"),
        UniqueConstraint(
            "tenant_id", "rubric_id", "version", name="uq_rubric_versions_number"
        ),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{S}.tenants.id"), nullable=False
    )
    rubric_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    published_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{S}.users.id"), nullable=False
    )
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class EvaluationAssignment(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "evaluation_assignments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "run_id"],
            [f"{S}.experiment_runs.tenant_id", f"{S}.experiment_runs.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "rubric_version_id"],
            [f"{S}.rubric_versions.tenant_id", f"{S}.rubric_versions.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_evaluation_assignments_tenant_id"),
        Index(
            "uq_evaluation_assignment_idempotency",
            "tenant_id",
            "created_by",
            "idempotency_key_hash",
            unique=True,
            postgresql_where=text("idempotency_key_hash IS NOT NULL"),
        ),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{S}.tenants.id"), nullable=False
    )
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    rubric_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    initial_task_count: Mapped[int | None] = mapped_column(Integer)
    idempotency_key_hash: Mapped[str | None] = mapped_column(String(64))
    idempotency_payload_hash: Mapped[str | None] = mapped_column(String(64))
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{S}.users.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class EvaluationTask(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "evaluation_tasks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "assignment_id"],
            [f"{S}.evaluation_assignments.tenant_id", f"{S}.evaluation_assignments.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "response_id"],
            [f"{S}.model_responses.tenant_id", f"{S}.model_responses.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "rubric_version_id"],
            [f"{S}.rubric_versions.tenant_id", f"{S}.rubric_versions.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_evaluation_tasks_tenant_id"),
        Index(
            "uq_evaluation_tasks_current_response",
            "tenant_id",
            "response_id",
            "rubric_version_id",
            unique=True,
            postgresql_where=text("state IN ('pending','submitted')"),
        ),
        Index(
            "uq_evaluation_tasks_current_position",
            "tenant_id",
            "assignment_id",
            "presentation_ordinal",
            unique=True,
            postgresql_where=text("state IN ('pending','submitted')"),
        ),
        Index(
            "ix_evaluation_tasks_reviewer",
            "tenant_id",
            "reviewer_id",
            "state",
            "created_at",
        ),
        CheckConstraint(
            "state IN ('pending','submitted','cancelled','reassigned')",
            name="valid_state",
        ),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{S}.tenants.id"), nullable=False
    )
    assignment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    response_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    rubric_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{S}.users.id"), nullable=False
    )
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    presentation_ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    neutral_label: Mapped[str] = mapped_column(String(32), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[str | None] = mapped_column(Text)
    response_text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EvaluationDraft(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "evaluation_drafts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "task_id"],
            [f"{S}.evaluation_tasks.tenant_id", f"{S}.evaluation_tasks.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "task_id", name="uq_evaluation_drafts_task"),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{S}.tenants.id"), nullable=False
    )
    task_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{S}.users.id"), nullable=False
    )
    scores: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    feedback: Mapped[str | None] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class EvaluationSubmission(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "evaluation_submissions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "task_id"],
            [f"{S}.evaluation_tasks.tenant_id", f"{S}.evaluation_tasks.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "task_id", name="uq_evaluation_submissions_task"),
        Index(
            "ix_evaluation_submissions_author",
            "tenant_id",
            "author_id",
            "submitted_at",
            "id",
        ),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{S}.tenants.id"), nullable=False
    )
    task_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{S}.users.id"), nullable=False
    )
    scores: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    feedback: Mapped[str | None] = mapped_column(Text)
    idempotency_key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    body_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
