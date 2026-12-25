"""Authorize and resolve one tenant-owned provider configuration."""

from uuid import UUID

from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.environment_providers import environment_key, require_environment
from app.core.exceptions import ApplicationError
from app.db.models import ModelProvider, ProviderConfiguration
from app.model_adapters.contracts import AdapterRuntimeConfig
from app.model_adapters.registry import normalize_provider, supported_registry
from app.tenancy.access import require_tenant, tenant_scoped
from app.tenancy.permissions import Permission


def resolve_provider_configuration(
    session: Session,
    *,
    user_id: UUID,
    tenant_id: UUID,
    configuration_id: UUID,
    settings: Settings,
    permission: Permission = Permission.PERFORM_EVALUATIONS,
) -> AdapterRuntimeConfig:
    """Return only the configuration the authorized tenant owns."""
    context = require_tenant(session, user_id, tenant_id, permission=permission)
    query = tenant_scoped(
        select(ProviderConfiguration).where(
            ProviderConfiguration.id == configuration_id
        ),
        ProviderConfiguration,
        context,
    )
    configuration = session.scalar(query)
    if configuration is None:
        raise ApplicationError(
            "Provider configuration not found.",
            code="provider_configuration_not_found",
            status_code=404,
        )
    if configuration.is_active is False:
        raise ApplicationError(
            "Provider configuration is inactive.",
            code="provider_configuration_inactive",
            status_code=409,
        )
    if not configuration.model or not configuration.model.strip():
        raise ApplicationError(
            "Provider configuration requires a model.",
            code="provider_configuration_model_required",
            status_code=409,
        )
    if configuration.settings:
        raise ApplicationError(
            "Provider configuration contains unsupported settings.",
            code="provider_configuration_settings_unsupported",
            status_code=409,
        )
    provider = session.scalar(
        select(ModelProvider.name).where(ModelProvider.id == configuration.provider_id)
    )
    if provider is None:
        raise ApplicationError(
            "Provider configuration not found.",
            code="provider_configuration_not_found",
            status_code=404,
        )
    normalized_provider = normalize_provider(provider)
    if not supported_registry().is_registered(normalized_provider):
        raise ApplicationError(
            "Provider configuration uses an unsupported provider.",
            code="provider_configuration_provider_unsupported",
            status_code=409,
        )
    if configuration.credential_source == "environment":
        require_environment(settings, normalized_provider)
        credentials = environment_key(settings, normalized_provider)
    else:
        try:
            credentials = configuration.get_credentials(settings)
        except (ValueError, RuntimeError):
            raise ApplicationError(
                "Provider credentials are unavailable.",
                code="provider_credentials_unavailable",
                status_code=500,
            ) from None
    return AdapterRuntimeConfig(
        provider=normalized_provider,
        credentials=SecretStr(credentials),
        settings={},
        model=configuration.model,
        temperature=configuration.temperature,
        max_output_tokens=configuration.max_output_tokens,
        timeout_seconds=configuration.timeout_seconds,
    )
