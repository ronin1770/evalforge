"""Tenant HTTP contract and PostgreSQL transaction tests."""

import asyncio
import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, event, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import create_access_token
from app.db.models import Membership, Role, Tenant, User
from app.db.session import create_database_engine, get_async_db_session

PATH = "/api/v1/tenants"


def test_tenant_openapi(client):
    paths = client.get("/openapi.json").json()["paths"]
    for suffix, methods in (
        ("", {"get", "post"}),
        ("/{tenant_id}", {"get", "patch"}),
        ("/{tenant_id}/deactivate", {"post"}),
        ("/{tenant_id}/reactivate", {"post"}),
    ):
        assert methods <= paths[PATH + suffix].keys()
    assert client.get(PATH).status_code == 401


@pytest.fixture
def tenant_db(client):
    runtime_url = os.getenv("TENANT_TEST_DATABASE_URL")
    admin_url = os.getenv("TENANT_TEST_ADMIN_DATABASE_URL")
    if not runtime_url or not admin_url:
        pytest.skip(
            "Requires a migrated disposable PostgreSQL database and runtime login"
        )

    admin_engine = create_database_engine(admin_url)
    runtime_engine = create_database_engine(runtime_url)
    runtime_sessions = sessionmaker(runtime_engine, expire_on_commit=False)
    prefix = f"test-{uuid4().hex}"
    user_ids = []

    async def override_session():
        with runtime_sessions() as session:
            yield session

    def user(*, active=True):
        with Session(admin_engine) as session:
            account = User(
                email=f"{uuid4().hex}@example.test",
                password_hash="unused",
                is_active=active,
            )
            session.add(account)
            session.flush()
            user_id = account.id
            session.commit()
        user_ids.append(user_id)
        token, _ = create_access_token(user_id, client.app.state.settings)
        return user_id, {"Authorization": f"Bearer {token}"}

    client.app.dependency_overrides[get_async_db_session] = override_session
    try:
        yield admin_engine, runtime_sessions, prefix, user
    finally:
        client.app.dependency_overrides.pop(get_async_db_session)
        with Session(admin_engine) as session:
            session.execute(delete(Tenant).where(Tenant.slug.startswith(prefix)))
            session.execute(delete(User).where(User.id.in_(user_ids)))
            session.commit()
        runtime_engine.dispose()
        admin_engine.dispose()


