"""Centralized application exception handling."""

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


class ApplicationError(Exception):
    """Base exception for errors safe to expose to API clients."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "application_error",
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class APIContractError(Exception):
    """An error with the compact response contract used by authentication."""

    def __init__(
        self,
        detail: str,
        *,
        status_code: int,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code
        self.headers = headers or {}


def error_response(*, status_code: int, code: str, message: str) -> JSONResponse:
    """Build the standard API error response."""
    content: dict[str, dict[str, Any]] = {
        "error": {
            "code": code,
            "message": message,
        }
    }
    return JSONResponse(status_code=status_code, content=content)


async def application_error_handler(
    _request: Request, exc: ApplicationError
) -> JSONResponse:
    """Return errors intentionally raised by application code."""
    return error_response(
        status_code=exc.status_code,
        code=exc.code,
        message=exc.message,
    )


async def api_contract_error_handler(
    _request: Request, exc: APIContractError
) -> JSONResponse:
    """Return an authentication error without reflecting submitted values."""
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=exc.headers,
    )


async def validation_error_handler(
    request: Request, _exc: RequestValidationError
) -> JSONResponse:
    """Return a stable response for invalid request data."""
    auth_prefix = f"{request.app.state.settings.api_v1_prefix}/auth"
    if request.url.path.startswith(auth_prefix):
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": "Invalid request"},
        )
    return error_response(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        code="validation_error",
        message="The request data is invalid.",
    )


async def http_error_handler(
    _request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    """Normalize framework HTTP errors."""
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return error_response(
        status_code=exc.status_code,
        code="http_error",
        message=message,
    )


async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Log unexpected exceptions and return a safe response."""
    logger.exception(
        "Unhandled exception while processing %s %s",
        request.method,
        request.url.path,
        exc_info=exc,
    )
    return error_response(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        code="internal_server_error",
        message="An unexpected error occurred.",
    )


def register_exception_handlers(application: FastAPI) -> None:
    """Register all centralized exception handlers."""
    application.add_exception_handler(ApplicationError, application_error_handler)
    application.add_exception_handler(APIContractError, api_contract_error_handler)
    application.add_exception_handler(RequestValidationError, validation_error_handler)
    application.add_exception_handler(StarletteHTTPException, http_error_handler)
    application.add_exception_handler(Exception, unexpected_error_handler)
