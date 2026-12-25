"""Tenant-scoped experiment configuration and lifecycle."""

from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import record_event
from app.core.config import Settings, get_settings
from app.core.environment_providers import require_environment
from app.core.exceptions import ApplicationError
from app.db.models import (
    Dataset,
    DatasetItem,
    Experiment,
    ExperimentModel,
    ExperimentRun,
    ModelProvider,
    ProviderConfiguration,
)
from app.model_adapters.registry import normalize_provider, supported_registry
from app.tenancy.access import TenantContext, tenant_scoped
from app.tenancy.provider_configurations import get_configuration


def _error(message: str, code: str, status: int) -> ApplicationError:
    return ApplicationError(message, code=code, status_code=status)


def _commit(session: Session, *, deleting: bool = False) -> None:
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        state = getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)
        if constraint == "uq_experiments_tenant_name":
            raise _error(
                "Experiment name is already in use.", "experiment_name_conflict", 409
            ) from None
        if deleting and state == "23503":
            raise _error(
                "Experiment has dependent runs.", "experiment_in_use", 409
            ) from None
        raise


def _flush(session: Session) -> None:
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint == "uq_experiments_tenant_name":
            raise _error(
                "Experiment name is already in use.", "experiment_name_conflict", 409
            ) from None
        raise


def get_experiment(
    session: Session, context: TenantContext, experiment_id: UUID, *, lock: bool = False
) -> Experiment:
    query = tenant_scoped(
        select(Experiment).where(Experiment.id == experiment_id), Experiment, context
    )
    if lock:
        query = query.with_for_update()
    experiment = session.scalar(query)
    if experiment is None:
        raise _error("Experiment not found.", "experiment_not_found", 404)
    return experiment


def list_experiments(
    session: Session,
    context: TenantContext,
    limit: int,
    offset: int,
    status: str | None,
) -> list[Experiment]:
    query = tenant_scoped(select(Experiment), Experiment, context)
    if status:
        query = query.where(Experiment.status == status)
    return list(
        session.scalars(
            query.order_by(Experiment.created_at, Experiment.id)
            .limit(limit)
            .offset(offset)
        )
    )


def _dataset(
    session: Session, context: TenantContext, dataset_id: UUID, *, lock: bool = False
) -> Dataset:
    query = tenant_scoped(
        select(Dataset).where(Dataset.id == dataset_id), Dataset, context
    )
    if lock:
        query = query.with_for_update()
    dataset = session.scalar(query)
    if dataset is None:
        raise _error("Dataset not found.", "dataset_not_found", 404)
    return dataset


def _associations(
    session: Session, context: TenantContext, experiment_id: UUID
) -> list[ExperimentModel]:
    return list(
        session.scalars(
            tenant_scoped(
                select(ExperimentModel)
                .where(ExperimentModel.experiment_id == experiment_id)
                .order_by(ExperimentModel.id),
                ExperimentModel,
                context,
            )
        )
    )


def _configurations(
    session: Session,
    context: TenantContext,
    ids: list[UUID],
    settings: Settings | None = None,
) -> list[ProviderConfiguration]:
    if len(ids) != len(set(ids)):
        raise _error(
            "Duplicate provider configuration.", "duplicate_provider_configuration", 422
        )
    # Fixed lock order and the tenant write lock serialize against P2-09 updates.
    configurations = [
        get_configuration(session, context, item, lock=True) for item in sorted(ids)
    ]
    for configuration in configurations:
        if (
            not configuration.is_active
            or not configuration.model
            or not configuration.model.strip()
        ):
            raise _error(
                "Provider configuration is ineligible.",
                "provider_configuration_ineligible",
                422,
            )
        if configuration.settings:
            raise _error(
                "Provider configuration has unsupported settings.",
                "provider_configuration_ineligible",
                422,
            )
        provider = session.scalar(
            select(ModelProvider.name).where(
                ModelProvider.id == configuration.provider_id
            )
        )
        if not provider or not supported_registry().is_registered(
            normalize_provider(provider)
        ):
            raise _error(
                "Provider configuration is unsupported.",
                "provider_configuration_ineligible",
                422,
            )
        if getattr(configuration, "credential_source", "stored") == "environment":
            require_environment(
                settings or get_settings(), normalize_provider(provider)
            )
        if normalize_provider(provider) == "anthropic" and (
            configuration.max_output_tokens is None
            or configuration.temperature is not None
        ):
            raise _error(
                "Provider configuration defaults are invalid.",
                "provider_configuration_ineligible",
                422,
            )
    return configurations


def _replace_associations(
    session: Session,
    context: TenantContext,
    experiment: Experiment,
    ids: list[UUID],
    settings: Settings | None = None,
) -> None:
    configurations = _configurations(session, context, ids, settings)
    existing = {
        item.provider_configuration_id: item
        for item in _associations(session, context, experiment.id)
    }
    selected = set(ids)
    for configuration in configurations:
        if configuration.id in existing:
            continue  # An unchanged selection keeps its copied values.
        parameters = {
            key: value
            for key in ("temperature", "max_output_tokens", "timeout_seconds")
            if (value := getattr(configuration, key)) is not None
        }
        session.add(
            ExperimentModel(
                id=uuid4(),
                tenant_id=context.tenant_id,
                experiment_id=experiment.id,
                provider_configuration_id=configuration.id,
                model_name=configuration.model,
                parameters=parameters,
            )
        )
    for configuration_id, association in existing.items():
        if configuration_id not in selected:
            session.delete(association)


