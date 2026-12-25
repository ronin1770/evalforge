"""Tenant-scoped experiment execution snapshots and read APIs."""

from datetime import timedelta
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.audit import record_event
from app.core.config import Settings
from app.core.exceptions import ApplicationError
from app.db.models import (
    Dataset,
    DatasetItem,
    ExperimentModel,
    ExperimentRun,
    ExperimentRunItem,
    ExperimentRunModel,
    ModelProvider,
    ModelResponse,
)
from app.model_adapters.contracts import ModelRequest
from app.model_adapters.errors import SAFE_MESSAGES, AdapterErrorCode
from app.tenancy.access import TenantContext, tenant_scoped
from app.tenancy.experiments import _configurations, get_experiment


def _missing() -> ApplicationError:
    return ApplicationError(
        "Experiment run not found.", code="experiment_run_not_found", status_code=404
    )


def get_run(
    session: Session, context: TenantContext, experiment_id: UUID, run_id: UUID
) -> ExperimentRun:
    run = session.scalar(
        tenant_scoped(
            select(ExperimentRun).where(
                ExperimentRun.id == run_id, ExperimentRun.experiment_id == experiment_id
            ),
            ExperimentRun,
            context,
        )
    )
    if run is None:
        raise _missing()
    return run


def create_run(
    session: Session,
    context: TenantContext,
    user_id: UUID,
    experiment_id: UUID,
    max_combinations: int,
    default_timeout_seconds: float,
    settings: Settings | None = None,
) -> ExperimentRun:
    experiment = get_experiment(session, context, experiment_id, lock=True)
    if experiment.status != "active":
        raise ApplicationError(
            "Experiment is not active.", code="experiment_not_active", status_code=409
        )
    active_run = session.scalar(
        tenant_scoped(
            select(ExperimentRun.id).where(
                ExperimentRun.experiment_id == experiment_id,
                ExperimentRun.status.in_(("pending", "running")),
            ),
            ExperimentRun,
            context,
        ).limit(1)
    )
    if active_run is not None:
        raise ApplicationError(
            "An execution is already active.",
            code="experiment_run_active",
            status_code=409,
        )
    dataset = session.scalar(
        tenant_scoped(
            select(Dataset)
            .where(Dataset.id == experiment.dataset_id)
            .with_for_update(),
            Dataset,
            context,
        )
    )
    if dataset is None or dataset.status != "active":
        raise ApplicationError(
            "Dataset is unavailable.",
            code="experiment_dataset_unavailable",
            status_code=422,
        )
    items = list(
        session.scalars(
            tenant_scoped(
                select(DatasetItem)
                .where(DatasetItem.dataset_id == dataset.id)
                .order_by(DatasetItem.ordinal, DatasetItem.id),
                DatasetItem,
                context,
            )
        )
    )
    models = list(
        session.scalars(
            tenant_scoped(
                select(ExperimentModel)
                .where(ExperimentModel.experiment_id == experiment.id)
                .order_by(ExperimentModel.id),
                ExperimentModel,
                context,
            )
        )
    )
    if not items or not models:
        raise ApplicationError(
            "Experiment requires items and models.",
            code="experiment_empty",
            status_code=422,
        )
    total = len(items) * len(models)
    if total > max_combinations:
        raise ApplicationError(
            "Experiment exceeds combination limit.",
            code="experiment_run_too_large",
            status_code=422,
        )
    configurations = {
        c.id: c
        for c in _configurations(
            session, context, [m.provider_configuration_id for m in models], settings
        )
    }
    run = ExperimentRun(
        id=uuid4(),
        tenant_id=context.tenant_id,
        experiment_id=experiment.id,
        status="pending",
        execution_version=2,
        total_combinations=total,
        completed_combinations=0,
        successful_combinations=0,
        failed_combinations=0,
    )
    session.add(run)
    for item in items:
        session.add(
            ExperimentRunItem(
                id=uuid4(),
                tenant_id=context.tenant_id,
                experiment_run_id=run.id,
                dataset_item_id=item.id,
                ordinal=item.ordinal,
                prompt=item.prompt,
                context=item.context,
                reference_response=item.reference_response,
                item_metadata=item.item_metadata,
            )
        )
    for model in models:
        configuration = configurations[model.provider_configuration_id]
        provider = session.scalar(
            select(ModelProvider.name).where(
                ModelProvider.id == configuration.provider_id
            )
        )
        parameters = dict(model.parameters)
        parameters.setdefault("timeout_seconds", default_timeout_seconds)
        try:
            for item in items:
                ModelRequest(
                    model=model.model_name,
                    prompt=item.prompt,
                    context=item.context,
                    **parameters,
                )
        except (ValidationError, TypeError):
            raise ApplicationError(
                "Experiment inputs are invalid.",
                code="experiment_run_invalid_input",
                status_code=422,
            ) from None
        session.add(
            ExperimentRunModel(
                id=uuid4(),
                tenant_id=context.tenant_id,
                experiment_run_id=run.id,
                experiment_model_id=model.id,
                provider_configuration_id=configuration.id,
                provider_name=provider,
                model_name=model.model_name,
                parameters=parameters,
            )
        )
    session.flush()
    accepted_at = session.scalar(select(func.clock_timestamp()))
    latest_trigger = session.scalar(
        tenant_scoped(
            select(ExperimentRun.created_at)
            .where(
                ExperimentRun.experiment_id == experiment_id,
                ExperimentRun.id != run.id,
            )
            .order_by(ExperimentRun.created_at.desc(), ExperimentRun.id.desc())
            .limit(1),
            ExperimentRun,
            context,
        )
    )
    if latest_trigger is not None and accepted_at < latest_trigger + timedelta(
        seconds=5
    ):
        session.rollback()
        raise ApplicationError(
            "Wait five seconds before starting another execution.",
            code="experiment_run_too_soon",
            status_code=409,
        )
    run.created_at = accepted_at
    run.updated_at = accepted_at
    record_event(
        session,
        action="experiment_run.create",
        resource_type="experiment_run",
        resource_id=run.id,
        tenant_id=context.tenant_id,
        user_id=user_id,
        status="success",
    )
    session.commit()
    return run


