"""Mocked OpenAI Responses and tenant configuration coverage."""

import asyncio
from types import SimpleNamespace as NS
from uuid import uuid4

import httpx
import openai
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from app.core.config import Settings
from app.core.exceptions import ApplicationError
from app.db.models import ModelProvider, ProviderConfiguration
from app.model_adapters import (
    AdapterError,
    AdapterErrorCode,
    AdapterRegistry,
    AdapterRuntimeConfig,
    FinishReason,
    ModelRequest,
    OpenAIAdapter,
    execute_generation,
    execute_token_count,
    register_openai,
    resolve_provider_configuration,
)


class FakeClient:
    calls = []
    response = None
    count_response = NS(input_tokens=4)
    failure = None
    closed = 0

    def __init__(self, **kwargs):
        self.calls.append(("init", kwargs))
        self.responses = NS(
            create=self.create,
            input_tokens=NS(count=self.count),
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        type(self).closed += 1

    async def create(self, **kwargs):
        self.calls.append(("create", kwargs))
        if self.failure:
            raise self.failure
        return self.response

    async def count(self, **kwargs):
        self.calls.append(("count", kwargs))
        if self.failure:
            raise self.failure
        return self.count_response


@pytest.fixture(autouse=True)
def fake_sdk(monkeypatch):
    FakeClient.calls = []
    FakeClient.closed = 0
    FakeClient.failure = None
    FakeClient.response = response()
    FakeClient.count_response = NS(input_tokens=4)
    monkeypatch.setattr("app.model_adapters.openai_adapter.AsyncOpenAI", FakeClient)


def response(status="completed", contents=None, reason=None, usage=None):
    if contents is None:
        contents = [NS(type="output_text", text="answer")]
    if usage is None:
        usage = NS(
            input_tokens=3,
            output_tokens=2,
            total_tokens=5,
            input_tokens_details=NS(cached_tokens=0),
            output_tokens_details=NS(reasoning_tokens=1),
        )
    return NS(
        status=status,
        incomplete_details=NS(reason=reason),
        output=[NS(type="message", content=contents)],
        model="returned-model",
        id="resp_123",
        usage=usage,
    )


def adapter():
    return OpenAIAdapter(
        AdapterRuntimeConfig(provider="openai", credentials=SecretStr("tenant-key"))
    )


def test_registration_generation_payload_and_usage():
    registry = AdapterRegistry()
    register_openai(registry)
    instance = registry.resolve(
        AdapterRuntimeConfig(provider="openai", credentials=SecretStr("tenant-key"))
    )
    assert isinstance(instance, OpenAIAdapter)
    request = ModelRequest(
        model="selected-model",
        prompt="Hello",
        context="ctx",
        system_prompt="Rules",
        temperature=0,
        max_output_tokens=30,
    )
    result = asyncio.run(execute_generation(instance, request))
    assert result.response_text == "answer"
    assert result.model == "returned-model"
    assert result.provider_request_id == "resp_123"
    assert result.finish_reason == FinishReason.COMPLETED
    assert result.usage.model_dump() == dict(
        input_tokens=3,
        output_tokens=2,
        total_tokens=5,
        cached_input_tokens=0,
        cache_creation_tokens=None,
        reasoning_tokens=1,
        source="provider_reported",
    )
    assert result.latency_ms is not None
    assert FakeClient.calls == [
        (
            "init",
            {
                "api_key": "tenant-key",
                "base_url": "https://api.openai.com/v1",
                "organization": "",
                "project": "",
                "max_retries": 0,
            },
        ),
        (
            "create",
            {
                "model": "selected-model",
                "input": [
                    {"role": "system", "content": "Rules"},
                    {"role": "user", "content": "Context:\nctx\n\nPrompt:\nHello"},
                ],
                "store": False,
                "stream": False,
                "temperature": 0,
                "max_output_tokens": 30,
            },
        ),
    ]
    assert FakeClient.closed == 1


def test_count_independent_equivalent_input_and_omitted_settings():
    request = ModelRequest(model="m", prompt="p", temperature=1, max_output_tokens=9)
    instance = adapter()
    count = asyncio.run(execute_token_count(instance, request))
    assert count.input_tokens == 4 and count.method == "openai_native"
    assert FakeClient.calls[1] == (
        "count",
        {"model": "m", "input": [{"role": "user", "content": "p"}]},
    )
    assert FakeClient.closed == 1
    asyncio.run(execute_generation(instance, request))
    assert [item[0] for item in FakeClient.calls].count("count") == 1


@pytest.mark.parametrize(
    "status,reason,parts,expected",
    [
        (
            "completed",
            None,
            [NS(type="refusal", refusal="cannot help")],
            FinishReason.CONTENT_FILTERED,
        ),
        (
            "incomplete",
            "max_output_tokens",
            [NS(type="output_text", text="partial")],
            FinishReason.LENGTH_LIMIT,
        ),
        (
            "incomplete",
            "content_filter",
            [NS(type="output_text", text="partial")],
            FinishReason.CONTENT_FILTERED,
        ),
        (
            "incomplete",
            "other",
            [NS(type="output_text", text="partial")],
            FinishReason.OTHER,
        ),
    ],
)
def test_finish_reasons_preserve_text(status, reason, parts, expected):
    FakeClient.response = response(status=status, reason=reason, contents=parts)
    result = asyncio.run(
        execute_generation(adapter(), ModelRequest(model="m", prompt="p"))
    )
    assert result.finish_reason == expected
    assert result.response_text == (
        "cannot help" if parts[0].type == "refusal" else "partial"
    )
    assert result.provider_request_id == "resp_123"
    assert result.usage.total_tokens == 5


def test_partial_usage_and_invalid_response():
    FakeClient.response = response(
        usage=NS(
            input_tokens=0,
            output_tokens=0,
            total_tokens=None,
            input_tokens_details=None,
            output_tokens_details=None,
        )
    )
    result = asyncio.run(
        execute_generation(adapter(), ModelRequest(model="m", prompt="p"))
    )
    assert result.usage.total_tokens == 0
    assert result.usage.cached_input_tokens is None
    FakeClient.response = response(usage=None)
    FakeClient.response.usage = None
    assert (
        asyncio.run(
            execute_generation(adapter(), ModelRequest(model="m", prompt="p"))
        ).usage.source
        == "unavailable"
    )
    FakeClient.response = response(contents=[])
    with pytest.raises(AdapterError) as raised:
        asyncio.run(execute_generation(adapter(), ModelRequest(model="m", prompt="p")))
    assert raised.value.code == AdapterErrorCode.INVALID_RESPONSE
    FakeClient.response = response(status="failed")
    with pytest.raises(AdapterError) as raised:
        asyncio.run(execute_generation(adapter(), ModelRequest(model="m", prompt="p")))
    assert raised.value.code == AdapterErrorCode.PROVIDER_UNAVAILABLE


@pytest.mark.parametrize(
    "exception,code",
    [
        (
            openai.AuthenticationError(
                "secret",
                response=httpx.Response(
                    401, request=httpx.Request("POST", "https://api.openai.com")
                ),
                body=None,
            ),
            AdapterErrorCode.AUTHENTICATION_ERROR,
        ),
        (
            openai.PermissionDeniedError(
                "secret",
                response=httpx.Response(
                    403, request=httpx.Request("POST", "https://api.openai.com")
                ),
                body=None,
            ),
            AdapterErrorCode.PERMISSION_DENIED,
        ),
        (
            openai.RateLimitError(
                "secret",
                response=httpx.Response(
                    429, request=httpx.Request("POST", "https://api.openai.com")
                ),
                body={"code": "insufficient_quota"},
            ),
            AdapterErrorCode.QUOTA_EXCEEDED,
        ),
        (
            openai.RateLimitError(
                "secret",
                response=httpx.Response(
                    429, request=httpx.Request("POST", "https://api.openai.com")
                ),
                body={"code": "rate_limit_exceeded"},
            ),
            AdapterErrorCode.RATE_LIMIT,
        ),
        (
            openai.NotFoundError(
                "secret",
                response=httpx.Response(
                    404, request=httpx.Request("POST", "https://api.openai.com")
                ),
                body=None,
            ),
            AdapterErrorCode.MODEL_NOT_FOUND,
        ),
        (
            openai.APIConnectionError(
                request=httpx.Request("POST", "https://api.openai.com")
            ),
            AdapterErrorCode.CONNECTION_ERROR,
        ),
    ],
)
def test_safe_errors_for_both_operations(exception, code):
    FakeClient.failure = exception
    for operation in (execute_generation, execute_token_count):
        with pytest.raises(AdapterError) as raised:
            asyncio.run(operation(adapter(), ModelRequest(model="m", prompt="p")))
        assert raised.value.code == code
        assert "secret" not in str(raised.value)
    assert FakeClient.closed == 2


def test_missing_credentials_and_unsupported_configuration():
    with pytest.raises(AdapterError) as raised:
        OpenAIAdapter(AdapterRuntimeConfig(provider="openai"))
    assert raised.value.code == AdapterErrorCode.AUTHENTICATION_ERROR
    with pytest.raises(AdapterError) as raised:
        OpenAIAdapter(
            AdapterRuntimeConfig(
                provider="openai",
                credentials=SecretStr("key"),
                settings={"base_url": "other"},
            )
        )
    assert raised.value.code == AdapterErrorCode.UNSUPPORTED_PARAMETER


def test_tenant_configuration_resolver_isolation(monkeypatch):
    tenant_a, tenant_b, config_a, config_b, user = [uuid4() for _ in range(5)]
    settings = Settings(
        provider_credential_encryption_key=Fernet.generate_key().decode()
    )
    provider = ModelProvider(id=uuid4(), name="openai")
    first = ProviderConfiguration(
        id=config_a,
        tenant_id=tenant_a,
        provider_id=provider.id,
        name="a",
        model="m",
        settings={},
    )
    second = ProviderConfiguration(
        id=config_b,
        tenant_id=tenant_b,
        provider_id=provider.id,
        name="b",
        model="m",
        settings={},
    )
    first.set_credentials("key-a", settings)
    second.set_credentials("key-b", settings)
    seen = []

    class SessionStub:
        def scalar(self, query):
            seen.append(str(query))
            if "model_providers" in str(query):
                return provider.name
            if "provider_configurations" in str(query):
                return (
                    first
                    if "provider_configurations.id =" in str(query)
                    and "provider_configurations.tenant_id =" in str(query)
                    and query.compile().params.get("id_1") == config_a
                    and query.compile().params.get("tenant_id_1") == tenant_a
                    else None
                )
            return None

    monkeypatch.setattr(
        "app.model_adapters.configuration.require_tenant",
        lambda session, user_id, tenant_id, **kwargs: NS(tenant_id=tenant_id),
    )
    session = SessionStub()
    resolved = resolve_provider_configuration(
        session,
        user_id=user,
        tenant_id=tenant_a,
        configuration_id=config_a,
        settings=settings,
    )
    assert resolved.credentials.get_secret_value() == "key-a"
    assert resolved.provider == "openai"
    assert resolved.model == "m"
    with pytest.raises(ApplicationError) as raised:
        resolve_provider_configuration(
            session,
            user_id=user,
            tenant_id=tenant_b,
            configuration_id=config_a,
            settings=settings,
        )
    assert raised.value.status_code == 404
    assert "tenant_id" in seen[0]


def test_resolver_denied_before_credential_access(monkeypatch):
    class SessionStub:
        def scalar(self, query):
            pytest.fail("configuration queried before tenant authorization")

    def deny(*args, **kwargs):
        raise ApplicationError(
            "Tenant not found.", code="tenant_not_found", status_code=404
        )

    monkeypatch.setattr("app.model_adapters.configuration.require_tenant", deny)
    with pytest.raises(ApplicationError) as raised:
        resolve_provider_configuration(
            SessionStub(),
            user_id=uuid4(),
            tenant_id=uuid4(),
            configuration_id=uuid4(),
            settings=Settings(),
        )
    assert raised.value.code == "tenant_not_found"


def test_cancellation_closes_client(monkeypatch):
    class SlowClient(FakeClient):
        async def create(self, **kwargs):
            await asyncio.sleep(10)

    monkeypatch.setattr("app.model_adapters.openai_adapter.AsyncOpenAI", SlowClient)
    SlowClient.closed = 0

    async def scenario():
        task = asyncio.create_task(
            execute_generation(adapter(), ModelRequest(model="m", prompt="p"))
        )
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert SlowClient.closed == 1
