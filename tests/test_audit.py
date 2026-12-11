"""Audit event safety and transaction contracts."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.audit import audited_write, record_event, tenant_events
from app.db.models import AuditLog, Tenant
from app.tenancy.access import TenantContext
from tests.test_tenant_api import tenant_db  # noqa: F401


class FakeSession:
    def __init__(self):
        self.added = []
        self.rollbacks = 0

    def add(self, value):
        self.added.append(value)

    def rollback(self):
        self.rollbacks += 1


def test_event_metadata_is_allowlisted():
    session = FakeSession()
    with pytest.raises(ValueError):
        record_event(
            session,
            action="auth.login",
            resource_type="user",
            status="failure",
            metadata={"password": "secret"},
        )
    assert session.added == []
    event = record_event(
        session,
        action="auth.login",
        resource_type="user",
        status="failure",
        metadata={"reason": "invalid_credentials"},
    )
    assert event.event_metadata == {"reason": "invalid_credentials"}
    assert event.tenant_id is None


def test_failed_write_rolls_back_before_independent_audit(monkeypatch):
    session = FakeSession()
    observed = []
    monkeypatch.setattr(
        "app.audit.record_outcome",
        lambda _session, **event: observed.append((session.rollbacks, event)),
    )

    def fail():
        record_event(
            session, action="tenant.update", resource_type="tenant", status="success"
        )
        raise ValueError("write failed")

    with pytest.raises(ValueError):
        audited_write(
            session,
            fail,
            action="tenant.update",
            resource_type="tenant",
            tenant_id=None,
            user_id=None,
        )
    assert observed[0][0] == 1
    assert observed[0][1]["status"] == "failure"


def test_tenant_audit_query_excludes_global_and_other_tenants():
    tenant_id = uuid4()
    context = TenantContext(Tenant(id=tenant_id, name="A", slug="a"), "owner")
    query = tenant_events(context)
    assert "audit_logs.tenant_id =" in str(query)
    assert query.compare(select(AuditLog).where(AuditLog.tenant_id == tenant_id))
    with pytest.raises(TypeError):
        tenant_events(tenant_id)


def test_audit_events_and_tenant_isolation(client, tenant_db):  # noqa: F811
    from sqlalchemy.orm import Session

    from tests.test_tenant_api import PATH

    engine, _, prefix, account = tenant_db
    owner_id, owner = account()
    _, outsider = account()
    first = client.post(
        PATH, headers=owner, json={"name": "First", "slug": prefix + "-first"}
    ).json()
    second = client.post(
        PATH, headers=owner, json={"name": "Second", "slug": prefix + "-second"}
    ).json()
    assert client.get(f"{PATH}/{first['id']}", headers=outsider).status_code == 404

    with Session(engine) as session:
        first_context = TenantContext(
            Tenant(id=UUID(first["id"]), name="First", slug=first["slug"]), "owner"
        )
        events = list(session.scalars(tenant_events(first_context)))
        assert [(event.action, event.status) for event in events] == [
            ("tenant.create", "success")
        ]
        assert events[0].user_id == owner_id
        assert all(event.tenant_id != UUID(second["id"]) for event in events)
        denied = list(
            session.scalars(
                select(AuditLog).where(AuditLog.action == "access.tenant:read")
            )
        )
        assert any(
            event.status == "denied"
            and event.tenant_id is None
            and event.user_id is not None
            for event in denied
        )
