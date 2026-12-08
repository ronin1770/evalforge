"""Shared Pytest fixtures."""

import os

import pytest

os.environ.setdefault("JWT_SIGNING_KEY", "test-key-material-that-is-at-least-32-bytes")

from app.core.config import Settings
from app.main import create_app
from tests.client import ASGITestClient


@pytest.fixture
def client() -> ASGITestClient:
    """Return a test client with isolated settings."""
    settings = Settings(environment="testing", debug=False)
    return ASGITestClient(create_app(settings))
