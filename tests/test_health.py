"""Health endpoint tests."""

from tests.client import ASGITestClient


def test_health_endpoint(client: ASGITestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "EvalForge",
    }


def test_health_endpoint_is_in_openapi_schema(client: ASGITestClient) -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/health" in response.json()["paths"]
