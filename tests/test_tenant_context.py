"""Tenant context query and HTTP isolation contracts."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.db.models import Membership, Tenant, User
from app.tenancy.access import TenantContext, tenant_scoped
from tests.test_tenant_api import tenant_db  # noqa: F401

BASE = "/api/v1/tenants"


def patch(client, url, headers, payload):
    return asyncio.run(client._request("PATCH", url, headers=headers, json=payload))


def test_tenant_scoped_query_uses_validated_context():
    tenant_id = uuid4()
    context = TenantContext(Tenant(id=tenant_id, name="A", slug="a"), "owner")
    query = tenant_scoped(select(Membership), Membership, context)
    assert context.tenant_id == tenant_id
    assert "memberships.tenant_id =" in str(query)
    with pytest.raises(TypeError, match="not tenant-owned"):
        tenant_scoped(select(User), User, context)


def test_tenant_context_isolation(client, tenant_db):  # noqa: F811
    _, _, prefix, account = tenant_db
    _, owner = account()
    member_id, member = account()
    _, outsider = account()

    def create(suffix):
        response = client.post(
            BASE, headers=owner, json={"name": "Context", "slug": prefix + suffix}
        )
        assert response.status_code == 201, response.text
        return f"{BASE}/{response.json()['id']}"

    first, second = create("-a"), create("-b")
    first_members = first + "/memberships"
    second_members = second + "/memberships"
    added = client.post(
        first_members,
        headers=owner,
        json={"user_id": str(member_id), "role": "viewer"},
    )
    assert added.status_code == 201, added.text
    member_row = added.json()
    assert member_row["tenant_id"] == first.rsplit("/", 1)[1]
    assert client.get(first, headers=member).status_code == 200
    assert client.get(second, headers=member).status_code == 404
    assert client.get(first_members, headers=member).status_code == 403
    assert client.get(first_members, headers=outsider).status_code == 404
    assert client.get(first_members).status_code == 401
    assert client.get(f"{BASE}/invalid/memberships", headers=owner).status_code == 422

    foreign = f"{second_members}/{member_row['id']}"
    response = patch(client, foreign, owner, {"role": "admin"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "membership_not_found"
    assert client.get(second_members, headers=owner).json() != [member_row]
    assert client.get(f"{second}/users/{member_id}", headers=owner).status_code == 404
    assert client.get(f"{first}/users/{member_id}", headers=owner).status_code == 200
    assert patch(client, first, member, {"name": "Denied"}).status_code == 403
    assert patch(client, second, member, {"name": "Denied"}).status_code == 404
    assert client.post(
        second_members,
        headers=member,
        json={"user_id": str(member_id), "role": "admin"},
    ).status_code == 404
    assert UUID(member_row["tenant_id"]) != UUID(second.rsplit("/", 1)[1])
