"""Public model adapter API."""

from app.model_adapters.anthropic_adapter import AnthropicAdapter, register_anthropic
from app.model_adapters.configuration import resolve_provider_configuration
from app.model_adapters.contracts import (
    AdapterRuntimeConfig,
    FinishReason,
    LogicalMessage,
    ModelRequest,
    ModelResponse,
    TokenEstimate,
    TokenUsage,
    build_messages,
)
from app.model_adapters.errors import AdapterError, AdapterErrorCode
from app.model_adapters.execution import execute_generation, execute_token_count
from app.model_adapters.google_adapter import GoogleAdapter, register_google
from app.model_adapters.mock import MockAdapter
from app.model_adapters.openai_adapter import OpenAIAdapter, register_openai
from app.model_adapters.registry import (
    AdapterRegistry,
    AdapterRegistryError,
    ModelAdapter,
)

__all__ = [
    "AnthropicAdapter",
    "register_anthropic",
    "AdapterError",
    "AdapterErrorCode",
    "AdapterRegistry",
    "AdapterRegistryError",
    "AdapterRuntimeConfig",
    "FinishReason",
    "GoogleAdapter",
    "register_google",
    "LogicalMessage",
    "MockAdapter",
    "OpenAIAdapter",
    "register_openai",
    "resolve_provider_configuration",
    "ModelAdapter",
    "ModelRequest",
    "ModelResponse",
    "TokenEstimate",
    "TokenUsage",
    "build_messages",
    "execute_generation",
    "execute_token_count",
]
