"""Provider-independent contracts for single-turn text generation."""

import math
from enum import Enum
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_validator,
)


class AdapterModel(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always")


class ModelRequest(AdapterModel):
    model: str
    prompt: str
    context: str | None = None
    system_prompt: str | None = None
    temperature: float | None = None
    max_output_tokens: int | None = None
    timeout_seconds: float | None = None

    @field_validator("model", "prompt")
    @classmethod
    def require_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value

    @field_validator("context", "system_prompt")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        return value if value is not None and value.strip() else None

    @field_validator("temperature", "timeout_seconds", mode="before")
    @classmethod
    def reject_invalid_numbers(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("must be a finite number")
        if not math.isfinite(value):
            raise ValueError("must be a finite number")
        return value

    @field_validator("temperature")
    @classmethod
    def valid_temperature(cls, value: float | None) -> float | None:
        if value is not None and not 0 <= value <= 2:
            raise ValueError("must be between 0 and 2")
        return value

    @field_validator("timeout_seconds")
    @classmethod
    def valid_timeout(cls, value: float | None) -> float | None:
        if value is not None and value <= 0:
            raise ValueError("must be positive")
        return value

    @field_validator("max_output_tokens", mode="before")
    @classmethod
    def valid_token_limit(cls, value: Any) -> Any:
        if value is not None and (type(value) is not int or value <= 0):
            raise ValueError("must be a positive integer")
        return value


class LogicalMessage(AdapterModel):
    role: str
    content: str


def build_messages(request: ModelRequest) -> tuple[LogicalMessage, ...]:
    """Produce the exact logical messages every provider adapter must translate."""
    messages = []
    if request.system_prompt is not None:
        messages.append(LogicalMessage(role="system", content=request.system_prompt))
    content = request.prompt
    if request.context is not None:
        content = f"Context:\n{request.context}\n\nPrompt:\n{request.prompt}"
    messages.append(LogicalMessage(role="user", content=content))
    return tuple(messages)


class FinishReason(str, Enum):
    COMPLETED = "completed"
    LENGTH_LIMIT = "length_limit"
    CONTENT_FILTERED = "content_filtered"
    TOOL_CALL = "tool_call"
    OTHER = "other"
    UNKNOWN = "unknown"


class TokenEstimate(AdapterModel):
    input_tokens: int | None = None
    method: str

    @field_validator("input_tokens", mode="before")
    @classmethod
    def validate_count(cls, value: Any) -> Any:
        return validate_token_count(value)

    @field_validator("method")
    @classmethod
    def validate_method(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("method must not be blank")
        return value


def validate_token_count(value: Any) -> Any:
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError("token count must be a non-negative integer")
    return value


class TokenUsage(AdapterModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    cached_input_tokens: int | None = None
    cache_creation_tokens: int | None = None
    reasoning_tokens: int | None = None
    source: Literal["provider_reported", "estimated", "simulated", "unavailable"] = (
        "unavailable"
    )

    @field_validator(
        "input_tokens", "output_tokens", "total_tokens", "cached_input_tokens",
        "cache_creation_tokens", "reasoning_tokens", mode="before"
    )
    @classmethod
    def validate_count(cls, value: Any) -> Any:
        return validate_token_count(value)


class ModelResponse(AdapterModel):
    provider: str
    model: str
    response_text: str
    usage: TokenUsage = Field(default_factory=TokenUsage)
    latency_ms: float | None = None  # Filled exclusively by execute_generation.
    finish_reason: FinishReason = FinishReason.UNKNOWN
    provider_request_id: str | None = None

    @field_validator("provider", "model")
    @classmethod
    def require_identifier(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("identifier must not be blank")
        return value

    @field_validator("latency_ms")
    @classmethod
    def validate_latency(cls, value: float | None) -> float | None:
        if value is not None and (not math.isfinite(value) or value < 0):
            raise ValueError("latency must be finite and non-negative")
        return value


class AdapterRuntimeConfig(AdapterModel):
    """Authorized configuration supplied by the caller, independent of ORM models."""

    provider: str
    credentials: SecretStr | None = None
    settings: dict[str, Any] = Field(default_factory=dict)
    model: str | None = None
    temperature: float | None = None
    max_output_tokens: int | None = None
    timeout_seconds: float | None = None
