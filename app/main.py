"""FastAPI application entry point."""

from fastapi import FastAPI

from app.api.middleware import RequestBodyLimitMiddleware
from app.api.router import create_api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure an EvalForge FastAPI application."""
    app_settings = settings or get_settings()
    configure_logging(app_settings.log_level)

    application = FastAPI(
        title=app_settings.app_name,
        version=app_settings.app_version,
        debug=app_settings.debug,
    )
    application.state.settings = app_settings
    application.add_middleware(
        RequestBodyLimitMiddleware,
        max_bytes=app_settings.max_request_body_bytes,
        import_bytes=app_settings.max_dataset_import_bytes
        + app_settings.max_dataset_import_overhead_bytes,
        api_prefix=app_settings.api_v1_prefix,
    )
    application.include_router(create_api_router(app_settings.api_v1_prefix))
    register_exception_handlers(application)
    return application


app = create_app()