def create_experiment(
    session: Session,
    context: TenantContext,
    user_id: UUID,
    values: dict,
    settings: Settings | None = None,
) -> Experiment:
    _dataset(session, context, values["dataset_id"])
    experiment = Experiment(
        id=uuid4(),
        tenant_id=context.tenant_id,
        dataset_id=values["dataset_id"],
        name=values["name"],
        description=values.get("description"),
        status="draft",
    )
    session.add(experiment)
    with session.no_autoflush:
        _replace_associations(
            session,
            context,
            experiment,
            values.get("provider_configuration_ids", []),
            settings,
        )
    record_event(
        session,
        action="experiment.create",
        resource_type="experiment",
        resource_id=experiment.id,
        tenant_id=context.tenant_id,
        user_id=user_id,
        status="success",
    )
    _commit(session)
    return experiment


def update_experiment(
    session: Session,
    context: TenantContext,
    user_id: UUID,
    experiment_id: UUID,
    changes: dict,
    settings: Settings | None = None,
) -> Experiment:
    experiment = get_experiment(session, context, experiment_id, lock=True)
    if experiment.status == "archived":
        raise _error(
            "Archived experiments cannot be edited.", "experiment_archived", 409
        )
    status = changes.get("status")
    if status is not None:
        if status == experiment.status or status not in (
            {"active", "archived"} if experiment.status == "draft" else {"archived"}
        ):
            raise _error(
                "Invalid experiment status transition.",
                "experiment_status_conflict",
                409,
            )
    if experiment.status == "active" and (
        {"dataset_id", "provider_configuration_ids"} & changes.keys()
    ):
        raise _error(
            "Active experiment associations are fixed.", "experiment_active", 409
        )
    if "dataset_id" in changes:
        _dataset(session, context, changes["dataset_id"])
        experiment.dataset_id = changes["dataset_id"]
    if "provider_configuration_ids" in changes:
        _replace_associations(
            session,
            context,
            experiment,
            changes["provider_configuration_ids"],
            settings,
        )
    for key in ("name", "description"):
        if key in changes:
            setattr(experiment, key, changes[key])
    if status == "active":
        dataset = _dataset(session, context, experiment.dataset_id, lock=True)
        if dataset.status != "active":
            raise _error(
                "Dataset is unavailable.", "experiment_dataset_unavailable", 422
            )
        count = session.scalar(
            tenant_scoped(
                select(func.count())
                .select_from(DatasetItem)
                .where(DatasetItem.dataset_id == dataset.id),
                DatasetItem,
                context,
            )
        )
        if not count:
            raise _error("Dataset has no items.", "experiment_dataset_empty", 422)
        _flush(session)
        associations = _associations(session, context, experiment.id)
        if not associations:
            raise _error("Experiment requires a model.", "experiment_models_empty", 422)
        _configurations(
            session,
            context,
            [item.provider_configuration_id for item in associations],
            settings,
        )
    if status is not None:
        experiment.status = status
    action = (
        "experiment.activate"
        if status == "active"
        else "experiment.archive"
        if status == "archived"
        else "experiment.update"
    )
    record_event(
        session,
        action=action,
        resource_type="experiment",
        resource_id=experiment.id,
        tenant_id=context.tenant_id,
        user_id=user_id,
        status="success",
    )
    _commit(session)
    return experiment


def delete_experiment(
    session: Session, context: TenantContext, user_id: UUID, experiment_id: UUID
) -> None:
    experiment = get_experiment(session, context, experiment_id, lock=True)
    if experiment.status != "draft":
        raise _error(
            "Only draft experiments can be deleted.", "experiment_delete_conflict", 409
        )
    has_run = session.scalar(
        tenant_scoped(
            select(ExperimentRun.id)
            .where(ExperimentRun.experiment_id == experiment_id)
            .limit(1),
            ExperimentRun,
            context,
        )
    )
    if has_run is not None:
        raise _error("Experiment has dependent runs.", "experiment_in_use", 409)
    session.delete(experiment)
    record_event(
        session,
        action="experiment.delete",
        resource_type="experiment",
        resource_id=experiment_id,
        tenant_id=context.tenant_id,
        user_id=user_id,
        status="success",
    )
    _commit(session, deleting=True)


def experiment_detail(
    session: Session, context: TenantContext, experiment: Experiment
) -> dict:
    dataset = _dataset(session, context, experiment.dataset_id)
    associations = _associations(session, context, experiment.id)
    configurations = {}
    for association in associations:
        configuration = get_configuration(
            session, context, association.provider_configuration_id
        )
        provider = session.scalar(
            select(ModelProvider.name).where(
                ModelProvider.id == configuration.provider_id
            )
        )
        configurations[association.id] = {
            "id": association.id,
            "provider_configuration_id": configuration.id,
            "configuration_name": configuration.name,
            "provider": normalize_provider(provider) if provider else "unknown",
            "model_name": association.model_name,
            "parameters": association.parameters,
        }
    return {
        "id": experiment.id,
        "tenant_id": experiment.tenant_id,
        "name": experiment.name,
        "description": experiment.description,
        "dataset_id": experiment.dataset_id,
        "dataset_name": dataset.name,
        "status": experiment.status,
        "created_at": experiment.created_at,
        "updated_at": experiment.updated_at,
        "models": list(configurations.values()),
    }
