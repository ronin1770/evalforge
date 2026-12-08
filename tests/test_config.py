"""Configuration tests."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_normalize_log_level() -> None:
    settings = Settings(log_level="debug")

    assert settings.log_level == "DEBUG"


def test_settings_reject_invalid_api_prefix() -> None:
    with pytest.raises(ValidationError):
        Settings(api_v1_prefix="api/v1/")


def test_settings_reject_undersized_signing_key() -> None:
    with pytest.raises(ValidationError):
        Settings(jwt_signing_key="too-short")
