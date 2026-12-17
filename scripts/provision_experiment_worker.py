"""Provision an inactive, tenant-specific worker identity with migrator access.

Usage: python -m scripts.provision_experiment_worker TENANT_UUID
"""

import argparse
import secrets
from uuid import UUID

from sqlalchemy import create_engine, text

from app.core.config import get_settings
from app.core.security import hash_password


def provision(tenant_id: UUID) -> None:
    engine = create_engine(get_settings().migration_database_url)
    email = f"evalforge-worker+{tenant_id}@internal.invalid"
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE evalforge_owner"))
        connection.execute(
            text("""
            INSERT INTO evalforge.users (email, display_name, password_hash, is_active)
            VALUES (:email, 'Experiment worker', :password_hash, false)
            ON CONFLICT DO NOTHING
        """),
            {"email": email, "password_hash": hash_password(secrets.token_urlsafe(48))},
        )
        user_id = connection.scalar(
            text(
                "SELECT id FROM evalforge.users "
                "WHERE email = :email AND is_active = false"
            ),
            {"email": email},
        )
        if user_id is None:
            raise RuntimeError("Worker email is already in use by an active account")
        role_id = connection.scalar(
            text("SELECT id FROM evalforge.roles WHERE name = 'viewer'")
        )
        if role_id is None:
            raise RuntimeError("Viewer role is missing")
        connection.execute(
            text("""
            INSERT INTO evalforge.memberships (tenant_id, user_id, role_id, status)
            VALUES (:tenant, :user, :role, 'active')
            ON CONFLICT (user_id, tenant_id) DO UPDATE SET status = 'active'
        """),
            {"tenant": tenant_id, "user": user_id, "role": role_id},
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tenant_id", type=UUID)
    args = parser.parse_args()
    provision(args.tenant_id)


if __name__ == "__main__":
    main()
