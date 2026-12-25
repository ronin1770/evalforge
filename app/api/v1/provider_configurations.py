"""Tenant provider configuration management API."""

import asyncio
import math
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import (
    BaseModel,
    ConfigDict,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)
from sqlalchemy import select

from app.api.v1.authorization import (
    TENANT_ACCESS_RESPONSES,
    CurrentUser,
    DatabaseSession,
    TenantAuthorization,
    require_browser_permission,
    require_permission,
)
from app.db.models import ModelProvider, ProviderConfiguration
from app.model_adapters.registry import normalize_provider
from app.tenancy.permissions import Permission
from app.tenancy.provider_configurations import (
    create_configuration,
    delete_configuration,
    get_configuration,
    list_configurations,
    update_configuration,
)

router = APIRouter(
    prefix="/tenants/{tenant_id}/provider-configurations",
    tags=["provider-configurations"],
    responses=TENANT_ACCESS_RESPONSES,
)
Manager = Annotated[
    TenantAuthorization,
    Depends(require_permission(Permission.MANAGE_EXPERIMENTS)),
]
BrowserManager = Annotated[
    TenantAuthorization,
    Depends(require_browser_permission(Permission.MANAGE_EXPERIMENTS)),
]
Editor = Annotated[
    TenantAuthorization,
    Depends(require_permission(Permission.MANAGE_EXPERIMENTS, for_update=True)),
]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]
Model = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]


class ConfigurationFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    temperature: float | None = None
    max_output_tokens: int | None = None
    timeout_seconds: float | None = None

    @field_validator("temperature", "timeout_seconds", mode="before")
    @classmethod
    def finite_number(cls, value: Any) -> Any:
        if value is not None and (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise ValueError("Must be a finite number")
        return value

    @field_validator("max_output_tokens", mode="before")
    @classmethod
    def positive_integer(cls, value: Any) -> Any:
        if value is not None and (type(value) is not int or value <= 0):
            raise ValueError("Must be a positive integer")
        return value

    @field_validator("temperature")
    @classmethod
    def temperature_range(cls, value: float | None) -> float | None:
        if value is not None and not 0 <= value <= 2:
            raise ValueError("Must be between 0 and 2")
        return value

    @field_validator("timeout_seconds")
    @classmethod
    def positive_timeout(cls, value: float | None) -> float | None:
        if value is not None and value <= 0:
            raise ValueError("Must be positive")
        return value


class CreateConfiguration(ConfigurationFields):
    name: Name
    provider: str
    model: Model
    api_key: SecretStr
    is_active: bool = True

    @field_validator("provider")
    @classmethod
    def provider_identifier(cls, value: str) -> str:
        return normalize_provider(value)

    @field_validator("api_key")
    @classmethod
    def credential_required(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("Credential is required")
        return value


class UpdateConfiguration(ConfigurationFields):
    name: Name | None = None
    model: Model | None = None
    api_key: SecretStr | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def valid_patch(self):
        if not self.model_fields_set or any(
            getattr(self, field) is None
            for field in self.model_fields_set
            & {"name", "model", "api_key", "is_active"}
        ):
            raise ValueError("Provide valid configuration changes")
        if self.api_key is not None and not self.api_key.get_secret_value().strip():
            raise ValueError("Credential is required")
        return self


class ConfigurationResponse(BaseModel):
    id: UUID
    tenant_id: UUID
    name: str
    provider: str
    credential_source: str
    model: str | None
    temperature: float | None
    max_output_tokens: int | None
    timeout_seconds: float | None
    is_active: bool
    has_credentials: bool
    created_at: datetime
    updated_at: datetime


def _safe(session, configuration: ProviderConfiguration) -> dict[str, Any]:
    provider = session.scalar(
        select(ModelProvider.name).where(ModelProvider.id == configuration.provider_id)
    )
    return {
        "id": configuration.id,
        "tenant_id": configuration.tenant_id,
        "name": configuration.name,
        "provider": normalize_provider(provider) if provider else "unknown",
        "credential_source": configuration.credential_source,
        "model": configuration.model,
        "temperature": configuration.temperature,
        "max_output_tokens": configuration.max_output_tokens,
        "timeout_seconds": configuration.timeout_seconds,
        "is_active": configuration.is_active,
        "has_credentials": bool(configuration.encrypted_credentials),
        "created_at": configuration.created_at,
        "updated_at": configuration.updated_at,
    }


def _values(
    payload: CreateConfiguration | UpdateConfiguration, *, patch: bool = False
) -> dict:
    values = payload.model_dump(exclude_unset=patch)
    if "api_key" in values and values["api_key"] is not None:
        values["api_key"] = values["api_key"].get_secret_value()
    return values


@router.post("", response_model=ConfigurationResponse, status_code=201)
async def create(
    payload: CreateConfiguration,
    request: Request,
    user: CurrentUser,
    access: Editor,
    session: DatabaseSession,
) -> dict:
    context = await access()

    def operation():
        configuration = create_configuration(
            session, context, user.id, _values(payload), request.app.state.settings
        )
        return _safe(session, configuration)

    return await asyncio.to_thread(operation)


@router.get("", response_model=list[ConfigurationResponse])
async def list_all(
    access: BrowserManager,
    session: DatabaseSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict]:
    context = await access()

    def operation():
        return [
            _safe(session, item)
            for item in list_configurations(session, context, limit, offset)
        ]

    return await asyncio.to_thread(operation)


@router.get("/{configuration_id}", response_model=ConfigurationResponse)
async def retrieve(
    configuration_id: UUID, access: Manager, session: DatabaseSession
) -> dict:
    context = await access()
    return await asyncio.to_thread(
        lambda: _safe(session, get_configuration(session, context, configuration_id))
    )


@router.patch("/{configuration_id}", response_model=ConfigurationResponse)
async def update(
    configuration_id: UUID,
    payload: UpdateConfiguration,
    request: Request,
    user: CurrentUser,
    access: Editor,
    session: DatabaseSession,
) -> dict:
    context = await access()

    def operation():
        configuration = update_configuration(
            session,
            context,
            user.id,
            configuration_id,
            _values(payload, patch=True),
            request.app.state.settings,
        )
        return _safe(session, configuration)

    return await asyncio.to_thread(operation)


@router.delete("/{configuration_id}", status_code=204)
async def delete(
    configuration_id: UUID,
    user: CurrentUser,
    access: Editor,
    session: DatabaseSession,
) -> Response:
    await asyncio.to_thread(
        delete_configuration, session, await access(), user.id, configuration_id
    )
    return Response(status_code=204)
