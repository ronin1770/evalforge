"""Network-free Gemini adapter coverage."""

import asyncio
from types import SimpleNamespace as Obj

import httpx
import pytest
from google.genai import errors, types
from pydantic import SecretStr

from app.model_adapters import (
    AdapterError,
    AdapterErrorCode,
    AdapterRegistry,
    AdapterRuntimeConfig,
    FinishReason,
    ModelRequest,
    execute_generation,
    execute_token_count,
    register_google,
)


class FakeModels:
    def __init__(self):
        self.calls = []
        self.response = Obj(
            candidates=[
                Obj(
                    finish_reason=types.FinishReason.STOP,
                    content=Obj(parts=[Obj(text="answer", thought=False)]),
                )
            ],
            prompt_feedback=None,
            model_version="gemini-result",
            response_id="id-1",
            usage_metadata=Obj(
                prompt_token_count=4,
                candidates_token_count=3,
                total_token_count=9,
                cached_content_token_count=2,
                thoughts_token_count=2,
            ),
        )
        self.count_response = Obj(total_tokens=7)
        self.error = None
        self.delay = 0

    async def generate_content(self, **kwargs):
        self.calls.append(("generate", kwargs))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return self.response

    async def count_tokens(self, **kwargs):
        self.calls.append(("count", kwargs))
        if self.error:
            raise self.error
        return self.count_response


class FakeAsyncClient:
    def __init__(self, models, clients):
        self.models = models
        self.closed = False
        clients.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        self.closed = True


@pytest.fixture
def fake(monkeypatch):
    models, clients, configs = FakeModels(), [], []

    def factory(**kwargs):
        configs.append(kwargs)
        return Obj(aio=FakeAsyncClient(models, clients))

    monkeypatch.setattr("app.model_adapters.google_adapter.genai.Client", factory)
    return models, clients, configs


def adapter(key="tenant-key", settings=None):
    registry = AdapterRegistry()
    register_google(registry)
    return registry.resolve(
        AdapterRuntimeConfig(
            provider=" GOOGLE ",
            credentials=SecretStr(key),
            settings=settings or {},
        )
    )


def request(**kwargs):
    return ModelRequest(model="gemini-selected", prompt="Question", **kwargs)


def test_generation_count_mapping_usage_and_cleanup(fake):
    models, clients, configs = fake
    instance = adapter()
    req = request(
        context="Reference", system_prompt="Rules", temperature=0, max_output_tokens=20
    )
    result = asyncio.run(execute_generation(instance, req))
    estimate = asyncio.run(execute_token_count(instance, req))
    assert result.response_text == "answer"
    assert result.model == "gemini-result" and result.provider_request_id == "id-1"
    assert (
        result.finish_reason == FinishReason.COMPLETED and result.latency_ms is not None
    )
    assert result.usage.model_dump() == dict(
        input_tokens=4,
        output_tokens=3,
        total_tokens=9,
        cached_input_tokens=2,
        cache_creation_tokens=None,
        reasoning_tokens=2,
        source="provider_reported",
    )
    assert estimate.input_tokens == 7 and estimate.method == "google_native"
    assert [name for name, _ in models.calls] == ["generate", "count"]
    generation, count = [args for _, args in models.calls]
    assert (
        generation["contents"]
        == count["contents"]
        == "Context:\nReference\n\nPrompt:\nQuestion"
    )
    assert (
        generation["config"].system_instruction
        == count["config"].system_instruction
        == "Rules"
    )
    assert generation["config"].temperature == 0
    assert generation["config"].max_output_tokens == 20
    assert all(client.closed for client in clients)
    assert len(clients) == 2
    assert all(
        c["api_key"] == "tenant-key"
        and c["vertexai"] is False
        and c["http_options"].retry_options.attempts == 1
        for c in configs
    )


def test_omitted_values_and_missing_zero_usage(fake):
    models, _, _ = fake
    result = asyncio.run(execute_generation(adapter(), request()))
    assert models.calls[0][1]["config"] is None
    assert result.usage.total_tokens == 9
    models.response.usage_metadata = Obj(
        prompt_token_count=0,
        candidates_token_count=0,
        total_token_count=None,
        cached_content_token_count=0,
        thoughts_token_count=None,
    )
    result = asyncio.run(execute_generation(adapter(), request()))
    assert result.usage.input_tokens == result.usage.output_tokens == 0
    assert result.usage.total_tokens is None and result.usage.reasoning_tokens is None
    models.response.usage_metadata = None
    assert (
        asyncio.run(execute_generation(adapter(), request())).usage.source
        == "unavailable"
    )


