"""Focused server-managed credential checks."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from app.core.config import Settings
from app.core.environment_providers import environment_key, environment_model
from app.core.exceptions import ApplicationError
from app.experiment_worker import EnvironmentSettingUnavailable, Worker
from app.tenancy.provider_configurations import (
    delete_configuration,
    update_configuration,
)
from tests.test_tenant_api import tenant_db as environment_db_fixture  # noqa: F401


def settings(**overrides):
    return Settings(
        jwt_signing_key="test-key-material-that-is-at-least-32-bytes",
        _env_file=None,
        **overrides,
    )


def test_provider_environment_settings_are_separate_and_redacted():
    configured = settings(
        gemini_api_key="google-secret",
        gemini_model="gemini-test",
        anthropic_api_key="anthropic-secret",
        anthropic_model="claude-test",
        openai_api_key="openai-secret",
        openai_model="openai-test",
    )
    assert environment_key(configured, "google") == "google-secret"
    assert environment_key(configured, "anthropic") == "anthropic-secret"
    assert environment_key(configured, "openai") == "openai-secret"
    assert environment_model(configured, "google") == "gemini-test"
    assert "google-secret" not in repr(configured)


def test_missing_settings_report_only_provider_and_variable():
    configured = settings(gemini_api_key="  ")
    with pytest.raises(ApplicationError) as missing_key:
        environment_key(configured, "google")
    assert "google" in str(missing_key.value).lower()
    assert "GEMINI_API_KEY" in str(missing_key.value)
    with pytest.raises(ApplicationError) as missing_model:
        environment_model(configured, "google")
    assert "GEMINI_MODEL" in str(missing_model.value)


def test_tenant_cannot_modify_operator_configuration(monkeypatch):
    from app.tenancy import provider_configurations as service

    record = SimpleNamespace(credential_source="environment")
    monkeypatch.setattr(service, "get_configuration", lambda *args, **kwargs: record)
    with pytest.raises(ApplicationError) as updated:
        update_configuration(
            None, None, uuid4(), uuid4(), {"model": "other"}, settings()
        )
    assert updated.value.code == "provider_configuration_operator_managed"
    with pytest.raises(ApplicationError) as deleted:
        delete_configuration(None, None, uuid4(), uuid4())
    assert deleted.value.code == "provider_configuration_operator_managed"


def test_worker_resolves_environment_without_stored_credentials():
    record = SimpleNamespace(
        credential_source="environment",
        provider_id=uuid4(),
        get_credentials=lambda _settings: (_ for _ in ()).throw(
            AssertionError("stored key used")
        ),
    )

    @contextmanager
    def session(_tenant):
        class FakeSession:
            calls = 0

            def scalar(self, _query):
                self.calls += 1
                return record if self.calls == 1 else "Google"

        yield FakeSession()

    worker = Worker.__new__(Worker)
    worker.settings = settings(gemini_api_key="rotated", gemini_model="model")
    worker._session = session
    assert worker._credential(uuid4(), uuid4()) == "rotated"
    worker.settings = settings(gemini_model="model", gemini_api_key="")
    with pytest.raises(EnvironmentSettingUnavailable) as missing:
        worker._credential(uuid4(), uuid4())
    assert "GEMINI_API_KEY" in missing.value.message
    assert "rotated" not in missing.value.message


def test_provisioning_is_idempotent_and_leaves_stored_configurations(monkeypatch):
    from app.db.models import ProviderConfiguration
    from app.tenancy import environment_provider_provisioning as service
    from scripts import provision_environment_provider as cli

    tenant_id, provider_id = uuid4(), uuid4()
    catalog = SimpleNamespace(id=provider_id, name="OpenAI")
    stored = SimpleNamespace(
        id=uuid4(), credential_source="stored", model="stored-model"
    )
    environment = []
    audits = []

    class FakeSession:
        def __init__(self, _engine):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def execute(self, *_args, **_kwargs):
            pass

        def get(self, _model, _id):
            return SimpleNamespace(id=tenant_id)

        def scalar(self, query):
            sql = str(query)
            if "model_providers" in sql:
                return catalog
            if "credential_source" in sql:
                return environment[0] if environment else None
            return None

        def add(self, record):
            if isinstance(record, ProviderConfiguration):
                environment.append(record)

        def flush(self):
            environment[0].id = uuid4()

        def commit(self):
            pass

    monkeypatch.setattr(service, "create_engine", lambda _url, **_kw: object())
    monkeypatch.setattr(service, "Session", FakeSession)
    monkeypatch.setattr(
        service, "record_event", lambda _session, **event: audits.append(event)
    )
    first = cli.provision(
        tenant_id,
        "openai",
        settings=settings(
            openai_api_key="first-key",
            openai_model="first-model",
        ),
    )
    second = cli.provision(
        tenant_id,
        "openai",
        settings=settings(
            openai_api_key="second-key",
            openai_model="second-model",
        ),
    )
    assert first == second
    assert len(environment) == 1
    assert environment[0].credential_source == "environment"
    assert environment[0].encrypted_credentials is None
    assert environment[0].model == "second-model"
    assert stored.model == "stored-model"
    assert len(audits) == 2


def test_experiment_selection_requires_environment_settings(monkeypatch):
    from app.tenancy import experiments as service

    config = SimpleNamespace(
        id=uuid4(),
        is_active=True,
        model="existing-model",
        settings={},
        provider_id=uuid4(),
        credential_source="environment",
        max_output_tokens=None,
        temperature=None,
    )
    monkeypatch.setattr(service, "get_configuration", lambda *args, **kwargs: config)
    session = SimpleNamespace(scalar=lambda _query: "OpenAI")
    with pytest.raises(ApplicationError) as missing:
        service._configurations(
            session,
            None,
            [config.id],
            settings(
                openai_api_key="key",
                openai_model="",
            ),
        )
    assert "OPENAI_MODEL" in missing.value.message


def test_worker_keeps_stored_credential_source():
    record = SimpleNamespace(
        credential_source="stored",
        get_credentials=lambda _settings: "stored-key",
    )

    @contextmanager
    def session(_tenant):
        yield SimpleNamespace(scalar=lambda _query: record)

    worker = Worker.__new__(Worker)
    worker.settings = settings()
    worker._session = session
    assert worker._credential(uuid4(), uuid4()) == "stored-key"


def test_reconciliation_skips_ineligible_and_retries_failed_tenants(monkeypatch):
    from app.tenancy import environment_provider_provisioning as service

    eligible, failing = uuid4(), uuid4()
    attempts = []
    audits = []

    class FakeSession:
        def __init__(self, _engine):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def execute(self, *_args, **_kwargs):
            pass

        def scalars(self, _query):
            return [eligible, failing]

    def attempt(tenant_id, *, settings):
        attempts.append(tenant_id)
        if tenant_id == failing and attempts.count(failing) == 1:
            raise RuntimeError("transient")
        return True

    monkeypatch.setattr(service, "create_engine", lambda _url, **_kw: object())
    monkeypatch.setattr(service, "Session", FakeSession)
    monkeypatch.setattr(service, "provision_eligible_tenant", attempt)
    monkeypatch.setattr(
        service,
        "record_provisioning_failure",
        lambda tenant_id, **_kw: audits.append(tenant_id),
    )
    assert service.reconcile(settings=settings()) == (2, 1)
    assert audits == [failing]
    assert service.reconcile(settings=settings()) == (2, 0)
    assert attempts == [eligible, failing, eligible, failing]


def test_eligible_tenant_provisions_only_complete_provider_pairs(monkeypatch):
    from app.tenancy import environment_provider_provisioning as service

    tenant_id = uuid4()
    calls = []

    class FakeSession:
        def __init__(self, _engine):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def execute(self, *_args, **_kwargs):
            pass

        def get(self, *_args):
            return SimpleNamespace(environment_providers_enabled=True)

    monkeypatch.setattr(service, "create_engine", lambda _url, **_kw: object())
    monkeypatch.setattr(service, "Session", FakeSession)
    monkeypatch.setattr(
        service,
        "provision",
        lambda tenant, provider, **_kw: calls.append((tenant, provider)),
    )
    configured = settings(
        openai_api_key="key", openai_model="model", anthropic_api_key="key"
    )
    assert service.provision_eligible_tenant(tenant_id, settings=configured)
    assert calls == [(tenant_id, "openai")]


def test_tenant_creation_commits_before_optional_provisioning(monkeypatch):
    from app.tenancy import service

    events = []

    class FakeSession:
        def scalars(self, _query):
            return SimpleNamespace(one=lambda: uuid4())

        def add(self, record):
            if hasattr(record, "environment_providers_enabled"):
                record.environment_providers_enabled = True

        def flush(self):
            pass

        def commit(self):
            events.append("commit")

    monkeypatch.setattr(service, "set_tenant", lambda *_args: None)
    monkeypatch.setattr(service, "record_event", lambda *_args, **_kw: None)
    monkeypatch.setattr(
        service,
        "provision_eligible_tenant",
        lambda _tenant_id: events.append("provision"),
    )
    tenant = service.create_tenant(
        FakeSession(), uuid4(), name="Team", slug="team", description=None
    )
    assert tenant.environment_providers_enabled is True
    assert events == ["commit", "provision"]


def test_signup_commits_before_optional_provisioning(monkeypatch):
    from app.auth import signup as signup_module

    events = []

    class FakeSession:
        def add(self, record):
            if hasattr(record, "environment_providers_enabled"):
                record.environment_providers_enabled = True

        def flush(self):
            pass

        def scalars(self, _query):
            return SimpleNamespace(one=lambda: uuid4())

        @contextmanager
        def begin_nested(self):
            yield

        def commit(self):
            events.append("commit")

    monkeypatch.setattr(signup_module, "set_identity", lambda *_args: None)
    monkeypatch.setattr(signup_module, "set_tenant", lambda *_args: None)
    monkeypatch.setattr(signup_module, "record_event", lambda *_args, **_kw: None)
    monkeypatch.setattr(signup_module, "hash_password", lambda _password: "hash")
    monkeypatch.setattr(
        signup_module,
        "provision_eligible_tenant",
        lambda _tenant_id: events.append("provision"),
    )
    signup_module.signup(
        FakeSession(),
        name="Name",
        email="user@example.test",
        password="password",
        workspace_name="Team",
    )
    assert events == ["commit", "provision"]


def test_onboarding_failure_does_not_undo_committed_tenant(monkeypatch):
    from app.tenancy import service

    events = []

    class FakeSession:
        def scalars(self, _query):
            return SimpleNamespace(one=lambda: uuid4())

        def add(self, record):
            if hasattr(record, "environment_providers_enabled"):
                record.environment_providers_enabled = True

        def flush(self):
            pass

        def commit(self):
            events.append("commit")

    def fail(_tenant_id):
        raise RuntimeError("transient")

    monkeypatch.setattr(service, "set_tenant", lambda *_args: None)
    monkeypatch.setattr(service, "record_event", lambda *_args, **_kw: None)
    monkeypatch.setattr(service, "provision_eligible_tenant", fail)
    monkeypatch.setattr(
        service,
        "record_provisioning_failure",
        lambda _tenant_id: events.append("audit"),
    )
    service.create_tenant(
        FakeSession(), uuid4(), name="Team", slug="team", description=None
    )
    assert events == ["commit", "audit"]


def test_provisioned_configuration_is_tenant_owned_in_postgresql(
    client,
    environment_db_fixture,  # noqa: F811
):
    from pydantic import SecretStr

    from scripts.provision_environment_provider import provision

    admin_engine, _sessions, prefix, user = environment_db_fixture
    _, owner = user()
    first = client.post(
        "/api/v1/tenants",
        headers=owner,
        json={"name": "First", "slug": prefix + "-env-first"},
    ).json()["id"]
    second = client.post(
        "/api/v1/tenants",
        headers=owner,
        json={"name": "Second", "slug": prefix + "-env-second"},
    ).json()["id"]
    server = client.app.state.settings.model_copy(
        update={
            "migration_database_url": str(admin_engine.url),
            "openai_api_key": SecretStr("integration-secret"),
            "openai_model": "integration-model",
        }
    )
    configuration_id = provision(UUID(first), "openai", settings=server)
    assert provision(UUID(first), "openai", settings=server) == configuration_id
    own = client.get(
        f"/api/v1/tenants/{first}/provider-configurations", headers=owner
    ).json()
    assert any(item["id"] == str(configuration_id) for item in own)
    assert "integration-secret" not in str(own)
    other = client.get(
        f"/api/v1/tenants/{second}/provider-configurations", headers=owner
    ).json()
    assert all(item["id"] != str(configuration_id) for item in other)
    hidden = client.get(
        f"/api/v1/tenants/{second}/provider-configurations/{configuration_id}",
        headers=owner,
    )
    assert hidden.status_code == 404


def test_reconciliation_eligibility_concurrency_and_state_in_postgresql(
    client,
    environment_db_fixture,  # noqa: F811
):
    from sqlalchemy import select, text
    from sqlalchemy.orm import Session

    from app.db.models import ProviderConfiguration, Tenant
    from app.tenancy.environment_provider_provisioning import (
        provision_eligible_tenant,
        reconcile,
    )

    admin_engine, _sessions, prefix, user = environment_db_fixture
    _, owner = user()
    enabled = UUID(
        client.post(
            "/api/v1/tenants",
            headers=owner,
            json={"name": "Enabled", "slug": prefix + "-enabled"},
        ).json()["id"]
    )
    disabled = UUID(
        client.post(
            "/api/v1/tenants",
            headers=owner,
            json={"name": "Disabled", "slug": prefix + "-disabled"},
        ).json()["id"]
    )
    server = client.app.state.settings.model_copy(
        update={
            "migration_database_url": str(admin_engine.url),
            "openai_api_key": "integration-key",
            "openai_model": "first-model",
        }
    )
    with Session(admin_engine) as session:
        assert session.get(Tenant, enabled).environment_providers_enabled is False
        assert session.get(Tenant, disabled).environment_providers_enabled is False
        session.execute(text("SET LOCAL ROLE evalforge_owner"))
        session.execute(
            text("SELECT set_config('evalforge.tenant_id', :tenant, true)"),
            {"tenant": str(enabled)},
        )
        session.execute(
            text(
                "UPDATE evalforge.tenants SET environment_providers_enabled = true "
                "WHERE id = :tenant"
            ),
            {"tenant": enabled},
        )
        session.commit()
    assert reconcile(settings=server)[1] == 0
    with Session(admin_engine) as session:
        row = session.scalar(
            select(ProviderConfiguration).where(
                ProviderConfiguration.tenant_id == enabled,
                ProviderConfiguration.credential_source == "environment",
            )
        )
        assert row is not None
        original_id = row.id
        assert row.encrypted_credentials is None
        assert (
            session.scalar(
                select(ProviderConfiguration.id).where(
                    ProviderConfiguration.tenant_id == disabled,
                    ProviderConfiguration.credential_source == "environment",
                )
            )
            is None
        )
        row.is_active = False
        session.commit()
    changed = server.model_copy(update={"openai_model": "second-model"})
    with ThreadPoolExecutor(max_workers=2) as executor:
        assert all(
            executor.map(
                lambda _: provision_eligible_tenant(enabled, settings=changed), range(2)
            )
        )
    with Session(admin_engine) as session:
        rows = list(
            session.scalars(
                select(ProviderConfiguration).where(
                    ProviderConfiguration.tenant_id == enabled,
                    ProviderConfiguration.credential_source == "environment",
                )
            )
        )
        assert len(rows) == 1
        assert rows[0].id == original_id
        assert rows[0].model == "second-model"
        assert rows[0].is_active is False
