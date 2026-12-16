"""P2-09 provider configuration contracts; integration tests use the runtime role."""

import asyncio
from uuid import UUID, uuid4

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import inspect, select

from app.core.exceptions import ApplicationError
from app.db.models import (
    AuditLog,
    Dataset,
    Experiment,
    ExperimentModel,
    ModelProvider,
    ProviderConfiguration,
)
from app.db.tenant_context import set_identity, set_tenant
from app.model_adapters.configuration import resolve_provider_configuration
from tests.test_tenant_api import tenant_db as provider_db_fixture  # noqa: F401


def patch(client, path, headers, payload):
    return asyncio.run(client._request("PATCH", path, headers=headers, json=payload))


def delete(client, path, headers):
    return asyncio.run(client._request("DELETE", path, headers=headers))


def test_provider_configuration_routes_and_auth(client):
    base = "/api/v1/tenants/{tenant_id}/provider-configurations"
    paths = client.get("/openapi.json").json()["paths"]
    assert {"post", "get"} <= paths[base].keys()
    assert {"get", "patch", "delete"} <= paths[base + "/{configuration_id}"].keys()
    assert client.get(base.replace("{tenant_id}", str(uuid4()))).status_code == 401


def test_migration_columns_preserve_legacy_model(client, provider_db_fixture):  # noqa: F811
    engine, sessions, prefix, user = provider_db_fixture
    owner_id, owner = user()
    created = client.post(
        "/api/v1/tenants",
        headers=owner,
        json={"name": "Legacy", "slug": prefix + "-migration"},
    )
    assert created.status_code == 201, created.text
    tenant = created.json()["id"]
    columns = {
        column["name"]: column
        for column in inspect(engine).get_columns(
            "provider_configurations", schema="evalforge"
        )
    }
    assert columns["model"]["nullable"] is True
    assert columns["is_active"]["nullable"] is False
    assert {"temperature", "max_output_tokens", "timeout_seconds"} <= columns.keys()
    with sessions() as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(tenant))
        provider_id = session.scalar(
            select(ModelProvider.id).where(ModelProvider.name == "OpenAI")
        )
        legacy = ProviderConfiguration(
            tenant_id=UUID(tenant),
            provider_id=provider_id,
            name="legacy",
            encrypted_credentials=b"legacy-ciphertext",
            settings={},
        )
        session.add(legacy)
        session.commit()
        assert legacy.model is None
        assert legacy.is_active is True
        with pytest.raises(ApplicationError) as missing:
            resolve_provider_configuration(
                session,
                user_id=owner_id,
                tenant_id=UUID(tenant),
                configuration_id=legacy.id,
                settings=client.app.state.settings,
            )
        assert missing.value.code == "provider_configuration_model_required"


