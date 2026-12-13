"""Public model adapter API."""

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
from app.model_adapters.mock import MockAdapter
from app.model_adapters.registry import (
    AdapterRegistry,
    AdapterRegistryError,
    ModelAdapter,
)

__all__ = [
    "AdapterError",
    "AdapterErrorCode",
    "AdapterRegistry",
    "AdapterRegistryError",
    "AdapterRuntimeConfig",
    "FinishReason",
    "LogicalMessage",
    "MockAdapter",
    "ModelAdapter",
    "ModelRequest",
    "ModelResponse",
    "TokenEstimate",
    "TokenUsage",
    "build_messages",
    "execute_generation",
    "execute_token_count",
]
