"""Gemini Developer API adapter for an authorized tenant configuration."""

from typing import Any

import httpx
from google import genai
from google.genai import errors, types
from pydantic import ValidationError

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


def _provider_error(exc: errors.APIError) -> AdapterError:
    code = exc.code
    status = exc.status
    if code == 401:
        kind = AdapterErrorCode.AUTHENTICATION_ERROR
    elif code == 403:
        kind = AdapterErrorCode.PERMISSION_DENIED
    elif code == 404:
        kind = AdapterErrorCode.MODEL_NOT_FOUND
    elif code == 402 and status == "RESOURCE_EXHAUSTED":
        kind = AdapterErrorCode.QUOTA_EXCEEDED
    elif code == 429:
        kind = (
            AdapterErrorCode.QUOTA_EXCEEDED
            if status == "RESOURCE_EXHAUSTED"
            else AdapterErrorCode.RATE_LIMIT
        )
    elif code in (408, 504):
        kind = AdapterErrorCode.TIMEOUT
    elif code is not None and code >= 500:
        kind = AdapterErrorCode.PROVIDER_UNAVAILABLE
    elif code == 400:
        kind = AdapterErrorCode.INVALID_REQUEST
    else:
        kind = AdapterErrorCode.UNKNOWN_ERROR
    return AdapterError(kind, retry_after_seconds=provider_retry_after(exc))


_BLOCKED = {
    "SAFETY",
    "RECITATION",
    "BLOCKLIST",
    "PROHIBITED_CONTENT",
    "SPII",
    "IMAGE_SAFETY",
    "IMAGE_PROHIBITED_CONTENT",
    "IMAGE_RECITATION",
    "MODEL_ARMOR",
    "JAILBREAK",
}


class GoogleAdapter:
    provider = "google"

    def __init__(self, configuration: AdapterRuntimeConfig) -> None:
        credential = configuration.credentials
        if credential is None or not credential.get_secret_value().strip():
            raise AdapterError(AdapterErrorCode.AUTHENTICATION_ERROR)
        if configuration.settings:
            raise AdapterError(AdapterErrorCode.UNSUPPORTED_PARAMETER)
        self._api_key = credential.get_secret_value()

    @staticmethod
    def _contents(request: ModelRequest) -> str:
        return next(
            message.content
            for message in build_messages(request)
            if message.role == "user"
        )

    @staticmethod
    def _system(request: ModelRequest) -> str | None:
        return next(
            (
                message.content
                for message in build_messages(request)
                if message.role == "system"
            ),
            None,
        )

    def _client(self) -> genai.Client:
        return genai.Client(
            api_key=self._api_key,
            vertexai=False,
            http_options=types.HttpOptions(
                retry_options=types.HttpRetryOptions(attempts=1)
            ),
        )

    def extract_token_usage(self, provider_response: Any) -> TokenUsage:
        usage = _value(provider_response, "usage_metadata")
        if usage is None:
            return TokenUsage()
        return TokenUsage(
            input_tokens=_value(usage, "prompt_token_count"),
            output_tokens=_value(usage, "candidates_token_count"),
            total_tokens=_value(usage, "total_token_count"),
            cached_input_tokens=_value(usage, "cached_content_token_count"),
            reasoning_tokens=_value(usage, "thoughts_token_count"),
            source="provider_reported",
        )

    @staticmethod
    def _normalize(response: Any) -> tuple[str, FinishReason]:
        feedback = _value(response, "prompt_feedback")
        block = _value(feedback, "block_reason")
        if block is not None and getattr(block, "value", block) not in (
            "BLOCKED_REASON_UNSPECIFIED",
            "FINISH_REASON_UNSPECIFIED",
        ):
            return "", FinishReason.CONTENT_FILTERED
        candidates = _value(response, "candidates")
        if not isinstance(candidates, (list, tuple)) or len(candidates) != 1:
            raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
        candidate = candidates[0]
        reason = _value(candidate, "finish_reason")
        reason = getattr(reason, "value", reason)
        if reason in _BLOCKED:
            finish = FinishReason.CONTENT_FILTERED
        elif reason == "STOP":
            finish = FinishReason.COMPLETED
        elif reason == "MAX_TOKENS":
            finish = FinishReason.LENGTH_LIMIT
        elif reason in (
            "OTHER",
            "CONTINUATION",
            "MALFORMED_FUNCTION_CALL",
            "UNEXPECTED_TOOL_CALL",
            "TOO_MANY_TOOL_CALLS",
        ):
            finish = FinishReason.OTHER
        else:
            finish = FinishReason.UNKNOWN
        content = _value(candidate, "content")
        parts = _value(content, "parts")
        if parts is None and finish == FinishReason.CONTENT_FILTERED:
            return "", finish
        if not isinstance(parts, (list, tuple)):
            raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
        pieces = []
        for part in parts:
            if _value(part, "thought") is True:
                continue
            value = _value(part, "text")
            if value is not None:
                if not isinstance(value, str):
                    raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
                pieces.append(value)
        result = "".join(pieces)
        if not result and finish == FinishReason.COMPLETED:
            raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
        return result, finish

    async def generate(self, request: ModelRequest) -> ModelResponse:
        config: dict[str, Any] = {}
        system = self._system(request)
        if system is not None:
            config["system_instruction"] = system
        if request.temperature is not None:
            config["temperature"] = request.temperature
        if request.max_output_tokens is not None:
            config["max_output_tokens"] = request.max_output_tokens
        try:
            async with self._client().aio as client:
                response = await client.models.generate_content(
                    model=request.model,
                    contents=self._contents(request),
                    config=types.GenerateContentConfig(**config) if config else None,
                )
            result, finish = self._normalize(response)
            model = _value(response, "model_version")
            if not isinstance(model, str) or not model.strip():
                raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
            return ModelResponse(
                provider=self.provider,
                model=model,
                response_text=result,
                usage=self.extract_token_usage(response),
                finish_reason=finish,
                provider_request_id=_value(response, "response_id"),
            )
        except AdapterError:
            raise
        except errors.APIError as exc:
            raise _provider_error(exc) from None
        except httpx.TimeoutException:
            raise AdapterError(AdapterErrorCode.TIMEOUT) from None
        except httpx.TransportError:
            raise AdapterError(AdapterErrorCode.CONNECTION_ERROR) from None
        except (ValidationError, TypeError, ValueError, AttributeError):
            raise AdapterError(AdapterErrorCode.INVALID_RESPONSE) from None

    async def count_tokens(self, request: ModelRequest) -> TokenEstimate:
        system = self._system(request)
        config = (
            types.CountTokensConfig(system_instruction=system)
            if system is not None
            else None
        )
        try:
            async with self._client().aio as client:
                response = await client.models.count_tokens(
                    model=request.model,
                    contents=self._contents(request),
                    config=config,
                )
            count = _value(response, "total_tokens")
            if count is None:
                raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
            return TokenEstimate(input_tokens=count, method="google_native")
        except AdapterError:
            raise
        except errors.APIError as exc:
            raise _provider_error(exc) from None
        except httpx.TimeoutException:
            raise AdapterError(AdapterErrorCode.TIMEOUT) from None
        except httpx.TransportError:
            raise AdapterError(AdapterErrorCode.CONNECTION_ERROR) from None
        except (ValidationError, TypeError, ValueError, AttributeError):
            raise AdapterError(AdapterErrorCode.INVALID_RESPONSE) from None


def register_google(registry: Any) -> None:
    registry.register("google", GoogleAdapter)
