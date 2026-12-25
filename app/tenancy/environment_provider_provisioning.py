"""Operator provisioning shared by onboarding, reconciliation, and the CLI."""

import logging
from uuid import UUID

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.audit import record_event
from app.core.config import Settings, get_settings
from app.core.environment_providers import environment_model, require_environment
from app.db.models import ModelProvider, ProviderConfiguration, Tenant
from app.model_adapters.registry import normalize_provider, supported_registry
from app.tenancy.provider_configurations import _validate_defaults

LOGGER = logging.getLogger(__name__)
PROVIDERS = ("google", "anthropic", "openai")
ANTHROPIC_DEFAULT_MAX_OUTPUT_TOKENS = 1024


def configured_providers(settings: Settings) -> tuple[str, ...]:
    """Discover complete key/model pairs without reading secret values into logs."""
    configured = []
    for provider in PROVIDERS:
        try:
            require_environment(settings, provider)
            model = environment_model(settings, provider)
            if len(model) <= 255:
                configured.append(provider)
        except Exception:
            LOGGER.warning("Environment provider settings unavailable: %s", provider)
    return tuple(configured)


def provision(
    tenant_id: UUID,
    provider: str,
    max_output_tokens: int | None = None,
    *,
    active: bool | None = None,
    settings: Settings | None = None,
    require_eligible: bool = False,
) -> UUID:
    settings = settings or get_settings()
    provider = normalize_provider(provider)
    if provider not in PROVIDERS or not supported_registry().is_registered(provider):
        raise ValueError("Unsupported provider")
    require_environment(settings, provider)
    model = environment_model(settings, provider)
    if len(model) > 255:
        raise ValueError("Model must be at most 255 characters")
    if max_output_tokens is not None and max_output_tokens <= 0:
        raise ValueError("max_output_tokens must be positive")
    if provider == "anthropic" and max_output_tokens is None:
        max_output_tokens = ANTHROPIC_DEFAULT_MAX_OUTPUT_TOKENS
    _validate_defaults(provider, {"max_output_tokens": max_output_tokens})
    engine = create_engine(settings.migration_database_url, poolclass=NullPool)
    with Session(engine) as session:
        session.execute(text("SET LOCAL ROLE evalforge_owner"))
        tenant = session.get(Tenant, tenant_id)
        if tenant is None:
            raise ValueError("Tenant not found")
        if require_eligible and not tenant.environment_providers_enabled:
            raise ValueError("Tenant is not eligible for environment providers")
        catalog = session.scalar(
            select(ModelProvider).where(ModelProvider.name.ilike(provider))
        )
        if provider == "google":
            catalog = session.scalar(
                select(ModelProvider).where(ModelProvider.name == "Google")
            )
        if catalog is None:
            raise ValueError("Provider is absent from the database catalogue")
        # Serialize provisioning for this tenant/provider; the index guards races.
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"environment-provider:{tenant_id}:{provider}"},
        )
        configuration = session.scalar(
            select(ProviderConfiguration).where(
                ProviderConfiguration.tenant_id == tenant_id,
                ProviderConfiguration.provider_id == catalog.id,
                ProviderConfiguration.credential_source == "environment",
            )
        )
        if configuration is None:
            name = f"Environment {catalog.name}"
            occupied = session.scalar(
                select(ProviderConfiguration.id).where(
                    ProviderConfiguration.tenant_id == tenant_id,
                    ProviderConfiguration.name == name,
                )
            )
            if occupied is not None:
                raise ValueError(
                    "Reserved environment configuration name is already in use"
                )
            configuration = ProviderConfiguration(
                tenant_id=tenant_id,
                provider_id=catalog.id,
                name=name,
                model=model,
                max_output_tokens=max_output_tokens,
                is_active=True if active is None else active,
                credential_source="environment",
                encrypted_credentials=None,
                settings={},
            )
            session.add(configuration)
            session.flush()
            action = "provider_configuration.provision"
        else:
            configuration.model = model
            configuration.max_output_tokens = max_output_tokens
            if active is not None:
                configuration.is_active = active
            action = "provider_configuration.provision_update"
        record_event(
            session,
            action=action,
            resource_type="provider_configuration",
            resource_id=configuration.id,
            tenant_id=tenant_id,
            status="success",
        )
        session.commit()
        return configuration.id


def record_provisioning_failure(
    tenant_id: UUID, provider: str = "discovery", *, settings: Settings | None = None
) -> None:
    """Record a deliberately generic failure in a separate owner transaction."""
    try:
        settings = settings or get_settings()
        engine = create_engine(settings.migration_database_url, poolclass=NullPool)
        with Session(engine) as session:
            session.execute(text("SET LOCAL ROLE evalforge_owner"))
            record_event(
                session,
                action="provider_configuration.provision_failed",
                resource_type="tenant",
                resource_id=tenant_id,
                tenant_id=tenant_id,
                status="failure",
            )
            session.commit()
    except Exception:
        LOGGER.error(
            "Unable to record provider provisioning failure: %s %s", tenant_id, provider
        )


def provision_eligible_tenant(
    tenant_id: UUID, *, settings: Settings | None = None
) -> bool:
    """Attempt each configured provider; a failed one can be retried later."""
    settings = settings or get_settings()
    engine = create_engine(settings.migration_database_url, poolclass=NullPool)
    with Session(engine) as session:
        session.execute(text("SET LOCAL ROLE evalforge_owner"))
        tenant = session.get(Tenant, tenant_id)
        if tenant is None or not tenant.environment_providers_enabled:
            return True
    successful = True
    for provider in configured_providers(settings):
        try:
            provision(tenant_id, provider, settings=settings, require_eligible=True)
        except Exception:
            successful = False
            LOGGER.error(
                "Environment provider provisioning failed: %s %s", tenant_id, provider
            )
            record_provisioning_failure(tenant_id, provider, settings=settings)
    return successful


def reconcile(*, settings: Settings | None = None) -> tuple[int, int]:
    """Enumerate eligible tenants once; per-row locks make retries safe."""
    settings = settings or get_settings()
    engine = create_engine(settings.migration_database_url, poolclass=NullPool)
    with Session(engine) as session:
        session.execute(text("SET LOCAL ROLE evalforge_owner"))
        tenant_ids = list(
            session.scalars(
                select(Tenant.id).where(Tenant.environment_providers_enabled.is_(True))
            )
        )
    failed = 0
    for tenant_id in tenant_ids:
        try:
            if not provision_eligible_tenant(tenant_id, settings=settings):
                failed += 1
        except Exception:
            failed += 1
            LOGGER.error(
                "Environment provider reconciliation failed for tenant %s", tenant_id
            )
            record_provisioning_failure(tenant_id, settings=settings)
    return len(tenant_ids), failed
