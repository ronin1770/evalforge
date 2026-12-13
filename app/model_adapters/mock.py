"""Deterministic, network-free adapter for tests and explicit local development."""

import asyncio
import re
from typing import Any

from app.model_adapters.contracts import (
    FinishReason,
    ModelRequest,
    ModelResponse,
    TokenEstimate,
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
        self.usage = usage
        self.delay_seconds = delay_seconds
        self.error_code = error_code
        self.finish_reason = finish_reason

    @staticmethod
    def _count(text: str) -> int:
        return len(re.findall(r"\S+", text))

    async def count_tokens(self, request: ModelRequest) -> TokenEstimate:
        messages = build_messages(request)
        return TokenEstimate(
            input_tokens=sum(self._count(message.content) for message in messages),
            method="mock",
        )

    def extract_token_usage(self, provider_response: Any) -> TokenUsage:
        if self.usage is not None:
            return self.usage
        request, response_text = provider_response
        input_tokens = sum(
            self._count(message.content) for message in build_messages(request)
        )
        output_tokens = self._count(response_text)
        return TokenUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            source="simulated",
        )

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
            usage=self.extract_token_usage((request, self.response_text)),
            finish_reason=self.finish_reason,
        )
