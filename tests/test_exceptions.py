"""Centralized exception-handler tests."""

from fastapi import APIRouter

from app.core.exceptions import ApplicationError
from tests.client import ASGITestClient


def test_not_found_uses_standard_error_response(client: ASGITestClient) -> None:
    response = client.get("/missing")

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "http_error",
            "message": "Not Found",
        }
    }


def test_application_error_uses_standard_error_response(client: ASGITestClient) -> None:
    router = APIRouter()

    @router.get("/_test/application-error")
    async def raise_application_error() -> None:
        raise ApplicationError(
            "The requested operation could not be completed.",
            code="operation_failed",
            status_code=409,
        )

    client.app.include_router(router)
    response = client.get("/_test/application-error")

    assert response.status_code == 409
    assert response.json() == {
        "error": {
            "code": "operation_failed",
            "message": "The requested operation could not be completed.",
        }
    }


def test_unexpected_error_does_not_leak_details(client: ASGITestClient) -> None:
    router = APIRouter()

    @router.get("/_test/unexpected-error")
    async def raise_unexpected_error() -> None:
        raise RuntimeError("sensitive internal detail")

    client.app.include_router(router)
    response = client.get("/_test/unexpected-error")

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "internal_server_error",
            "message": "An unexpected error occurred.",
        }
    }
    assert "sensitive internal detail" not in response.text
