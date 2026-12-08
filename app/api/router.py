"""Top-level API router composition."""

from fastapi import APIRouter

from app.api.health import router as health_router
from app.api.v1.router import router as v1_router


def create_api_router(api_v1_prefix: str) -> APIRouter:
    """Compose unversioned operational and versioned application routes."""
    router = APIRouter()
    router.include_router(health_router)
    router.include_router(v1_router, prefix=api_v1_prefix)
    return router
