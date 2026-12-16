"""Provider adapter factory registry. Authorization belongs to the caller."""

from collections.abc import Callable
from typing import Any, Protocol

from app.model_adapters.contracts import (
    AdapterRuntimeConfig,
    ModelRequest,
    ModelResponse,
    TokenEstimate,
    TokenUsage,
)


class ModelAdapter(Protocol):
    provider: str

    async def count_tokens(self, request: ModelRequest) -> TokenEstimate: ...

    def extract_token_usage(self, provider_response: Any) -> TokenUsage: ...

    async def generate(self, request: ModelRequest) -> ModelResponse: ...


AdapterFactory = Callable[[AdapterRuntimeConfig], ModelAdapter]


class AdapterRegistryError(ValueError):
    """Local registration or configuration failure, not a provider failure."""


def normalize_provider(provider: str) -> str:
    if not isinstance(provider, str) or not provider.strip():
        raise AdapterRegistryError("Provider identifier must not be blank.")
    return provider.strip().lower()


class AdapterRegistry:
    def __init__(self) -> None:
        self._factories: dict[str, AdapterFactory] = {}

    def register(self, provider: str, factory: AdapterFactory) -> None:
        key = normalize_provider(provider)
        if key in self._factories:
            raise AdapterRegistryError(f"Provider '{key}' is already registered.")
        if not callable(factory):
            raise AdapterRegistryError("Adapter factory must be callable.")
        self._factories[key] = factory

    def is_registered(self, provider: str) -> bool:
        return normalize_provider(provider) in self._factories

    def resolve(self, configuration: AdapterRuntimeConfig) -> ModelAdapter:
        key = normalize_provider(configuration.provider)
        try:
            factory = self._factories[key]
        except KeyError as exc:
            raise AdapterRegistryError(f"Unknown provider '{key}'.") from exc
        adapter = factory(configuration)
        if normalize_provider(adapter.provider) != key:
            raise AdapterRegistryError(
                "Factory returned an adapter for another provider."
            )
        return adapter


def supported_registry() -> AdapterRegistry:
    """Build the registry for the providers supported by this application."""
    from app.model_adapters.anthropic_adapter import register_anthropic
    from app.model_adapters.google_adapter import register_google
    from app.model_adapters.openai_adapter import register_openai

    registry = AdapterRegistry()
    register_openai(registry)
    register_anthropic(registry)
    register_google(registry)
    return registry
