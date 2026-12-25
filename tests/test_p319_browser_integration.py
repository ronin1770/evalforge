"""P3-19 experiment creation uses the existing browser CSRF contract."""

from types import SimpleNamespace
from uuid import uuid4

import app.auth.browser_api as browser_api
from app.db.session import get_async_db_session


def test_experiment_create_requires_browser_csrf(client, monkeypatch):
    user = SimpleNamespace(id=uuid4())
    monkeypatch.setattr(browser_api, "current_web_user", lambda session, raw: user)

    async def session():
        yield None

    client.app.dependency_overrides[get_async_db_session] = session
    try:
        path = f"/api/v1/tenants/{uuid4()}/experiments"
        payload = {
            "name": "Trial",
            "dataset_id": str(uuid4()),
            "provider_configuration_ids": [str(uuid4())],
        }
        headers = {"Cookie": "__Host-evalforge_session=opaque"}
        assert client.post(path, json=payload, headers=headers).status_code == 403
        headers["Origin"] = client.app.state.settings.frontend_public_origin
        assert client.post(path, json=payload, headers=headers).status_code == 403
    finally:
        client.app.dependency_overrides.pop(get_async_db_session, None)
