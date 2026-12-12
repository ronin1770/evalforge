"""Tenant scoped dataset item operations."""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import record_event
from app.core.exceptions import ApplicationError
from app.db.models import DatasetItem
from app.tenancy.access import TenantContext, tenant_scoped
from app.tenancy.datasets import get_dataset


def _missing() -> ApplicationError:
    return ApplicationError(
        "Dataset item not found.", code="dataset_item_not_found", status_code=404
    )


def _writable(dataset) -> None:
    if dataset.status == "archived":
        raise ApplicationError(
            "Archived datasets cannot be modified.",
            code="dataset_archived",
            status_code=409,
        )


def _commit(session: Session, *, deletion: bool = False) -> None:
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        sqlstate = getattr(exc.orig, "sqlstate", None) or getattr(
            exc.orig, "pgcode", None
        )
        if deletion and sqlstate == "23503":
            raise ApplicationError(
                "Dataset item has dependent evaluation records.",
                code="dataset_item_in_use",
                status_code=409,
            ) from None
        raise


def get_item(
    session: Session, context: TenantContext, dataset_id: UUID, item_id: UUID
) -> DatasetItem:
    get_dataset(session, context, dataset_id)
    item = session.scalar(
        tenant_scoped(
            select(DatasetItem).where(
                DatasetItem.dataset_id == dataset_id, DatasetItem.id == item_id
            ),
            DatasetItem,
            context,
        )
    )
    if item is None:
        raise _missing()
    return item


def list_items(
    session: Session,
    context: TenantContext,
    dataset_id: UUID,
    limit: int,
    offset: int,
    prompt: str | None,
) -> list[DatasetItem]:
    get_dataset(session, context, dataset_id)
    query = tenant_scoped(
        select(DatasetItem).where(DatasetItem.dataset_id == dataset_id),
        DatasetItem,
        context,
    )
    if prompt:
        escaped = prompt.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(DatasetItem.prompt.ilike(f"%{escaped}%", escape="\\"))
    return list(
        session.scalars(
            query.order_by(DatasetItem.ordinal, DatasetItem.id)
            .limit(limit)
            .offset(offset)
        )
    )


def create_item(
    session: Session,
    context: TenantContext,
    user_id: UUID,
    dataset_id: UUID,
    values: dict,
) -> DatasetItem:
    dataset = get_dataset(session, context, dataset_id, lock=True)
    _writable(dataset)
    values = dict(values)
    values["item_metadata"] = values.pop("metadata")
    next_ordinal = session.scalar(
        tenant_scoped(
            select(func.coalesce(func.max(DatasetItem.ordinal), -1) + 1).where(
                DatasetItem.dataset_id == dataset_id
            ),
            DatasetItem,
            context,
        )
    )
    item = DatasetItem(
        id=uuid4(),
        tenant_id=context.tenant_id,
        dataset_id=dataset_id,
        ordinal=next_ordinal,
        **values,
    )
    session.add(item)
    record_event(
        session,
        action="dataset_item.create",
        resource_type="dataset_item",
        resource_id=item.id,
        tenant_id=context.tenant_id,
        user_id=user_id,
        status="success",
    )
    _commit(session)
    return item


def update_item(
    session: Session,
    context: TenantContext,
    user_id: UUID,
    dataset_id: UUID,
    item_id: UUID,
    changes: dict,
) -> DatasetItem:
    dataset = get_dataset(session, context, dataset_id, lock=True)
    item = get_item(session, context, dataset_id, item_id)
    _writable(dataset)
    for key, value in changes.items():
        setattr(item, "item_metadata" if key == "metadata" else key, value)
    if session.is_modified(item):
        item.updated_at = datetime.now(timezone.utc)
    record_event(
        session,
        action="dataset_item.update",
        resource_type="dataset_item",
        resource_id=item.id,
        tenant_id=context.tenant_id,
        user_id=user_id,
        status="success",
    )
    _commit(session)
    return item


def delete_item(
    session: Session,
    context: TenantContext,
    user_id: UUID,
    dataset_id: UUID,
    item_id: UUID,
) -> None:
    dataset = get_dataset(session, context, dataset_id, lock=True)
    item = get_item(session, context, dataset_id, item_id)
    _writable(dataset)
    session.delete(item)
    record_event(
        session,
        action="dataset_item.delete",
        resource_type="dataset_item",
        resource_id=item_id,
        tenant_id=context.tenant_id,
        user_id=user_id,
        status="success",
    )
    _commit(session, deletion=True)
