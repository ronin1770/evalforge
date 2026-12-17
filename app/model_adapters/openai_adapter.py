"""OpenAI Responses adapter; tenant selection belongs to the caller."""

from typing import Any

import openai
from openai import AsyncOpenAI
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


def _provider_error(exc: Exception) -> AdapterError:
    if isinstance(exc, openai.AuthenticationError):
        code = AdapterErrorCode.AUTHENTICATION_ERROR
    elif isinstance(exc, openai.PermissionDeniedError):
        code = AdapterErrorCode.PERMISSION_DENIED
    elif isinstance(exc, openai.RateLimitError):
        body = getattr(exc, "body", None)
        detail = _value(body, "error", body)
        provider_code = _value(detail, "code") or _value(exc, "code")
        code = (
            AdapterErrorCode.QUOTA_EXCEEDED
            if provider_code == "insufficient_quota"
            else AdapterErrorCode.RATE_LIMIT
        )
    elif isinstance(exc, openai.NotFoundError):
        code = AdapterErrorCode.MODEL_NOT_FOUND
    elif isinstance(exc, (openai.BadRequestError, openai.UnprocessableEntityError)):
        body = getattr(exc, "body", None)
        detail = _value(body, "error", body)
        provider_code = _value(detail, "code") or _value(exc, "code")
        code = (
            AdapterErrorCode.UNSUPPORTED_PARAMETER
            if provider_code in {"unsupported_parameter", "unsupported_value"}
            else AdapterErrorCode.INVALID_REQUEST
        )
    elif isinstance(exc, openai.APITimeoutError):
        code = AdapterErrorCode.TIMEOUT
    elif isinstance(exc, openai.APIConnectionError):
        code = AdapterErrorCode.CONNECTION_ERROR
    elif isinstance(exc, (openai.InternalServerError, openai.ConflictError)):
        code = AdapterErrorCode.PROVIDER_UNAVAILABLE
    elif isinstance(exc, openai.APIResponseValidationError):
        code = AdapterErrorCode.INVALID_RESPONSE
    elif isinstance(exc, openai.APIStatusError):
        code = (
            AdapterErrorCode.PROVIDER_UNAVAILABLE
            if exc.status_code >= 500
            else AdapterErrorCode.INVALID_REQUEST
        )
    else:
        code = AdapterErrorCode.UNKNOWN_ERROR
    return AdapterError(code, retry_after_seconds=provider_retry_after(exc))


class OpenAIAdapter:
    provider = "openai"

    def __init__(self, configuration: AdapterRuntimeConfig) -> None:
        credential = configuration.credentials
        if credential is None or not credential.get_secret_value().strip():
            raise AdapterError(AdapterErrorCode.AUTHENTICATION_ERROR)
        # Do not let SDK environment variables override tenant configuration.
        self._api_key = credential.get_secret_value()
        if configuration.settings:
            raise AdapterError(AdapterErrorCode.UNSUPPORTED_PARAMETER)

    @staticmethod
    def _input(request: ModelRequest) -> list[dict[str, str]]:
        return [message.model_dump() for message in build_messages(request)]

    @staticmethod
    def _check_response(response: Any) -> FinishReason:
        status = _value(response, "status")
        if status == "failed":
            raise AdapterError(AdapterErrorCode.PROVIDER_UNAVAILABLE)
        if status == "incomplete":
            reason = _value(_value(response, "incomplete_details"), "reason")
            if reason == "max_output_tokens":
                return FinishReason.LENGTH_LIMIT
            if reason == "content_filter":
                return FinishReason.CONTENT_FILTERED
            return FinishReason.OTHER
        if status != "completed":
            raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
        return FinishReason.COMPLETED

    def extract_token_usage(self, provider_response: Any) -> TokenUsage:
        usage = _value(provider_response, "usage")
        if usage is None:
            return TokenUsage()
        input_tokens = _value(usage, "input_tokens")
        output_tokens = _value(usage, "output_tokens")
        total = _value(usage, "total_tokens")
        if total is None and input_tokens is not None and output_tokens is not None:
            total = input_tokens + output_tokens
        return TokenUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total,
            cached_input_tokens=_value(
                _value(usage, "input_tokens_details"), "cached_tokens"
            ),
            reasoning_tokens=_value(
                _value(usage, "output_tokens_details"), "reasoning_tokens"
            ),
            source="provider_reported",
        )

    @staticmethod
    def _text_and_refusal(response: Any) -> tuple[str, bool]:
        pieces: list[str] = []
        refused = False
        output = _value(response, "output")
        if not isinstance(output, (list, tuple)):
            raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
        for item in output:
            if _value(item, "type") != "message":
                continue
            content = _value(item, "content")
            if not isinstance(content, (list, tuple)):
                raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
            for part in content:
                kind = _value(part, "type")
                if kind in {"output_text", "refusal"}:
                    value = _value(part, "text" if kind == "output_text" else "refusal")
                    if not isinstance(value, str):
                        raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
                    pieces.append(value)
                    refused |= kind == "refusal"
        return "".join(pieces), refused

    async def generate(self, request: ModelRequest) -> ModelResponse:
        params: dict[str, Any] = {
            "model": request.model,
            "input": self._input(request),
            "store": False,
            "stream": False,
        }
        if request.temperature is not None:
            params["temperature"] = request.temperature
        if request.max_output_tokens is not None:
            params["max_output_tokens"] = request.max_output_tokens
        try:
            async with AsyncOpenAI(
                api_key=self._api_key,
                base_url="https://api.openai.com/v1",
                organization="",
                project="",
                max_retries=0,
            ) as client:
                response = await client.responses.create(**params)
            finish = self._check_response(response)
            text, refused = self._text_and_refusal(response)
            if refused and finish == FinishReason.COMPLETED:
                finish = FinishReason.CONTENT_FILTERED
            if not text and finish == FinishReason.COMPLETED:
                raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
            model = _value(response, "model")
            if not isinstance(model, str) or not model.strip():
                raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
            return ModelResponse(
                provider=self.provider,
                model=model,
                response_text=text,
                usage=self.extract_token_usage(response),
                finish_reason=finish,
                provider_request_id=_value(response, "id"),
            )
        except AdapterError:
            raise
        except (ValidationError, TypeError, ValueError, AttributeError):
            raise AdapterError(AdapterErrorCode.INVALID_RESPONSE) from None
        except openai.OpenAIError as exc:
            raise _provider_error(exc) from None

    async def count_tokens(self, request: ModelRequest) -> TokenEstimate:
        try:
            async with AsyncOpenAI(
                api_key=self._api_key,
                base_url="https://api.openai.com/v1",
                organization="",
                project="",
                max_retries=0,
            ) as client:
                response = await client.responses.input_tokens.count(
                    model=request.model, input=self._input(request)
                )
            count = _value(response, "input_tokens")
            if count is None:
                raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
            return TokenEstimate(input_tokens=count, method="openai_native")
        except AdapterError:
            raise
        except (ValidationError, TypeError, ValueError, AttributeError):
            raise AdapterError(AdapterErrorCode.INVALID_RESPONSE) from None
        except openai.OpenAIError as exc:
            raise _provider_error(exc) from None


def register_openai(registry: Any) -> None:
    """Register a fresh tenant-bound adapter factory."""
    registry.register("openai", OpenAIAdapter)
