"""Tenant scoped provider configuration persistence."""

from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import record_event
from app.core.config import Settings
from app.core.exceptions import ApplicationError
from app.db.models import ExperimentModel, ModelProvider, ProviderConfiguration
from app.model_adapters.registry import normalize_provider, supported_registry
from app.tenancy.access import TenantContext, tenant_scoped


def _missing() -> ApplicationError:
    return ApplicationError(
        "Provider configuration not found.",
        code="provider_configuration_not_found",
        status_code=404,
    )


def _provider(session: Session, name: str) -> ModelProvider:
    registry = supported_registry()
    normalized = normalize_provider(name)
    if not registry.is_registered(normalized):
        raise ApplicationError(
            "Unknown provider.", code="unknown_provider", status_code=422
        )
    for provider in session.scalars(select(ModelProvider)):
        if normalize_provider(provider.name) == normalized:
            return provider
    raise ApplicationError(
        "Unknown provider.", code="unknown_provider", status_code=422
    )


def _validate_defaults(provider: str, values: dict) -> None:
    if provider == "anthropic":
        if values.get("max_output_tokens") is None:
            raise ApplicationError(
                "Anthropic requires max_output_tokens.",
                code="max_output_tokens_required",
                status_code=422,
            )
        if values.get("temperature") is not None:
            raise ApplicationError(
                "Temperature is unsupported for Anthropic.",
                code="unsupported_parameter",
                status_code=422,
            )


def _commit(session: Session, *, deletion: bool = False) -> None:
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        state = getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)
        if constraint == "uq_provider_configurations_tenant_name":
            raise ApplicationError(
                "Provider configuration name is already in use.",
                code="provider_configuration_name_conflict",
                status_code=409,
            ) from None
        if deletion and state == "23503":
            raise ApplicationError(
                "Provider configuration is in use.",
                code="provider_configuration_in_use",
                status_code=409,
            ) from None
        raise


def get_configuration(
    session: Session,
    context: TenantContext,
    configuration_id: UUID,
    *,
    lock: bool = False,
) -> ProviderConfiguration:
    query = tenant_scoped(
        select(ProviderConfiguration).where(
            ProviderConfiguration.id == configuration_id
        ),
        ProviderConfiguration,
        context,
    )
    if lock:
        query = query.with_for_update()
    configuration = session.scalar(query)
    if configuration is None:
        raise _missing()
    return configuration


def list_configurations(
    session: Session, context: TenantContext, limit: int, offset: int
) -> list[ProviderConfiguration]:
    query = tenant_scoped(select(ProviderConfiguration), ProviderConfiguration, context)
    return list(
        session.scalars(
            query.order_by(ProviderConfiguration.created_at, ProviderConfiguration.id)
            .limit(limit)
            .offset(offset)
        )
    )


def create_configuration(
    session: Session,
    context: TenantContext,
    user_id: UUID,
    values: dict,
    settings: Settings,
) -> ProviderConfiguration:
    provider = _provider(session, values["provider"])
    _validate_defaults(normalize_provider(provider.name), values)
    configuration = ProviderConfiguration(
        id=uuid4(),
        tenant_id=context.tenant_id,
        provider_id=provider.id,
        name=values["name"],
        model=values["model"],
        temperature=values.get("temperature"),
        max_output_tokens=values.get("max_output_tokens"),
        timeout_seconds=values.get("timeout_seconds"),
        is_active=values.get("is_active", True),
        settings={},
    )
    try:
        configuration.set_credentials(values["api_key"], settings)
    except (ValueError, RuntimeError, UnicodeError):
        raise ApplicationError(
            "Provider credentials are unavailable.",
            code="provider_credentials_unavailable",
            status_code=500,
        ) from None
    session.add(configuration)
    record_event(
        session,
        action="provider_configuration.create",
        resource_type="provider_configuration",
        resource_id=configuration.id,
        tenant_id=context.tenant_id,
        user_id=user_id,
        status="success",
    )
    _commit(session)
    return configuration


def update_configuration(
    session: Session,
    context: TenantContext,
    user_id: UUID,
    configuration_id: UUID,
    changes: dict,
    settings: Settings,
) -> ProviderConfiguration:
    configuration = get_configuration(session, context, configuration_id, lock=True)
    if configuration.credential_source == "environment":
        raise ApplicationError(
            "Environment-backed configuration is operator managed.",
            code="provider_configuration_operator_managed",
            status_code=409,
        )
    provider_name = session.scalar(
        select(ModelProvider.name).where(ModelProvider.id == configuration.provider_id)
    )
    if provider_name is None:
        raise _missing()
    merged = {
        "temperature": configuration.temperature,
        "max_output_tokens": configuration.max_output_tokens,
        **changes,
    }
    _validate_defaults(normalize_provider(provider_name), merged)
    credential = changes.pop("api_key", None)
    if credential is not None:
        try:
            configuration.set_credentials(credential, settings)
        except (ValueError, RuntimeError, UnicodeError):
            session.rollback()
            raise ApplicationError(
                "Provider credentials are unavailable.",
                code="provider_credentials_unavailable",
                status_code=500,
            ) from None
    old_active = configuration.is_active
    for key, value in changes.items():
        setattr(configuration, key, value)
    changed_fields = sorted(
        [*changes, *(["api_key"] if credential is not None else [])]
    )
    record_event(
        session,
        action="provider_configuration.update",
        resource_type="provider_configuration",
        resource_id=configuration.id,
        tenant_id=context.tenant_id,
        user_id=user_id,
        status="success",
        metadata={"changed_fields": changed_fields},
    )
    if credential is not None:
        record_event(
            session,
            action="provider_configuration.credential_replace",
            resource_type="provider_configuration",
            resource_id=configuration.id,
            tenant_id=context.tenant_id,
            user_id=user_id,
            status="success",
        )
    if "is_active" in changes and changes["is_active"] != old_active:
        record_event(
            session,
            action="provider_configuration.enable"
            if configuration.is_active
            else "provider_configuration.disable",
            resource_type="provider_configuration",
            resource_id=configuration.id,
            tenant_id=context.tenant_id,
            user_id=user_id,
            status="success",
        )
    _commit(session)
    return configuration


def delete_configuration(
    session: Session, context: TenantContext, user_id: UUID, configuration_id: UUID
) -> None:
    configuration = get_configuration(session, context, configuration_id, lock=True)
    if configuration.credential_source == "environment":
        raise ApplicationError(
            "Environment-backed configuration is operator managed.",
            code="provider_configuration_operator_managed",
            status_code=409,
        )
    referenced = session.scalar(
        tenant_scoped(
            select(ExperimentModel.id).where(
                ExperimentModel.provider_configuration_id == configuration_id
            ),
            ExperimentModel,
            context,
        ).limit(1)
    )
    if referenced is not None:
        raise ApplicationError(
            "Provider configuration is in use.",
            code="provider_configuration_in_use",
            status_code=409,
        )
    session.delete(configuration)
    record_event(
        session,
        action="provider_configuration.delete",
        resource_type="provider_configuration",
        resource_id=configuration_id,
        tenant_id=context.tenant_id,
        user_id=user_id,
        status="success",
    )
    _commit(session, deletion=True)
