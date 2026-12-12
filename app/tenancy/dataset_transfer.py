"""Portable dataset parsing, serialization, and atomic transfer operations."""

import csv
import io
import json
import unicodedata
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import audited_write, record_event
from app.core.exceptions import ApplicationError
from app.db.models import DatasetItem
from app.tenancy.access import TenantContext, tenant_scoped
from app.tenancy.datasets import get_dataset

FIELDS = ("prompt", "context", "reference_response")
FORMULA = frozenset("=+-@＝＋－＠")
CONTROL = frozenset("\t\r\n")
MAX_ERRORS = 100


def csv_safe(value: str | None) -> str:
    if not value:
        return value or ""
    if value[0] in FORMULA | CONTROL:
        return "'" + value
    index = 0
    while index < len(value) and (
        value[index].isspace() or unicodedata.category(value[index]) in {"Cc", "Cf"}
    ):
        index += 1
    return "'" + value if index < len(value) and value[index] in FORMULA else value


def _failure(message: str, *, row: int | None = None, field: str | None = None) -> dict:
    error = {"message": message}
    if row is not None:
        error["row"] = row
    if field is not None:
        error["field"] = field
    return error


def parse_import(
    data: bytes, format: str, max_records: int
) -> tuple[list[dict], dict | None]:
    try:
        content = data.decode("utf-8-sig" if format == "csv" else "utf-8")
    except UnicodeDecodeError:
        return [], _summary(0, 0, [_failure("File must be UTF-8 encoded.")])
    try:
        if format == "json":
            records = json.loads(content)
            if not isinstance(records, list):
                return [], _summary(0, 0, [_failure("JSON must be an array.")])
        else:
            reader = csv.DictReader(io.StringIO(content, newline=""), strict=True)
            headers = reader.fieldnames
            if (
                not headers
                or len(headers) != len(set(headers))
                or set(headers) - set(FIELDS)
                or "prompt" not in headers
            ):
                return [], _summary(
                    0,
                    0,
                    [_failure("CSV headers must be unique and include prompt.")],
                )
            records = []
            for record in reader:
                if len(records) >= max_records:
                    return [], _summary(
                        len(records) + 1, 0, [_failure("Record limit exceeded.")]
                    )
                records.append(record)
    except (ValueError, csv.Error):
        return [], _summary(0, 0, [_failure("Malformed file.")])
    if not records:
        return [], _summary(
            0, 0, [_failure("Import must contain at least one record.")]
        )
    if len(records) > max_records:
        return [], _summary(len(records), 0, [_failure("Record limit exceeded.")])
    valid = []
    errors = []
    invalid = 0
    error_count = 0
    for number, record in enumerate(records, 1):
        row_errors = []
        if not isinstance(record, dict):
            row_errors.append(_failure("Expected an object.", row=number))
        else:
            for key in record.keys() - set(FIELDS):
                if key is None:
                    row_errors.append(
                        _failure("CSV row has extra columns.", row=number)
                    )
                else:
                    row_errors.append(
                        _failure("Unknown field.", row=number, field=str(key))
                    )
            values = {key: record.get(key) for key in FIELDS}
            if not isinstance(values["prompt"], str) or not values["prompt"].strip():
                row_errors.append(
                    _failure(
                        "Prompt must be a nonblank string.", row=number, field="prompt"
                    )
                )
            for key in FIELDS[1:]:
                if values[key] is not None and not isinstance(values[key], str):
                    row_errors.append(
                        _failure("Expected a string or null.", row=number, field=key)
                    )
        if row_errors:
            invalid += 1
            error_count += len(row_errors)
            errors.extend(row_errors[: max(0, MAX_ERRORS - len(errors))])
        else:
            valid.append(values)
    if invalid:
        return [], _summary(
            len(records), invalid, errors, truncated=error_count > len(errors)
        )
    return valid, None


def _summary(
    total: int, invalid: int, errors: list[dict], *, truncated: bool = False
) -> dict:
    return {
        "status": "failed",
        "total_records": total,
        "imported_records": 0,
        "invalid_records": invalid,
        "errors": errors,
        "errors_truncated": truncated,
    }


def import_items(
    session: Session,
    context: TenantContext,
    user_id: UUID,
    dataset_id: UUID,
    records: list[dict],
    format: str,
) -> dict:
    def operation() -> dict:
        dataset = get_dataset(session, context, dataset_id, lock=True)
        if dataset.status != "active":
            raise ApplicationError(
                "Archived datasets cannot be modified.",
                code="dataset_archived",
                status_code=409,
            )
        next_ordinal = session.scalar(
            tenant_scoped(
                select(func.coalesce(func.max(DatasetItem.ordinal), -1) + 1).where(
                    DatasetItem.dataset_id == dataset_id
                ),
                DatasetItem,
                context,
            )
        )
        session.add_all(
            DatasetItem(
                id=uuid4(),
                tenant_id=context.tenant_id,
                dataset_id=dataset_id,
                ordinal=next_ordinal + index,
                item_metadata={},
                **record,
            )
            for index, record in enumerate(records)
        )
        record_event(
            session,
            action="dataset.import",
            resource_type="dataset",
            resource_id=dataset_id,
            tenant_id=context.tenant_id,
            user_id=user_id,
            status="success",
            metadata={
                "format": format,
                "total_records": len(records),
                "imported_records": len(records),
            },
        )
        session.commit()
        return {
            "status": "success",
            "total_records": len(records),
            "imported_records": len(records),
            "invalid_records": 0,
            "errors": [],
        }

    return audited_write(
        session,
        operation,
        action="dataset.import",
        resource_type="dataset",
        tenant_id=context.tenant_id,
        user_id=user_id,
        resource_id=dataset_id,
    )


def export_items(
    session: Session,
    context: TenantContext,
    user_id: UUID,
    dataset_id: UUID,
    format: str,
) -> str:
    get_dataset(session, context, dataset_id)
    query = tenant_scoped(
        select(DatasetItem).where(DatasetItem.dataset_id == dataset_id),
        DatasetItem,
        context,
    )
    items = session.scalars(query.order_by(DatasetItem.ordinal, DatasetItem.id)).all()
    records = [{key: getattr(item, key) for key in FIELDS} for item in items]
    if format == "json":
        output = json.dumps(records, ensure_ascii=False)
    else:
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow(FIELDS)
        writer.writerows(
            [csv_safe(record[key]) for key in FIELDS] for record in records
        )
        output = buffer.getvalue()
    record_event(
        session,
        action="dataset.export",
        resource_type="dataset",
        resource_id=dataset_id,
        tenant_id=context.tenant_id,
        user_id=user_id,
        status="success",
        metadata={"format": format, "exported_records": len(records)},
    )
    session.commit()
    return output