def test_configuration_crud_security_and_resolution(client, provider_db_fixture):  # noqa: F811
    engine, sessions, prefix, user = provider_db_fixture
    key = Fernet.generate_key().decode()
    client.app.state.settings.provider_credential_encryption_key = SecretStr(key)
    owner_id, owner = user()
    viewer_id, viewer = user()
    _, outsider = user()

    def tenant(headers, suffix):
        response = client.post(
            "/api/v1/tenants",
            headers=headers,
            json={"name": "Providers", "slug": prefix + suffix},
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    first = tenant(owner, "-providers-a")
    second = tenant(outsider, "-providers-b")
    membership = client.post(
        f"/api/v1/tenants/{first}/memberships",
        headers=owner,
        json={"user_id": str(viewer_id), "role": "viewer"},
    )
    assert membership.status_code == 201
    base = f"/api/v1/tenants/{first}/provider-configurations"
    payload = {
        "name": "Gemini Testing",
        "provider": " Google ",
        "model": "gemini-3.1-flash-lite",
        "api_key": "secret-a",
        "max_output_tokens": 1024,
    }
    other_base = f"/api/v1/tenants/{second}/provider-configurations"
    other_created = client.post(
        other_base, headers=outsider, json={**payload, "name": "Other tenant"}
    )
    assert other_created.status_code == 201, other_created.text
    other_id = UUID(other_created.json()["id"])
    assert client.post(base, headers=viewer, json=payload).status_code == 403
    assert client.get(base, headers=viewer).status_code == 403
    assert client.get(base, headers=outsider).status_code == 404
    assert (
        client.post(
            base, headers=owner, json={**payload, "tenant_id": second}
        ).status_code
        == 422
    )
    assert (
        client.post(
            base, headers=owner, json={**payload, "provider": "unknown"}
        ).status_code
        == 422
    )
    invalid_secret = client.post(base, headers=owner, json={**payload, "api_key": " "})
    assert invalid_secret.status_code == 422
    assert "api_key" not in invalid_secret.text
    created = client.post(base, headers=owner, json=payload)
    assert created.status_code == 201, created.text
    item = created.json()
    assert item["provider"] == "google"
    assert item["model"] == "gemini-3.1-flash-lite"
    assert item["has_credentials"] is True
    assert "secret-a" not in created.text
    assert "encrypted_credentials" not in created.text
    path = f"{base}/{item['id']}"
    assert client.post(base, headers=owner, json=payload).status_code == 409
    assert (
        client.post(base, headers=owner, json={**payload, "name": "Second"}).status_code
        == 201
    )
    assert len(client.get(base, headers=owner, params={"limit": 1}).json()) == 1
    assert client.get(path, headers=outsider).status_code == 404
    assert (
        client.get(
            f"/api/v1/tenants/{second}/provider-configurations/{item['id']}",
            headers=outsider,
        ).status_code
        == 404
    )
    assert patch(client, path, outsider, {"name": "bad"}).status_code == 404
    assert delete(client, path, outsider).status_code == 404
    assert patch(client, path, owner, {"provider": "openai"}).status_code == 422
    assert patch(client, path, owner, {"api_key": None}).status_code == 422
    assert patch(client, path, owner, {"temperature": True}).status_code == 422
    assert patch(client, path, owner, {"max_output_tokens": 0}).status_code == 422
    assert patch(client, path, owner, {"timeout_seconds": 0}).status_code == 422
    assert (
        client.post(
            base,
            headers=owner,
            json={**payload, "name": "Anthropic", "provider": "anthropic"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            base,
            headers=owner,
            json={
                **payload,
                "name": "Anthropic missing",
                "provider": "anthropic",
                "max_output_tokens": None,
            },
        ).status_code
        == 422
    )

    with sessions() as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(first))
        configuration = session.scalar(
            select(ProviderConfiguration).where(
                ProviderConfiguration.id == UUID(item["id"])
            )
        )
        assert b"secret-a" not in configuration.encrypted_credentials
        assert configuration.settings == {}
        assert configuration.get_credentials(client.app.state.settings) == "secret-a"
        original_ciphertext = configuration.encrypted_credentials

    rotated = patch(client, path, owner, {"api_key": "secret-b", "is_active": False})
    assert rotated.status_code == 200, rotated.text
    assert "secret-b" not in rotated.text
    with sessions() as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(first))
        configuration = session.get(ProviderConfiguration, UUID(item["id"]))
        assert configuration.encrypted_credentials != original_ciphertext
        assert configuration.get_credentials(client.app.state.settings) == "secret-b"
        with pytest.raises(ApplicationError) as denied:
            resolve_provider_configuration(
                session,
                user_id=owner_id,
                tenant_id=UUID(first),
                configuration_id=configuration.id,
                settings=client.app.state.settings,
            )
        assert denied.value.code == "provider_configuration_inactive"
        assert (
            session.scalar(
                select(ProviderConfiguration).where(
                    ProviderConfiguration.id == other_id
                )
            )
            is None
        )
    assert patch(client, path, owner, {"is_active": True}).status_code == 200
    client.app.state.settings.provider_credential_encryption_key = None
    failed_rotation = patch(
        client, path, owner, {"api_key": "secret-c", "name": "Changed"}
    )
    assert failed_rotation.status_code == 500
    client.app.state.settings.provider_credential_encryption_key = SecretStr(key)
    with sessions() as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(first))
        resolved = resolve_provider_configuration(
            session,
            user_id=owner_id,
            tenant_id=UUID(first),
            configuration_id=UUID(item["id"]),
            settings=client.app.state.settings,
        )
        assert resolved.provider == "google"
        assert resolved.model == "gemini-3.1-flash-lite"
        assert resolved.max_output_tokens == 1024
        assert resolved.credentials.get_secret_value() == "secret-b"
        with pytest.raises(ApplicationError) as forbidden:
            resolve_provider_configuration(
                session,
                user_id=viewer_id,
                tenant_id=UUID(first),
                configuration_id=UUID(item["id"]),
                settings=client.app.state.settings,
            )
        assert forbidden.value.status_code == 403
        configuration = session.get(ProviderConfiguration, UUID(item["id"]))
        assert configuration.name == "Gemini Testing"
        with pytest.raises(ApplicationError) as inaccessible:
            resolve_provider_configuration(
                session,
                user_id=owner_id,
                tenant_id=UUID(second),
                configuration_id=UUID(item["id"]),
                settings=client.app.state.settings,
            )
        assert inaccessible.value.status_code == 404
        events = list(
            session.scalars(
                select(AuditLog).where(AuditLog.resource_id == UUID(item["id"]))
            )
        )
        assert any(
            event.action == "provider_configuration.credential_replace"
            for event in events
        )
        assert any(
            event.event_metadata.get("changed_fields") == ["api_key", "is_active"]
            for event in events
        )
        assert "secret-a" not in repr([event.event_metadata for event in events])
        assert "secret-b" not in repr([event.event_metadata for event in events])
    with sessions() as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(first))
        dataset = Dataset(tenant_id=UUID(first), name="Reference")
        session.add(dataset)
        session.flush()
        experiment = Experiment(
            tenant_id=UUID(first), dataset_id=dataset.id, name="Reference"
        )
        session.add(experiment)
        session.flush()
        selection = ExperimentModel(
            tenant_id=UUID(first),
            experiment_id=experiment.id,
            provider_configuration_id=UUID(item["id"]),
            model_name="experiment-specific-model",
        )
        session.add(selection)
        session.commit()
    assert delete(client, path, owner).status_code == 409
    with sessions() as session:
        set_identity(session, owner_id)
        set_tenant(session, UUID(first))
        selection = session.scalar(
            select(ExperimentModel).where(
                ExperimentModel.provider_configuration_id == UUID(item["id"])
            )
        )
        session.delete(selection)
        session.commit()
    assert delete(client, path, owner).status_code == 204
    assert client.get(path, headers=owner).status_code == 404
