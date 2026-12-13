"""Authorize and resolve one tenant-owned provider configuration."""

from uuid import UUID

from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import ApplicationError
from app.db.models import ModelProvider, ProviderConfiguration
from app.model_adapters.contracts import AdapterRuntimeConfig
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
    provider = session.scalar(
        select(ModelProvider.name).where(ModelProvider.id == configuration.provider_id)
    )
    if provider is None:
        raise ApplicationError(
            "Provider configuration not found.",
            code="provider_configuration_not_found",
            status_code=404,
        )
    try:
        credentials = configuration.get_credentials(settings)
    except (ValueError, RuntimeError):
        raise ApplicationError(
            "Provider credentials are unavailable.",
            code="provider_credentials_unavailable",
            status_code=500,
        ) from None
    return AdapterRuntimeConfig(
        provider=provider,
        credentials=SecretStr(credentials),
        settings=configuration.settings or {},
    )