@pytest.mark.parametrize(
    "reason,expected",
    [
        (types.FinishReason.MAX_TOKENS, FinishReason.LENGTH_LIMIT),
        (types.FinishReason.SAFETY, FinishReason.CONTENT_FILTERED),
        (types.FinishReason.RECITATION, FinishReason.CONTENT_FILTERED),
        (types.FinishReason.OTHER, FinishReason.OTHER),
    ],
)
def test_finish_and_thought_filtering(fake, reason, expected):
    models, _, _ = fake
    models.response.candidates[0].finish_reason = reason
    models.response.candidates[0].content.parts = [
        Obj(text="private", thought=True),
        Obj(text="partial", thought=False),
    ]
    result = asyncio.run(execute_generation(adapter(), request()))
    assert result.finish_reason == expected and result.response_text == "partial"


def test_prompt_block_and_malformed(fake):
    models, _, _ = fake
    models.response.candidates = []
    models.response.prompt_feedback = Obj(block_reason=types.BlockedReason.SAFETY)
    result = asyncio.run(execute_generation(adapter(), request()))
    assert result.finish_reason == FinishReason.CONTENT_FILTERED
    assert result.response_text == ""
    models.response.prompt_feedback = None
    with pytest.raises(AdapterError) as raised:
        asyncio.run(execute_generation(adapter(), request()))
    assert raised.value.code == AdapterErrorCode.INVALID_RESPONSE
    models.response.candidates = [
        Obj(
            finish_reason=types.FinishReason.STOP,
            content=Obj(parts=[Obj(text="", thought=False)]),
        )
    ]
    with pytest.raises(AdapterError) as raised:
        asyncio.run(execute_generation(adapter(), request()))
    assert raised.value.code == AdapterErrorCode.INVALID_RESPONSE


def test_credentials_settings_and_errors(fake, monkeypatch):
    models, clients, configs = fake
    monkeypatch.setenv("GOOGLE_API_KEY", "environment-secret")
    with pytest.raises(AdapterError) as raised:
        adapter("")
    assert raised.value.code == AdapterErrorCode.AUTHENTICATION_ERROR
    with pytest.raises(AdapterError) as raised:
        adapter(settings={"tool": "unsupported"})
    assert raised.value.code == AdapterErrorCode.UNSUPPORTED_PARAMETER
    for status, expected in [
        (402, AdapterErrorCode.QUOTA_EXCEEDED),
        (401, AdapterErrorCode.AUTHENTICATION_ERROR),
        (403, AdapterErrorCode.PERMISSION_DENIED),
        (404, AdapterErrorCode.MODEL_NOT_FOUND),
        (429, AdapterErrorCode.RATE_LIMIT),
        (500, AdapterErrorCode.PROVIDER_UNAVAILABLE),
        (400, AdapterErrorCode.INVALID_REQUEST),
    ]:
        details = {"message": "tenant-key secret"}
        if status == 402:
            details["status"] = "RESOURCE_EXHAUSTED"
        models.error = errors.APIError(status, details)
        with pytest.raises(AdapterError) as raised:
            asyncio.run(execute_generation(adapter(), request()))
        assert raised.value.code == expected
        assert "tenant-key" not in str(raised.value)
        assert clients[-1].closed
    assert all(c["api_key"] == "tenant-key" for c in configs)


def test_timeout_cancellation_and_count_failure_cleanup(fake):
    models, clients, _ = fake
    models.delay = 0.05
    with pytest.raises(AdapterError) as raised:
        asyncio.run(execute_generation(adapter(), request(timeout_seconds=0.001)))
    assert raised.value.code == AdapterErrorCode.TIMEOUT
    assert clients[-1].closed

    async def cancel():
        task = asyncio.create_task(execute_generation(adapter(), request()))
        await asyncio.sleep(0.001)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel())
    assert clients[-1].closed
    models.error = errors.APIError(503, {"message": "secret"})
    with pytest.raises(AdapterError) as raised:
        asyncio.run(execute_token_count(adapter(), request(system_prompt="Rules")))
    assert raised.value.code == AdapterErrorCode.PROVIDER_UNAVAILABLE
    assert clients[-1].closed


def test_separate_tenant_keys_and_transport_errors(fake):
    models, clients, configs = fake
    first = adapter("first-key")
    second = adapter("second-key")
    asyncio.run(execute_generation(first, request()))
    asyncio.run(execute_generation(second, request()))
    assert [item["api_key"] for item in configs] == ["first-key", "second-key"]
    assert all(client.closed for client in clients)

    models.error = httpx.ConnectError("secret")
    with pytest.raises(AdapterError) as raised:
        asyncio.run(execute_generation(first, request()))
    assert raised.value.code == AdapterErrorCode.CONNECTION_ERROR
    assert "secret" not in str(raised.value)
    models.error = httpx.ReadTimeout("secret")
    with pytest.raises(AdapterError) as raised:
        asyncio.run(execute_token_count(second, request()))
    assert raised.value.code == AdapterErrorCode.TIMEOUT
    assert all(client.closed for client in clients)