def list_runs(
    session: Session,
    context: TenantContext,
    experiment_id: UUID,
    limit: int,
    offset: int,
) -> list[ExperimentRun]:
    get_experiment(session, context, experiment_id)
    return list(
        session.scalars(
            tenant_scoped(
                select(ExperimentRun)
                .where(ExperimentRun.experiment_id == experiment_id)
                .order_by(ExperimentRun.created_at.desc(), ExperimentRun.id.desc())
                .limit(limit)
                .offset(offset),
                ExperimentRun,
                context,
            )
        )
    )


def count_runs(session: Session, context: TenantContext, experiment_id: UUID) -> int:
    get_experiment(session, context, experiment_id)
    return (
        session.scalar(
            tenant_scoped(
                select(func.count())
                .select_from(ExperimentRun)
                .where(ExperimentRun.experiment_id == experiment_id),
                ExperimentRun,
                context,
            )
        )
        or 0
    )


def list_results(
    session: Session,
    context: TenantContext,
    experiment_id: UUID,
    run_id: UUID,
    limit: int,
    offset: int,
    dataset_item_id: UUID | None = None,
    experiment_model_id: UUID | None = None,
    status: str | None = None,
    result_id: UUID | None = None,
) -> list[dict]:
    get_run(session, context, experiment_id, run_id)
    query = tenant_scoped(
        select(
            ModelResponse,
            ExperimentRunItem.dataset_item_id,
            ExperimentRunModel.experiment_model_id,
        )
        .join(
            ExperimentRunItem,
            (ExperimentRunItem.tenant_id == ModelResponse.tenant_id)
            & (ExperimentRunItem.experiment_run_id == ModelResponse.experiment_run_id)
            & (ExperimentRunItem.id == ModelResponse.experiment_run_item_id),
        )
        .join(
            ExperimentRunModel,
            (ExperimentRunModel.tenant_id == ModelResponse.tenant_id)
            & (ExperimentRunModel.experiment_run_id == ModelResponse.experiment_run_id)
            & (ExperimentRunModel.id == ModelResponse.experiment_run_model_id),
        )
        .where(
            ModelResponse.experiment_run_id == run_id,
            ModelResponse.status.in_(("completed", "failed")),
        )
        .order_by(ModelResponse.created_at, ModelResponse.id)
        .limit(limit)
        .offset(offset),
        ModelResponse,
        context,
    )
    if dataset_item_id is not None:
        query = query.where(ExperimentRunItem.dataset_item_id == dataset_item_id)
    if experiment_model_id is not None:
        query = query.where(
            ExperimentRunModel.experiment_model_id == experiment_model_id
        )
    if status is not None:
        query = query.where(ModelResponse.status == status)
    if result_id is not None:
        query = query.where(ModelResponse.id == result_id)
    return [
        {
            **{
                key: getattr(result, key)
                for key in (
                    "id",
                    "experiment_run_item_id",
                    "experiment_run_model_id",
                    "status",
                    "response_text",
                    "input_tokens",
                    "output_tokens",
                    "total_tokens",
                    "latency_ms",
                    "finish_reason",
                    "provider_response_id",
                    "attempt_count",
                    "error_code",
                    "error_message",
                )
            },
            "dataset_item_id": dataset_item_id,
            "experiment_model_id": experiment_model_id,
        }
        for result, dataset_item_id, experiment_model_id in session.execute(query)
    ]