def test_membership_permissions_and_lifecycle(client, tenant_db):
    engine, _, prefix, user = tenant_db
    owner_id, owner = user()
    admin_id, admin = user()
    viewer_id, viewer = user()
    evaluator_id, evaluator = user()
    suspended_id, suspended = user()
    _, outsider = user()
    _, inactive = user(active=False)

    def create(headers, suffix):
        return client.post(
            PATH,
            headers=headers,
            json={"name": "  Research  ", "slug": prefix + suffix},
        )

    assert create(inactive, "-inactive").status_code == 401
    for overrides in (
        {"name": "a" * 151},
        {"slug": "invalid--slug"},
        {"slug": "résumé"},
        {"description": "a" * 2001},
        {"owner_id": str(owner_id)},
    ):
        payload = {"name": "Research", "slug": prefix, **overrides}
        assert client.post(PATH, headers=owner, json=payload).status_code == 422
    assert client.get(f"{PATH}/invalid", headers=owner).status_code == 422
    assert client.get(f"{PATH}/{uuid4()}", headers=owner).status_code == 404
    created = create(owner, "-A")
    assert created.status_code == 201, created.text
    tenant = created.json()
    assert tenant["name"] == "Research"
    assert tenant["slug"] == prefix + "-a"
    assert tenant["is_active"] is True
    path = f"{PATH}/{tenant['id']}"
    tenant_id = UUID(tenant["id"])

    with Session(engine) as session:
        roles = dict(session.execute(select(Role.name, Role.id)).all())
        membership = session.scalars(
            select(Membership).where(Membership.tenant_id == tenant_id)
        ).one()
        assert (membership.user_id, membership.role_id, membership.status) == (
            owner_id,
            roles["owner"],
            "active",
        )
        session.add_all(
            Membership(
                tenant_id=tenant_id, user_id=user_id, role_id=roles[role], status=state
            )
            for user_id, role, state in (
                (admin_id, "admin", "active"),
                (viewer_id, "viewer", "active"),
                (evaluator_id, "evaluator", "active"),
                (suspended_id, "viewer", "suspended"),
            )
        )
        session.commit()

    second = create(owner, "-b").json()
    unrelated = create(outsider, "-unrelated").json()
    assert client.get(f"{PATH}?limit=1", headers=owner).json() == [tenant]
    assert client.get(f"{PATH}?limit=1&offset=1", headers=owner).json() == [second]
    assert client.get(PATH, headers=suspended).json() == []
    assert client.get(PATH, headers=outsider).json() == [unrelated]

    def patch(headers, payload):
        return asyncio.run(
            client._request("PATCH", path, headers=headers, json=payload)
        )

    for headers in (outsider, suspended):
        assert client.get(path, headers=headers).status_code == 404
        assert patch(headers, {"name": "No"}).status_code == 404
        for action in ("deactivate", "reactivate"):
            assert client.post(f"{path}/{action}", headers=headers).status_code == 404
    for headers in (viewer, evaluator):
        assert client.get(path, headers=headers).status_code == 200
        assert patch(headers, {"name": "No"}).status_code == 403
    for payload in (
        {"slug": "other"},
        {"is_active": False},
        {"name": None},
        {"name": " "},
    ):
        assert patch(owner, payload).status_code == 422
    assert patch(admin, {"description": "Updated"}).json()["description"] == "Updated"
    assert (
        patch(owner, {"name": "Renamed", "description": None}).json()["description"]
        is None
    )
    current = client.get(path, headers=owner).json()
    assert patch(owner, {"name": "Renamed"}).json() == current
    assert client.post(f"{path}/deactivate", headers=admin).status_code == 403

    inactive_tenant = client.post(f"{path}/deactivate", headers=owner).json()
    assert inactive_tenant["is_active"] is False
    assert inactive_tenant["deactivated_at"] == inactive_tenant["updated_at"]
    assert client.post(f"{path}/deactivate", headers=owner).json() == inactive_tenant
    assert client.get(path, headers=owner).json() == inactive_tenant
    assert client.get(PATH, headers=owner).json() == [inactive_tenant, second]
    for headers in (admin, viewer, evaluator):
        assert client.get(PATH, headers=headers).json() == []
        assert client.get(path, headers=headers).status_code == 404
        assert client.post(f"{path}/reactivate", headers=headers).status_code == 404
    assert patch(owner, {"name": "No"}).status_code == 404
    assert create(outsider, "-a").status_code == 409

    reactivated = client.post(f"{path}/reactivate", headers=owner).json()
    assert reactivated["is_active"] is True
    assert reactivated["deactivated_at"] is None
    assert client.post(f"{path}/reactivate", headers=owner).json() == reactivated
    assert client.get(path, headers=viewer).json() == reactivated


def test_creation_rolls_back_if_owner_membership_fails(client, tenant_db):
    engine, runtime_sessions, prefix, user = tenant_db
    _, headers = user()

    @event.listens_for(runtime_sessions, "before_flush")
    def break_membership_fk(session, _context, _instances):
        for item in session.new:
            if isinstance(item, Membership):
                item.user_id = uuid4()

    response = client.post(
        PATH, headers=headers, json={"name": "Failed", "slug": prefix}
    )
    assert response.status_code == 500
    with Session(engine) as session:
        assert session.scalar(select(Tenant).where(Tenant.slug == prefix)) is None


def test_concurrent_normalized_slug_conflict(client, tenant_db):
    engine, _, prefix, user = tenant_db
    _, headers = user()

    async def create_both():
        return await asyncio.gather(
            client._request(
                "POST", PATH, headers=headers, json={"name": "A", "slug": prefix}
            ),
            client._request(
                "POST",
                PATH,
                headers=headers,
                json={"name": "B", "slug": prefix.upper()},
            ),
        )

    responses = asyncio.run(create_both())
    assert sorted(response.status_code for response in responses) == [201, 409]
    conflict = next(response for response in responses if response.status_code == 409)
    assert conflict.json()["error"]["code"] == "tenant_slug_conflict"
    with Session(engine) as session:
        tenant = session.scalars(select(Tenant).where(Tenant.slug == prefix)).one()
        assert len(tenant.memberships) == 1


