"""Public auth requests against the runtime role after RLS is enabled."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.db.session import create_database_engine, get_async_db_session


def test_register_and_login_with_runtime_rls(client):
    runtime_url = os.getenv("TENANT_TEST_DATABASE_URL")
    admin_url = os.getenv("TENANT_TEST_ADMIN_DATABASE_URL")
    if not runtime_url or not admin_url:
        pytest.skip("Requires a migrated disposable PostgreSQL database")

    runtime_engine = create_database_engine(runtime_url)
    admin_engine = create_database_engine(admin_url)
    sessions = sessionmaker(runtime_engine, expire_on_commit=False)
    email = f"auth-rls-{uuid4().hex}@example.test"

    async def override_session():
        with sessions() as session:
            yield session

    client.app.dependency_overrides[get_async_db_session] = override_session
    try:
        registered = client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "TestPassword123!"},
        )
        assert registered.status_code == 201, registered.text
        logged_in = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "TestPassword123!"},
        )
        assert logged_in.status_code == 200, logged_in.text
        token = logged_in.json()["access_token"]
        assert (
            client.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
            ).status_code
            == 200
        )
    finally:
        client.app.dependency_overrides.pop(get_async_db_session, None)
        with admin_engine.begin() as connection:
            connection.execute(
                text("DELETE FROM evalforge.users WHERE email = :email"),
                {"email": email},
            )
        runtime_engine.dispose()
        admin_engine.dispose()
