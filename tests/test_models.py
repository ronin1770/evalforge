"""Identity and tenancy model metadata tests."""

from sqlalchemy import UniqueConstraint

from app.db.models import ALL_MODELS, AuditLog, AuthRateLimit, Membership, RefreshToken


def test_all_domain_tables_are_registered() -> None:
    table_names = {model.__table__.name for model in ALL_MODELS}

    assert table_names == {
        "audit_logs",
        "auth_rate_limits",
        "memberships",
        "refresh_tokens",
        "password_reset_tokens",
        "web_sessions",
        "roles",
        "tenants",
        "users",
        "datasets",
        "dataset_items",
        "model_providers",
        "provider_configurations",
        "experiments",
        "experiment_models",
        "experiment_runs",
        "experiment_run_items",
        "experiment_run_models",
        "model_responses",
        "rubrics",
        "rubric_versions",
        "evaluation_assignments",
        "evaluation_tasks",
        "evaluation_drafts",
        "evaluation_submissions",
    }
    assert all(model.__table__.schema == "evalforge" for model in ALL_MODELS)


def test_membership_is_unique_per_user_and_tenant() -> None:
    unique_columns = {
        tuple(column.name for column in constraint.columns)
        for constraint in Membership.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    }

    assert ("user_id", "tenant_id") in unique_columns


def test_relationship_foreign_keys_have_expected_delete_behavior() -> None:
    membership_foreign_keys = {
        column.name: next(iter(column.foreign_keys)).ondelete
        for column in Membership.__table__.columns
        if column.foreign_keys
    }
    audit_foreign_keys = {
        column.name: next(iter(column.foreign_keys)).ondelete
        for column in AuditLog.__table__.columns
        if column.foreign_keys
    }

    assert membership_foreign_keys == {
        "user_id": "CASCADE",
        "tenant_id": "CASCADE",
        "role_id": "RESTRICT",
    }
    assert audit_foreign_keys == {}
    assert AuditLog.__table__.c.status.nullable is False


def test_sensitive_and_reserved_columns_are_mapped_safely() -> None:
    assert RefreshToken.__table__.c.token_hash.unique is True
    assert AuditLog.event_metadata.property.columns[0].name == "metadata"


def test_refresh_tokens_track_rotation_family_state() -> None:
    columns = RefreshToken.__table__.c

    assert columns.family_id.nullable is False
    assert columns.consumed_at.nullable is True
    assert columns.expires_at.nullable is False


def test_auth_rate_windows_are_unique() -> None:
    unique_columns = {
        tuple(column.name for column in constraint.columns)
        for constraint in AuthRateLimit.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    }

    assert ("scope", "key_hash", "window_started_at") in unique_columns
