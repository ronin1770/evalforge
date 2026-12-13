"""Network-free Anthropic adapter behavior."""

import asyncio
from types import SimpleNamespace as Obj

import pytest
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
    register_anthropic,
)


class FakeMessages:
    def __init__(self):
        self.calls = []
        self.response = Obj(
            content=[
                Obj(type="text", text="one"),
                Obj(type="tool_use"),
                Obj(type="text", text="two"),
            ],
            stop_reason="end_turn",
            model="claude-test",
            id="msg-1",
            usage=Obj(
                input_tokens=3,
                output_tokens=4,
                cache_creation_input_tokens=2,
                cache_read_input_tokens=5,
            ),
        )
        self.error = None

    async def create(self, **kwargs):
        self.calls.append(("create", kwargs))
        if self.error:
            raise self.error
        return self.response

    async def count_tokens(self, **kwargs):
        self.calls.append(("count", kwargs))
        return Obj(input_tokens=10)


class FakeClient:
    def __init__(self, messages, **kwargs):
        self.messages = messages
        self.kwargs = kwargs
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        self.closed = True


@pytest.fixture
def fake(monkeypatch):
    messages = FakeMessages()
    clients = []

    def factory(**kwargs):
        client = FakeClient(messages, **kwargs)
        clients.append(client)
        return client

    monkeypatch.setattr(
        "app.model_adapters.anthropic_adapter.anthropic.AsyncAnthropic", factory
    )
    return messages, clients


def adapter(key="tenant-key"):
    registry = AdapterRegistry()
    register_anthropic(registry)
    return registry.resolve(
        AdapterRuntimeConfig(provider=" ANTHROPIC ", credentials=SecretStr(key))
    )


def request(**kwargs):
    return ModelRequest(
        model="claude-test", prompt="Question", max_output_tokens=20, **kwargs
    )


def test_mapping_usage_count_and_cleanup(fake):
    messages, clients = fake
    model = adapter()
    req = request(context="Reference", system_prompt="Instructions")
    response = asyncio.run(execute_generation(model, req))
    estimate = asyncio.run(execute_token_count(model, req))
    assert messages.calls == [
        (
            "create",
            {
                "model": "claude-test",
                "max_tokens": 20,
                "system": "Instructions",
                "messages": [
                    {
                        "role": "user",
                        "content": "Context:\nReference\n\nPrompt:\nQuestion",
                    }
                ],
            },
        ),
        (
            "count",
            {
                "model": "claude-test",
                "system": "Instructions",
                "messages": [
                    {
                        "role": "user",
                        "content": "Context:\nReference\n\nPrompt:\nQuestion",
                    }
                ],
            },
        ),
    ]
    assert response.response_text == "onetwo"
    assert response.model == "claude-test" and response.provider_request_id == "msg-1"
    assert response.usage.input_tokens == 10 and response.usage.total_tokens == 14
    assert response.usage.cached_input_tokens == 5
    assert response.usage.cache_creation_tokens == 2
    assert response.latency_ms is not None
    assert estimate.input_tokens == 10 and estimate.method == "anthropic_native"
    assert len(clients) == 2 and all(c.closed for c in clients)
    assert all(
        c.kwargs == {"api_key": "tenant-key", "max_retries": 0, "timeout": 60.0}
        for c in clients
    )


def test_absent_context_and_required_settings(fake):
    messages, clients = fake
    model = adapter()
    asyncio.run(execute_generation(model, request()))
    assert messages.calls[0][1]["messages"] == [{"role": "user", "content": "Question"}]
    assert "system" not in messages.calls[0][1]
    for req, code in [
        (ModelRequest(model="m", prompt="p"), AdapterErrorCode.INVALID_REQUEST),
        (request(temperature=0.5), AdapterErrorCode.UNSUPPORTED_PARAMETER),
    ]:
        with pytest.raises(AdapterError) as raised:
            asyncio.run(execute_generation(model, req))
        assert raised.value.code == code
    assert len(clients) == 1


def test_finish_and_missing_usage(fake):
    messages, _ = fake
    model = adapter()
    for reason, expected in [
        ("max_tokens", FinishReason.LENGTH_LIMIT),
        ("refusal", FinishReason.CONTENT_FILTERED),
        ("tool_use", FinishReason.TOOL_CALL),
        ("pause_turn", FinishReason.OTHER),
        ("unexpected", FinishReason.UNKNOWN),
    ]:
        messages.response.stop_reason = reason
        messages.response.content = [Obj(type="tool_use")]
        messages.response.usage = None
        result = asyncio.run(execute_generation(model, request()))
        assert result.finish_reason == expected and result.response_text == ""
        assert result.usage.total_tokens is None
    messages.response.stop_reason = "end_turn"
    with pytest.raises(AdapterError) as raised:
        asyncio.run(execute_generation(model, request()))
    assert raised.value.code == AdapterErrorCode.INVALID_RESPONSE


def test_missing_credentials_and_provider_error(fake):
    messages, clients = fake
    with pytest.raises(AdapterError) as raised:
        adapter("")
    assert raised.value.code == AdapterErrorCode.AUTHENTICATION_ERROR
    import anthropic
    import httpx

    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    messages.error = anthropic.RateLimitError(
        "sensitive body", response=httpx.Response(429, request=req), body=None
    )
    with pytest.raises(AdapterError) as raised:
        asyncio.run(execute_generation(adapter(), request()))
    assert raised.value.code == AdapterErrorCode.RATE_LIMIT
    assert raised.value.retryable
    assert "sensitive" not in str(raised.value)
    assert clients[-1].closed


@pytest.mark.parametrize(
    ("status", "code", "retryable"),
    [
        (400, AdapterErrorCode.INVALID_REQUEST, False),
        (401, AdapterErrorCode.AUTHENTICATION_ERROR, False),
        (403, AdapterErrorCode.PERMISSION_DENIED, False),
        (404, AdapterErrorCode.MODEL_NOT_FOUND, False),
        (413, AdapterErrorCode.INVALID_REQUEST, False),
        (429, AdapterErrorCode.RATE_LIMIT, True),
        (500, AdapterErrorCode.PROVIDER_UNAVAILABLE, True),
        (529, AdapterErrorCode.PROVIDER_UNAVAILABLE, True),
    ],
)
def test_http_error_mapping(fake, status, code, retryable):
    import anthropic
    import httpx

    messages, _ = fake
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx.Response(status, request=req, headers={"request-id": "req-1"})
    error_type = {
        400: anthropic.BadRequestError,
        401: anthropic.AuthenticationError,
        403: anthropic.PermissionDeniedError,
        404: anthropic.NotFoundError,
        413: anthropic.ContentTooLargeError,
        429: anthropic.RateLimitError,
        500: anthropic.InternalServerError,
        529: anthropic.OverloadedError,
    }[status]
    messages.error = error_type("secret", response=response, body=None)
    with pytest.raises(AdapterError) as raised:
        asyncio.run(execute_generation(adapter(), request()))
    assert raised.value.code == code
    assert raised.value.retryable is retryable
    assert raised.value.provider_request_id == "req-1"
    assert "secret" not in str(raised.value)
