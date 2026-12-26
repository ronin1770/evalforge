"""Overview routing and unauthenticated access contract."""

from uuid import uuid4


def test_overview_routes_require_browser_auth(client):
    paths = client.get("/openapi.json").json()["paths"]
    base = "/api/v1/tenants/{tenant_id}/overview"
    assert "get" in paths[f"{base}/summary"]
    assert "get" in paths[f"{base}/activity"]
    tenant_id = uuid4()
    for resource in ("summary", "activity"):
        response = client.get(f"/api/v1/tenants/{tenant_id}/overview/{resource}")
        assert response.status_code == 401


def test_activity_limit_is_bounded(client):
    route = client.get("/openapi.json").json()["paths"][
        "/api/v1/tenants/{tenant_id}/overview/activity"
    ]["get"]
    limit = next(item for item in route["parameters"] if item["name"] == "limit")
    assert limit["schema"]["minimum"] == 1
    assert limit["schema"]["maximum"] == 50
    assert limit["schema"]["default"] == 10
