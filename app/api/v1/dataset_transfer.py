"""Dataset CSV and JSON import/export endpoints."""

import asyncio
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response

from app.api.v1.authorization import (
    TENANT_ACCESS_RESPONSES,
    BrowserCurrentUser,
    DatabaseSession,
    TenantAuthorization,
    require_browser_permission,
)
from app.audit import record_outcome
from app.core.exceptions import ApplicationError
from app.tenancy.dataset_transfer import export_items, import_items, parse_import
from app.tenancy.datasets import get_dataset
from app.tenancy.permissions import Permission

router = APIRouter(
    prefix="/tenants/{tenant_id}/datasets/{dataset_id}",
    tags=["dataset transfer"],
    responses=TENANT_ACCESS_RESPONSES,
)
Reader = Annotated[
    TenantAuthorization,
    Depends(require_browser_permission(Permission.READ_EXPERIMENTS)),
]
Editor = Annotated[
    TenantAuthorization,
    Depends(require_browser_permission(Permission.MANAGE_EXPERIMENTS, for_update=True)),
]


@router.post("/import")
async def import_dataset(
    dataset_id: UUID,
    request: Request,
    file: Annotated[UploadFile, File()],
    user: BrowserCurrentUser,
    access: Editor,
    session: DatabaseSession,
    format: Annotated[Literal["csv", "json"] | None, Query()] = None,
):
    context = await access()
    await asyncio.to_thread(get_dataset, session, context, dataset_id)
    selected = format or (file.filename or "").rsplit(".", 1)[-1].lower()
    if selected not in {"csv", "json"}:
        raise ApplicationError(
            "Supported formats are csv and json.",
            code="unsupported_format",
            status_code=415,
        )
    try:
        data = await file.read(request.app.state.settings.max_dataset_import_bytes + 1)
        if len(data) > request.app.state.settings.max_dataset_import_bytes:
            raise ApplicationError(
                "Uploaded file is too large.", code="upload_too_large", status_code=413
            )
        records, failure = parse_import(
            data, selected, request.app.state.settings.max_dataset_import_records
        )
        if failure:
            await asyncio.to_thread(
                record_outcome,
                session,
                action="dataset.import",
                resource_type="dataset",
                resource_id=dataset_id,
                tenant_id=context.tenant_id,
                user_id=user.id,
                status="failure",
                metadata={
                    "reason": "operation_failed",
                    "format": selected,
                    "total_records": failure["total_records"],
                    "invalid_records": failure["invalid_records"],
                },
            )
            return JSONResponse(status_code=422, content=failure)
        result = await asyncio.to_thread(
            import_items, session, context, user.id, dataset_id, records, selected
        )
        return result
    finally:
        await file.close()


@router.get("/export")
async def export_dataset(
    dataset_id: UUID,
    user: BrowserCurrentUser,
    access: Reader,
    session: DatabaseSession,
    format: Literal["csv", "json"] = "csv",
):
    content = await asyncio.to_thread(
        export_items, session, await access(), user.id, dataset_id, format
    )
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8" if format == "csv" else "application/json",
        headers={
            "Content-Disposition": (
                f'attachment; filename="dataset-{dataset_id}.{format}"'
            )
        },
    )
