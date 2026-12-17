"""Anthropic Messages adapter for an already-authorized tenant configuration."""

from typing import Any

import anthropic
from pydantic import ValidationError

from app.core.config import get_settings
from app.model_adapters.contracts import (
    AdapterRuntimeConfig,
    FinishReason,
    ModelRequest,
    ModelResponse,
    TokenEstimate,
    TokenUsage,
    build_messages,
)
from app.model_adapters.errors import AdapterError, AdapterErrorCode
from app.model_adapters.retry_hints import provider_retry_after


def _value(obj: Any, name: str, default: Any = None) -> Any:
    return (
        obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)
    )


def _provider_error(exc: anthropic.AnthropicError) -> AdapterError:
    request_id = _value(exc, "request_id")
    if isinstance(exc, anthropic.AuthenticationError):
        code = AdapterErrorCode.AUTHENTICATION_ERROR
    elif isinstance(exc, anthropic.PermissionDeniedError):
        code = AdapterErrorCode.PERMISSION_DENIED
    elif isinstance(exc, anthropic.NotFoundError):
        code = AdapterErrorCode.MODEL_NOT_FOUND
    elif isinstance(exc, anthropic.RateLimitError):
        code = AdapterErrorCode.RATE_LIMIT
    elif isinstance(exc, (anthropic.APITimeoutError, anthropic.RequestTimeoutError)):
        code = AdapterErrorCode.TIMEOUT
    elif isinstance(exc, anthropic.APIConnectionError):
        code = AdapterErrorCode.CONNECTION_ERROR
    elif isinstance(exc, anthropic.APIResponseValidationError):
        code = AdapterErrorCode.INVALID_RESPONSE
    elif isinstance(exc, anthropic.APIStatusError):
        status = exc.status_code
        code = (
            AdapterErrorCode.PROVIDER_UNAVAILABLE
            if status >= 500
            else AdapterErrorCode.INVALID_REQUEST
        )
    else:
        code = AdapterErrorCode.UNKNOWN_ERROR
    return AdapterError(
        code,
        provider_request_id=request_id,
        retry_after_seconds=provider_retry_after(exc),
    )


class AnthropicAdapter:
    provider = "anthropic"

    def __init__(self, configuration: AdapterRuntimeConfig) -> None:
        credential = configuration.credentials
        if credential is None or not credential.get_secret_value().strip():
            raise AdapterError(AdapterErrorCode.AUTHENTICATION_ERROR)
        if configuration.settings:
            raise AdapterError(AdapterErrorCode.UNSUPPORTED_PARAMETER)
        self._api_key = credential.get_secret_value()

    @staticmethod
    def _input(request: ModelRequest) -> dict[str, Any]:
        if request.max_output_tokens is None:
            raise AdapterError(AdapterErrorCode.INVALID_REQUEST)
        if request.temperature is not None:
            raise AdapterError(AdapterErrorCode.UNSUPPORTED_PARAMETER)
        logical = build_messages(request)
        params: dict[str, Any] = {
            "model": request.model,
            "messages": [
                message.model_dump() for message in logical if message.role == "user"
            ],
            "max_tokens": request.max_output_tokens,
        }
        system = next(
            (message.content for message in logical if message.role == "system"), None
        )
        if system is not None:
            params["system"] = system
        return params

    @staticmethod
    def _finish(reason: str | None) -> FinishReason:
        return {
            "end_turn": FinishReason.COMPLETED,
            "stop_sequence": FinishReason.COMPLETED,
            "max_tokens": FinishReason.LENGTH_LIMIT,
            "refusal": FinishReason.CONTENT_FILTERED,
            "tool_use": FinishReason.TOOL_CALL,
            "pause_turn": FinishReason.OTHER,
        }.get(reason, FinishReason.UNKNOWN)

    def extract_token_usage(self, provider_response: Any) -> TokenUsage:
        usage = _value(provider_response, "usage")
        if usage is None:
            return TokenUsage()
        base = _value(usage, "input_tokens")
        creation = _value(usage, "cache_creation_input_tokens")
        read = _value(usage, "cache_read_input_tokens")
        output = _value(usage, "output_tokens")
        input_total = None if base is None else base + (creation or 0) + (read or 0)
        total = None if input_total is None or output is None else input_total + output
        return TokenUsage(
            input_tokens=input_total,
            output_tokens=output,
            total_tokens=total,
            cached_input_tokens=read,
            cache_creation_tokens=creation,
            source="provider_reported",
        )

    @staticmethod
    def _timeout(request: ModelRequest) -> float:
        return request.timeout_seconds or get_settings().model_adapter_timeout_seconds

    async def generate(self, request: ModelRequest) -> ModelResponse:
        params = self._input(request)
        try:
            async with anthropic.AsyncAnthropic(
                api_key=self._api_key, max_retries=0, timeout=self._timeout(request)
            ) as client:
                response = await client.messages.create(**params)
            finish = self._finish(_value(response, "stop_reason"))
            blocks = _value(response, "content")
            if not isinstance(blocks, (list, tuple)):
                raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
            pieces = []
            for block in blocks:
                if _value(block, "type") == "text":
                    value = _value(block, "text")
                    if not isinstance(value, str):
                        raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
                    pieces.append(value)
            result = "".join(pieces)
            if not result and finish == FinishReason.COMPLETED:
                raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
            model = _value(response, "model")
            if not isinstance(model, str) or not model.strip():
                raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
            return ModelResponse(
                provider=self.provider,
                model=model,
                response_text=result,
                usage=self.extract_token_usage(response),
                finish_reason=finish,
                provider_request_id=_value(response, "id"),
            )
        except AdapterError:
            raise
        except (ValidationError, TypeError, ValueError, AttributeError):
            raise AdapterError(AdapterErrorCode.INVALID_RESPONSE) from None
        except anthropic.AnthropicError as exc:
            raise _provider_error(exc) from None

    async def count_tokens(self, request: ModelRequest) -> TokenEstimate:
        params = self._input(request)
        params.pop("max_tokens")
        try:
            async with anthropic.AsyncAnthropic(
                api_key=self._api_key, max_retries=0, timeout=self._timeout(request)
            ) as client:
                response = await client.messages.count_tokens(**params)
            count = _value(response, "input_tokens")
            if count is None:
                raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
            return TokenEstimate(input_tokens=count, method="anthropic_native")
        except AdapterError:
            raise
        except (ValidationError, TypeError, ValueError, AttributeError):
            raise AdapterError(AdapterErrorCode.INVALID_RESPONSE) from None
        except anthropic.AnthropicError as exc:
            raise _provider_error(exc) from None


def register_anthropic(registry: Any) -> None:
    registry.register("anthropic", AnthropicAdapter)