def get_result(
    session: Session,
    context: TenantContext,
    experiment_id: UUID,
    run_id: UUID,
    result_id: UUID,
) -> dict:
    rows = list_results(
        session, context, experiment_id, run_id, 1, 0, result_id=result_id
    )
    if not rows:
        raise ApplicationError(
            "Result not found.", code="result_not_found", status_code=404
        )
    return rows[0]


def list_combinations(
    session: Session,
    context: TenantContext,
    experiment_id: UUID,
    run_id: UUID,
    limit: int,
    offset: int,
    experiment_model_id: UUID | None = None,
    status: str | None = None,
) -> dict:
    """Page over the immutable item/model grid, including absent responses."""
    get_run(session, context, experiment_id, run_id)
    query = (
        select(ExperimentRunItem, ExperimentRunModel, ModelResponse)
        .select_from(ExperimentRunItem)
        .join(
            ExperimentRunModel,
            and_(
                ExperimentRunModel.tenant_id == ExperimentRunItem.tenant_id,
                ExperimentRunModel.experiment_run_id
                == ExperimentRunItem.experiment_run_id,
            ),
        )
        .outerjoin(
            ModelResponse,
            and_(
                ModelResponse.tenant_id == ExperimentRunItem.tenant_id,
                ModelResponse.experiment_run_id == ExperimentRunItem.experiment_run_id,
                ModelResponse.experiment_run_item_id == ExperimentRunItem.id,
                ModelResponse.experiment_run_model_id == ExperimentRunModel.id,
            ),
        )
        .where(ExperimentRunItem.experiment_run_id == run_id)
    )
    query = tenant_scoped(query, ExperimentRunItem, context)
    if experiment_model_id is not None:
        query = query.where(
            ExperimentRunModel.experiment_model_id == experiment_model_id
        )
    if status is not None:
        if status == "pending":
            query = query.where(
                (ModelResponse.id.is_(None)) | (ModelResponse.status == "pending")
            )
        else:
            query = query.where(ModelResponse.status == status)
    total = (
        session.scalar(
            select(func.count()).select_from(query.order_by(None).subquery())
        )
        or 0
    )
    rows = session.execute(
        query.order_by(
            ExperimentRunItem.ordinal,
            ExperimentRunItem.id,
            ExperimentRunModel.id,
        )
        .limit(limit)
        .offset(offset)
    )
    return {
        "items": [
            {
                "dataset_item_id": item.dataset_item_id,
                "experiment_run_item_id": item.id,
                "ordinal": item.ordinal,
                "prompt": item.prompt,
                "context": item.context,
                "reference_response": item.reference_response,
                "experiment_model_id": model.experiment_model_id,
                "experiment_run_model_id": model.id,
                "provider_configuration_id": model.provider_configuration_id,
                "provider_name": model.provider_name,
                "model_name": model.model_name,
                "status": response.status if response else "pending",
                "response_text": response.response_text if response else None,
                "input_tokens": response.input_tokens if response else None,
                "output_tokens": response.output_tokens if response else None,
                "total_tokens": response.total_tokens if response else None,
                "attempt_count": response.attempt_count if response else 0,
                "error_code": (
                    response.error_code
                    if response
                    and response.error_code in AdapterErrorCode._value2member_map_
                    else "unknown_error"
                    if response and response.status == "failed"
                    else None
                ),
                "error_message": (
                    SAFE_MESSAGES[AdapterErrorCode(response.error_code)]
                    if response
                    and response.error_code in AdapterErrorCode._value2member_map_
                    else "Execution failed."
                    if response and response.status == "failed"
                    else None
                ),
            }
            for item, model, response in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def run_summary(
    session: Session, context: TenantContext, experiment_id: UUID, run_id: UUID
) -> dict:
    get_run(session, context, experiment_id, run_id)
    models = list(
        session.execute(
            tenant_scoped(
                select(
                    ExperimentRunModel.experiment_model_id,
                    ExperimentRunModel.provider_configuration_id,
                    ExperimentRunModel.provider_name,
                    ExperimentRunModel.model_name,
                )
                .where(ExperimentRunModel.experiment_run_id == run_id)
                .order_by(ExperimentRunModel.id),
                ExperimentRunModel,
                context,
            )
        ).mappings()
    )
    item_count = (
        session.scalar(
            tenant_scoped(
                select(func.count())
                .select_from(ExperimentRunItem)
                .where(ExperimentRunItem.experiment_run_id == run_id),
                ExperimentRunItem,
                context,
            )
        )
        or 0
    )
    usage = session.execute(
        tenant_scoped(
            select(
                func.sum(ModelResponse.input_tokens),
                func.sum(ModelResponse.output_tokens),
                func.sum(ModelResponse.total_tokens),
            ).where(ModelResponse.experiment_run_id == run_id),
            ModelResponse,
            context,
        )
    ).one()
    return {
        "dataset_item_count": item_count,
        "models": [dict(row) for row in models],
        "input_tokens": usage[0],
        "output_tokens": usage[1],
        "total_tokens": usage[2],
    }