def test_tenant_membership_management(client, tenant_db):
    _, _, prefix, user = tenant_db
    first_id, owner = user()
    admin_id, admin = user()
    member_id, member = user()

    def create_tenant(suffix):
        response = client.post(
            PATH, headers=owner, json={"name": "Research", "slug": prefix + suffix}
        )
        assert response.status_code == 201, response.text
        return f"{PATH}/{response.json()['id']}/memberships"

    first = create_tenant("-first")
    second = create_tenant("-second")

    def add(path, headers, user_id, role):
        return client.post(
            path, headers=headers, json={"user_id": str(user_id), "role": role}
        )

    def patch(path, headers, **changes):
        return asyncio.run(
            client._request("PATCH", path, headers=headers, json=changes)
        )

    admin_membership = add(first, owner, admin_id, "admin")
    assert admin_membership.status_code == 201, admin_membership.text
    assert add(first, admin, member_id, "owner").status_code == 403
    created = add(first, admin, member_id, "viewer")
    assert created.status_code == 201, created.text
    assert created.json()["role"] == "viewer"
    assert created.json()["status"] == "active"
    assert add(first, admin, member_id, "evaluator").status_code == 409
    assert add(second, owner, member_id, "evaluator").json()["role"] == "evaluator"
    assert client.get(first, headers=member).status_code == 403
    assert client.get(second, headers=admin).status_code == 404

    roster = client.get(first, headers=admin).json()
    first_owner = next(row for row in roster if row["user_id"] == str(first_id))
    owner_path = f"{first}/{first_owner['id']}"
    member_path = f"{first}/{created.json()['id']}"
    assert patch(owner_path, admin, status="suspended").status_code == 403
    assert patch(member_path, admin, role="owner").status_code == 403
    assert (
        patch(owner_path, owner, status="suspended").json()["error"]["code"]
        == "last_active_owner"
    )
    assert (
        patch(f"{second}/{created.json()['id']}", owner, role="admin").status_code
        == 404
    )

    assert patch(member_path, admin, status="suspended").json()["status"] == "suspended"
    restored = patch(member_path, owner, role="owner", status="active")
    assert restored.status_code == 200, restored.text
    assert restored.json()["role"] == "owner"

    async def demote_owners():
        return await asyncio.gather(
            client._request(
                "PATCH", owner_path, headers=owner, json={"role": "viewer"}
            ),
            client._request(
                "PATCH", member_path, headers=member, json={"role": "viewer"}
            ),
        )

    responses = asyncio.run(demote_owners())
    assert sorted(response.status_code for response in responses) == [200, 409]
    assert (
        next(r for r in responses if r.status_code == 409).json()["error"]["code"]
        == "last_active_owner"
    )


def test_rbac_changes_apply_to_existing_token(client, tenant_db):
    _, _, prefix, user = tenant_db
    _, owner = user()
    member_id, member = user()

    def create(suffix):
        response = client.post(
            PATH, headers=owner, json={"name": "RBAC", "slug": prefix + suffix}
        )
        assert response.status_code == 201, response.text
        return f"{PATH}/{response.json()['id']}"

    first, second = create("-one"), create("-two")
    for tenant, role in ((first, "viewer"), (second, "admin")):
        response = client.post(
            f"{tenant}/memberships",
            headers=owner,
            json={"user_id": str(member_id), "role": role},
        )
        assert response.status_code == 201, response.text
        if tenant == first:
            membership_id = response.json()["id"]

    membership = f"{first}/memberships/{membership_id}"

    def patch(url, headers, **changes):
        return asyncio.run(client._request("PATCH", url, headers=headers, json=changes))

    assert client.get(f"{first}/memberships").status_code == 401
    assert client.get(first, headers=member).status_code == 200
    assert patch(membership, member, role="admin").status_code == 403
    assert patch(first, member, name="Denied").status_code == 403
    assert patch(second, member, name="Allowed").status_code == 200
    assert client.get(f"{first}/users", headers=member).status_code == 403
    assert client.get(f"{second}/users", headers=member).status_code == 200

    assert patch(membership, owner, role="admin").status_code == 200
    assert client.get(f"{first}/users", headers=member).status_code == 200
    assert client.get(f"{first}/memberships", headers=member).status_code == 200
    assert patch(membership, member, role="owner").status_code == 403

    assert patch(membership, owner, role="evaluator").status_code == 200
    assert client.get(first, headers=member).status_code == 200
    assert client.get(f"{first}/memberships", headers=member).status_code == 403

    assert patch(membership, owner, status="suspended").status_code == 200
    assert client.get(first, headers=member).status_code == 404
    assert client.get(f"{first}/users", headers=member).status_code == 404
    assert client.get(f"{second}/users", headers=member).status_code == 200
