"""Tenant scoped dataset writes and reads."""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import record_event
from app.core.exceptions import ApplicationError
from app.db.models import Dataset
from app.tenancy.access import TenantContext, tenant_scoped


def _missing() -> ApplicationError:
    return ApplicationError(
        "Dataset not found.", code="dataset_not_found", status_code=404
    )


def _commit(
    session: Session, *, duplicate: bool = False, deletion: bool = False
) -> None:
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if duplicate and constraint == "uq_datasets_tenant_name":
            raise ApplicationError(
                "Dataset name is already in use.",
                code="dataset_name_conflict",
                status_code=409,
            ) from None
        if (
            deletion
            and (
                getattr(exc.orig, "pgcode", None) or getattr(exc.orig, "sqlstate", None)
            )
            == "23503"
        ):
            raise ApplicationError(
                "Dataset has dependent evaluation records.",
                code="dataset_in_use",
                status_code=409,
            ) from None
        raise


def get_dataset(
    session: Session, context: TenantContext, dataset_id: UUID, *, lock: bool = False
) -> Dataset:
    query = tenant_scoped(
        select(Dataset).where(Dataset.id == dataset_id), Dataset, context
    )
    if lock:
        query = query.with_for_update()
    dataset = session.scalar(query)
    if dataset is None:
        raise _missing()
    return dataset


def list_datasets(
    session: Session,
    context: TenantContext,
    limit: int,
    offset: int,
    name: str | None,
    status: str | None,
) -> list[Dataset]:
    query = tenant_scoped(select(Dataset), Dataset, context)
    if name:
        escaped = name.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(Dataset.name.ilike(f"%{escaped}%", escape="\\"))
    if status:
        query = query.where(Dataset.status == status)
    return list(
        session.scalars(
            query.order_by(Dataset.created_at, Dataset.id).limit(limit).offset(offset)
        )
    )


def create_dataset(
    session: Session,
    context: TenantContext,
    user_id: UUID,
    name: str,
    description: str | None,
) -> Dataset:
    dataset = Dataset(
        id=uuid4(),
        tenant_id=context.tenant_id,
        created_by=user_id,
        name=name,
        description=description,
        status="active",
    )
    session.add(dataset)
    record_event(
        session,
        action="dataset.create",
        resource_type="dataset",
        resource_id=dataset.id,
        tenant_id=context.tenant_id,
        user_id=user_id,
        status="success",
    )
    _commit(session, duplicate=True)
    return dataset


def update_dataset(
    session: Session,
    context: TenantContext,
    user_id: UUID,
    dataset_id: UUID,
    changes: dict,
) -> Dataset:
    dataset = get_dataset(session, context, dataset_id, lock=True)
    if dataset.status == "archived":
        raise ApplicationError(
            "Archived datasets cannot be updated.",
            code="dataset_archived",
            status_code=409,
        )
    for key, value in changes.items():
        setattr(dataset, key, value)
    if session.is_modified(dataset):
        dataset.updated_at = datetime.now(timezone.utc)
    record_event(
        session,
        action="dataset.update",
        resource_type="dataset",
        resource_id=dataset.id,
        tenant_id=context.tenant_id,
        user_id=user_id,
        status="success",
    )
    _commit(session, duplicate=True)
    return dataset


def set_dataset_status(
    session: Session,
    context: TenantContext,
    user_id: UUID,
    dataset_id: UUID,
    status: str,
) -> Dataset:
    dataset = get_dataset(session, context, dataset_id, lock=True)
    if dataset.status != status:
        now = datetime.now(timezone.utc)
        dataset.status = status
        dataset.archived_at = now if status == "archived" else None
        dataset.updated_at = now
    record_event(
        session,
        action="dataset.archive" if status == "archived" else "dataset.restore",
        resource_type="dataset",
        resource_id=dataset.id,
        tenant_id=context.tenant_id,
        user_id=user_id,
        status="success",
    )
    _commit(session)
    return dataset


def delete_dataset(
    session: Session, context: TenantContext, user_id: UUID, dataset_id: UUID
) -> None:
    dataset = get_dataset(session, context, dataset_id, lock=True)
    session.delete(dataset)
    record_event(
        session,
        action="dataset.delete",
        resource_type="dataset",
        resource_id=dataset_id,
        tenant_id=context.tenant_id,
        user_id=user_id,
        status="success",
    )
    _commit(session, deletion=True)
