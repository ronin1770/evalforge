"""Deterministic, network-free adapter for tests and explicit local development."""

import asyncio

from app.model_adapters.contracts import (
    FinishReason,
    ModelRequest,
    ModelResponse,
    TokenUsage,
    build_messages,
)
from app.model_adapters.errors import AdapterError, AdapterErrorCode


class MockAdapter:
    provider = "mock"

    def __init__(
        self,
        *,
        response_text: str = "Mock response",
        usage: TokenUsage | None = None,
        delay_seconds: float = 0,
        error_code: AdapterErrorCode | None = None,
        finish_reason: FinishReason = FinishReason.COMPLETED,
    ) -> None:
        self.response_text = response_text
        self.usage = (
            usage if usage is not None else TokenUsage(input_tokens=2, output_tokens=2)
        )
        self.delay_seconds = delay_seconds
        self.error_code = error_code
        self.finish_reason = finish_reason

    async def generate(self, request: ModelRequest) -> ModelResponse:
        build_messages(request)
        if self.delay_seconds:
            await asyncio.sleep(self.delay_seconds)
        if self.error_code is not None:
            raise AdapterError(self.error_code)
        return ModelResponse(
            provider=self.provider,
            model=request.model,
            response_text=self.response_text,
            usage=self.usage,
            finish_reason=self.finish_reason,
        )
