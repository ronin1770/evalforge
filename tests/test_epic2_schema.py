"""EPIC 2 structural and credential safety contracts."""

from uuid import uuid4

import pytest
from sqlalchemy import ForeignKeyConstraint, UniqueConstraint

from app.db.models import ALL_MODELS
from app.db.models.epic2 import (
    ExperimentRunItem,
    ExperimentRunModel,
    ModelResponse,
    ProviderConfiguration,
)
from app.db.tenant_context import set_identity, set_tenant


def test_every_tenant_owned_epic2_table_has_tenant_id():
    for model in ALL_MODELS[7:]:
        if model.__tablename__ not in {
            "model_providers",
            "password_reset_tokens",
            "web_sessions",
        }:
            assert model.__table__.c.tenant_id.nullable is False


def test_response_keys_bind_tenant_and_run():
    table = ModelResponse.__table__
    foreign_keys = [
        tuple(column.name for column in constraint.columns)
        for constraint in table.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    ]
    assert ("tenant_id", "experiment_run_id", "experiment_run_item_id") in foreign_keys
    assert ("tenant_id", "experiment_run_id", "experiment_run_model_id") in foreign_keys
    assert any(
        tuple(column.name for column in constraint.columns)
        == (
            "tenant_id",
            "experiment_run_id",
            "experiment_run_item_id",
            "experiment_run_model_id",
        )
        for constraint in table.constraints
        if isinstance(constraint, UniqueConstraint)
    )
    assert ExperimentRunItem.__table__.c.prompt.nullable is False
    assert ExperimentRunModel.__table__.c.parameters.nullable is False
    assert ProviderConfiguration.__table__.c.encrypted_credentials.nullable is True
    assert ProviderConfiguration.__table__.c.credential_source.nullable is False


class ContextSession:
    def __init__(self):
        self.info = {}
        self.calls = []

    def execute(self, statement, parameters):
        self.calls.append((str(statement), parameters))


def test_context_is_set_transaction_locally():
    session = ContextSession()
    user_id, tenant_id = uuid4(), uuid4()
    set_identity(session, user_id)
    set_tenant(session, tenant_id)
    assert session.info == {
        "rls_user_id": str(user_id),
        "rls_tenant_id": str(tenant_id),
    }
    assert all("true)" in statement for statement, _ in session.calls)


def test_credential_encryption_round_trip():
    pytest.importorskip("cryptography")
    from cryptography.fernet import Fernet

    from app.core.config import Settings
    from app.core.provider_credentials import decrypt_credentials, encrypt_credentials

    settings = Settings(
        jwt_signing_key="test-key-material-that-is-at-least-32-bytes",
        provider_credential_encryption_key=Fernet.generate_key().decode(),
    )
    config = ProviderConfiguration(name="Test", provider_id=uuid4(), tenant_id=uuid4())
    config.set_credentials("sensitive-key", settings)
    ciphertext = config.encrypted_credentials
    assert config.get_credentials(settings) == "sensitive-key"
    assert decrypt_credentials(ciphertext, settings) == "sensitive-key"
    ciphertext = encrypt_credentials("sensitive-key", settings)
    assert b"sensitive-key" not in ciphertext
    assert decrypt_credentials(ciphertext, settings) == "sensitive-key"
    with pytest.raises(ValueError, match="could not be decrypted"):
        decrypt_credentials(ciphertext[:-1] + b"x", settings)
