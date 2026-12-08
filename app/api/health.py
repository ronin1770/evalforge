"""Application health endpoint."""

from typing import Literal

from fastapi import APIRouter, Request, status
from pydantic import BaseModel

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    """Response returned by the liveness endpoint."""

    status: Literal["ok"]
    service: str


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Check API health",
)
async def health(request: Request) -> HealthResponse:
    """Report that the API process is running."""
    return HealthResponse(status="ok", service=request.app.state.settings.app_name)
