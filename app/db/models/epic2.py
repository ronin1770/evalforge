"""Dataset, provider, experiment, run, and response persistence."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.core.config import Settings

S = "evalforge"


class TenantOwned:
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{S}.tenants.id", ondelete="CASCADE"),
        nullable=False,
    )


class Dataset(UUIDPrimaryKeyMixin, TimestampMixin, TenantOwned, Base):
    __tablename__ = "datasets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_datasets_tenant_id"),
        UniqueConstraint("tenant_id", "name", name="uq_datasets_tenant_name"),
        CheckConstraint("status IN ('active', 'archived')", name="valid_status"),
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="active"
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey(f"{S}.users.id", ondelete="SET NULL")
    )


class DatasetItem(UUIDPrimaryKeyMixin, TimestampMixin, TenantOwned, Base):
    __tablename__ = "dataset_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "dataset_id"],
            [f"{S}.datasets.tenant_id", f"{S}.datasets.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_dataset_items_tenant_id"),
        UniqueConstraint(
            "tenant_id", "dataset_id", "ordinal", name="uq_dataset_items_ordinal"
        ),
        CheckConstraint("ordinal >= 0", name="nonnegative_ordinal"),
        Index("ix_dataset_items_tenant_dataset", "tenant_id", "dataset_id"),
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[str | None] = mapped_column(Text)
    reference_response: Mapped[str | None] = mapped_column(Text)
    item_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )


class ModelProvider(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "model_providers"
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ProviderConfiguration(UUIDPrimaryKeyMixin, TimestampMixin, TenantOwned, Base):
    __tablename__ = "provider_configurations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["provider_id"], [f"{S}.model_providers.id"], ondelete="RESTRICT"
        ),
        UniqueConstraint(
            "tenant_id", "id", name="uq_provider_configurations_tenant_id"
        ),
        UniqueConstraint(
            "tenant_id", "name", name="uq_provider_configurations_tenant_name"
        ),
        CheckConstraint(
            "(credential_source = 'stored' AND encrypted_credentials IS NOT NULL "
            "AND octet_length(encrypted_credentials) > 0) OR "
            "(credential_source = 'environment' AND encrypted_credentials IS NULL)",
            name="credential_source_valid",
        ),
        CheckConstraint(
            "model IS NULL OR length(btrim(model)) > 0", name="model_nonblank"
        ),
        CheckConstraint(
            "max_output_tokens IS NULL OR max_output_tokens > 0",
            name="max_output_tokens_positive",
        ),
        CheckConstraint(
            "temperature IS NULL OR (temperature >= 0 AND temperature <= 2)",
            name="temperature_valid",
        ),
        CheckConstraint(
            "timeout_seconds IS NULL OR "
            "(timeout_seconds > 0 AND timeout_seconds < 'Infinity'::double precision)",
            name="timeout_seconds_positive",
        ),
    )
    provider_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Nullable only to preserve configurations created before P2-09.
    model: Mapped[str | None] = mapped_column(String(255))
    temperature: Mapped[float | None] = mapped_column(Float)
    max_output_tokens: Mapped[int | None] = mapped_column(Integer)
    timeout_seconds: Mapped[float | None] = mapped_column(Float)
    is_active: Mapped[bool] = mapped_column(nullable=False, server_default=text("true"))
    credential_source: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="stored"
    )
    encrypted_credentials: Mapped[bytes | None] = mapped_column(LargeBinary)
    key_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="1"
    )
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )

    def set_credentials(self, plaintext: str, settings: Settings) -> None:
        """Store only ciphertext; callers must not log the plaintext argument."""
        from app.core.provider_credentials import encrypt_credentials

        self.encrypted_credentials = encrypt_credentials(plaintext, settings)

    def get_credentials(self, settings: Settings) -> str:
        """Decrypt only at the provider call boundary."""
        from app.core.provider_credentials import decrypt_credentials

        return decrypt_credentials(self.encrypted_credentials, settings)


class Experiment(UUIDPrimaryKeyMixin, TimestampMixin, TenantOwned, Base):
    __tablename__ = "experiments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "dataset_id"],
            [f"{S}.datasets.tenant_id", f"{S}.datasets.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_experiments_tenant_id"),
        UniqueConstraint("tenant_id", "name", name="uq_experiments_tenant_name"),
        CheckConstraint(
            "status IN ('draft', 'active', 'archived')", name="valid_status"
        ),
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="draft"
    )


class ExperimentModel(UUIDPrimaryKeyMixin, TimestampMixin, TenantOwned, Base):
    __tablename__ = "experiment_models"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "experiment_id"],
            [f"{S}.experiments.tenant_id", f"{S}.experiments.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "provider_configuration_id"],
            [
                f"{S}.provider_configurations.tenant_id",
                f"{S}.provider_configurations.id",
            ],
            ondelete="RESTRICT",
            name="fk_run_models_tenant_configuration",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_experiment_models_tenant_id"),
        UniqueConstraint(
            "tenant_id",
            "experiment_id",
            "provider_configuration_id",
            "model_name",
            name="uq_experiment_models_selection",
        ),
        Index("ix_experiment_models_tenant_experiment", "tenant_id", "experiment_id"),
    )
    experiment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    provider_configuration_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    parameters: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )


class ExperimentRun(UUIDPrimaryKeyMixin, TimestampMixin, TenantOwned, Base):
    __tablename__ = "experiment_runs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "experiment_id"],
            [f"{S}.experiments.tenant_id", f"{S}.experiments.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_experiment_runs_tenant_id"),
        CheckConstraint(
            "status IN ('pending','running','completed','failed','cancelled')",
            name="valid_status",
        ),
        CheckConstraint("execution_version IN (1,2)", name="execution_version"),
        CheckConstraint(
            "total_combinations >= 0 AND completed_combinations >= 0 AND "
            "successful_combinations >= 0 AND failed_combinations >= 0 AND "
            "completed_combinations = successful_combinations + "
            "failed_combinations AND "
            "completed_combinations <= total_combinations AND claim_count >= 0",
            name="progress",
        ),
        Index("ix_experiment_runs_tenant_status", "tenant_id", "status"),
        Index("ix_experiment_runs_tenant_experiment", "tenant_id", "experiment_id"),
        Index(
            "ix_experiment_runs_claim",
            "execution_version",
            "status",
            "lease_expires_at",
            "created_at",
        ),
    )
    experiment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="pending"
    )
    execution_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="2"
    )
    total_combinations: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    completed_combinations: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    successful_combinations: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    failed_combinations: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    lease_token: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claim_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    failure_summary: Mapped[str | None] = mapped_column(String(255))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExperimentRunItem(UUIDPrimaryKeyMixin, TenantOwned, Base):
    __tablename__ = "experiment_run_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "experiment_run_id"],
            [f"{S}.experiment_runs.tenant_id", f"{S}.experiment_runs.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_experiment_run_items_tenant_id"),
        UniqueConstraint(
            "tenant_id",
            "experiment_run_id",
            "id",
            name="uq_experiment_run_items_run_id",
        ),
        UniqueConstraint(
            "tenant_id",
            "experiment_run_id",
            "dataset_item_id",
            name="uq_experiment_run_items_source",
        ),
        Index("ix_experiment_run_items_tenant_run", "tenant_id", "experiment_run_id"),
    )
    experiment_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    dataset_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[str | None] = mapped_column(Text)
    reference_response: Mapped[str | None] = mapped_column(Text)
    item_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ExperimentRunModel(UUIDPrimaryKeyMixin, TenantOwned, Base):
    __tablename__ = "experiment_run_models"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "provider_configuration_id"],
            [
                f"{S}.provider_configurations.tenant_id",
                f"{S}.provider_configurations.id",
            ],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "experiment_run_id"],
            [f"{S}.experiment_runs.tenant_id", f"{S}.experiment_runs.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_experiment_run_models_tenant_id"),
        UniqueConstraint(
            "tenant_id",
            "experiment_run_id",
            "id",
            name="uq_experiment_run_models_run_id",
        ),
        UniqueConstraint(
            "tenant_id",
            "experiment_run_id",
            "experiment_model_id",
            name="uq_experiment_run_models_source",
        ),
        Index("ix_experiment_run_models_tenant_run", "tenant_id", "experiment_run_id"),
    )
    experiment_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    experiment_model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    provider_configuration_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True)
    )
    provider_name: Mapped[str] = mapped_column(String(100), nullable=False)
    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    parameters: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ModelResponse(UUIDPrimaryKeyMixin, TimestampMixin, TenantOwned, Base):
    __tablename__ = "model_responses"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "experiment_run_id", "experiment_run_item_id"],
            [
                f"{S}.experiment_run_items.tenant_id",
                f"{S}.experiment_run_items.experiment_run_id",
                f"{S}.experiment_run_items.id",
            ],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "experiment_run_id", "experiment_run_model_id"],
            [
                f"{S}.experiment_run_models.tenant_id",
                f"{S}.experiment_run_models.experiment_run_id",
                f"{S}.experiment_run_models.id",
            ],
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "tenant_id",
            "experiment_run_id",
            "experiment_run_item_id",
            "experiment_run_model_id",
            name="uq_model_responses_logical",
        ),
        CheckConstraint(
            "status IN ('pending','running','completed','failed')", name="valid_status"
        ),
        CheckConstraint(
            "input_tokens IS NULL OR input_tokens >= 0", name="input_tokens_nonnegative"
        ),
        CheckConstraint(
            "output_tokens IS NULL OR output_tokens >= 0",
            name="output_tokens_nonnegative",
        ),
        CheckConstraint(
            "total_tokens IS NULL OR total_tokens >= 0", name="total_tokens_nonnegative"
        ),
        CheckConstraint(
            "latency_ms IS NULL OR latency_ms >= 0", name="latency_nonnegative"
        ),
        CheckConstraint("attempt_count >= 0", name="attempts_nonnegative"),
        Index("ix_model_responses_tenant_status", "tenant_id", "status"),
        Index(
            "ix_model_responses_tenant_run_status",
            "tenant_id",
            "experiment_run_id",
            "status",
        ),
    )
    experiment_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    experiment_run_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    experiment_run_model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    response_text: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    finish_reason: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="pending"
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    error_code: Mapped[str | None] = mapped_column(String(100))
    error_message: Mapped[str | None] = mapped_column(Text)
    provider_response_id: Mapped[str | None] = mapped_column(String(255))
