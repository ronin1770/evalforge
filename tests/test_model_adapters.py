"""Provider-independent adapter contracts and execution tests."""

import asyncio
import math
import time

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.model_adapters import (
    AdapterError,
    AdapterErrorCode,
    AdapterRegistry,
    AdapterRegistryError,
    AdapterRuntimeConfig,
    FinishReason,
    MockAdapter,
    ModelRequest,
    ModelResponse,
    TokenUsage,
    build_messages,
    execute_generation,
)


def run(adapter: MockAdapter, request: ModelRequest | None = None) -> ModelResponse:
    return asyncio.run(
        execute_generation(adapter, request or ModelRequest(model="test", prompt="Hi"))
    )


def test_request_validation_and_exact_messages() -> None:
    request = ModelRequest(
        model=" test ",
        prompt="  Hello \n",
        context=" A\nB ",
        system_prompt=" Do it ",
        temperature=0,
        max_output_tokens=1,
    )
    assert [(m.role, m.content) for m in build_messages(request)] == [
        ("system", " Do it "),
        ("user", "Context:\n A\nB \n\nPrompt:\n  Hello \n"),
    ]
    blank = ModelRequest(model="m", prompt="p", context=" \t", system_prompt="\n")
    assert blank.context is None and blank.system_prompt is None
    assert [(m.role, m.content) for m in build_messages(blank)] == [("user", "p")]
    for field, value in [
        ("model", " "),
        ("prompt", "\t"),
        ("temperature", -0.1),
        ("temperature", 2.1),
        ("temperature", math.inf),
        ("temperature", True),
        ("timeout_seconds", 0),
        ("timeout_seconds", math.nan),
        ("timeout_seconds", True),
        ("max_output_tokens", 0),
        ("max_output_tokens", 1.5),
        ("max_output_tokens", True),
    ]:
        with pytest.raises(ValidationError):
            ModelRequest.model_validate({"model": "m", "prompt": "p", field: value})
    assert ModelRequest(model="m", prompt="p", temperature=2).temperature == 2


def test_usage_and_response_validation() -> None:
    assert TokenUsage(input_tokens=0, output_tokens=3).total_tokens == 3
    assert TokenUsage(input_tokens=2, total_tokens=10).total_tokens == 10
    assert TokenUsage().model_dump() == {
        "input_tokens": None,
        "output_tokens": None,
        "total_tokens": None,
    }
    for value in (-1, True, 1.5):
        with pytest.raises(ValidationError):
            TokenUsage(input_tokens=value)
    with pytest.raises(ValidationError):
        ModelResponse(provider="mock", model="m", response_text="", latency_ms=-1)
    assert (
        ModelResponse(provider="mock", model="m", response_text="").latency_ms is None
    )


def test_registry_normalization_fresh_instances_and_identity() -> None:
    registry = AdapterRegistry()
    registry.register(" Mock ", lambda config: MockAdapter())
    config = AdapterRuntimeConfig(provider=" MOCK ")
    assert registry.resolve(config) is not registry.resolve(config)
    with pytest.raises(AdapterRegistryError, match="already registered"):
        registry.register("mock", lambda config: MockAdapter())
    with pytest.raises(AdapterRegistryError, match="Unknown provider"):
        registry.resolve(AdapterRuntimeConfig(provider="missing"))
    with pytest.raises(AdapterRegistryError):
        registry.register(" ", lambda config: MockAdapter())
    mismatch = AdapterRegistry()
    mismatch.register("openai", lambda config: MockAdapter())
    with pytest.raises(AdapterRegistryError, match="another provider"):
        mismatch.resolve(AdapterRuntimeConfig(provider="openai"))


def test_mock_success_usage_and_finish_reason() -> None:
    response = run(MockAdapter(response_text=""))
    assert response.response_text == ""
    assert response.usage.total_tokens == 4
    assert response.finish_reason == FinishReason.COMPLETED
    assert response.latency_ms is not None and response.latency_ms >= 0
    assert run(MockAdapter(usage=TokenUsage())).usage.total_tokens is None
    partial = run(MockAdapter(usage=TokenUsage(input_tokens=1)))
    assert partial.usage.input_tokens == 1 and partial.usage.total_tokens is None
    assert (
        run(MockAdapter(finish_reason=FinishReason.LENGTH_LIMIT)).finish_reason
        == FinishReason.LENGTH_LIMIT
    )


@pytest.mark.parametrize("code", list(AdapterErrorCode))
def test_all_mock_errors_are_normalized(code: AdapterErrorCode) -> None:
    with pytest.raises(AdapterError) as raised:
        run(MockAdapter(error_code=code))
    assert raised.value.code == code
    assert "secret" not in str(raised.value)
    assert raised.value.retryable is (
        code
        in {
            AdapterErrorCode.RATE_LIMIT,
            AdapterErrorCode.TIMEOUT,
            AdapterErrorCode.CONNECTION_ERROR,
            AdapterErrorCode.PROVIDER_UNAVAILABLE,
        }
    )


def test_common_deadline_and_native_timeout() -> None:
    with pytest.raises(AdapterError) as raised:
        run(
            MockAdapter(delay_seconds=0.1),
            ModelRequest(model="m", prompt="p", timeout_seconds=0.001),
        )
    assert raised.value.code == AdapterErrorCode.TIMEOUT

    class NativeTimeout(MockAdapter):
        async def generate(self, request: ModelRequest) -> ModelResponse:
            raise TimeoutError("provider details")

    with pytest.raises(AdapterError) as raised:
        run(NativeTimeout())
    assert raised.value.code == AdapterErrorCode.TIMEOUT
    assert "provider details" not in str(raised.value)


def test_external_cancellation_propagates() -> None:
    async def scenario() -> None:
        task = asyncio.create_task(
            execute_generation(
                MockAdapter(delay_seconds=10), ModelRequest(model="m", prompt="p")
            )
        )
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())


def test_executor_owns_latency_and_includes_normalization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    ticks = iter((10.0, 10.025))

    def clock() -> float:
        events.append("clock")
        return next(ticks)

    original_validate = ModelResponse.model_validate

    def validate(value: object) -> ModelResponse:
        events.append("normalize")
        return original_validate(value)

    monkeypatch.setattr(time, "perf_counter", clock)
    monkeypatch.setattr(ModelResponse, "model_validate", validate)
    response = run(MockAdapter())
    assert response.latency_ms == pytest.approx(25)
    assert events == ["clock", "normalize", "clock"]
    direct = asyncio.run(MockAdapter().generate(ModelRequest(model="m", prompt="p")))
    assert direct.latency_ms is None


def test_configurable_default_timeout() -> None:
    assert Settings().model_adapter_timeout_seconds > 0
    for value in (0, -1, "nan", "inf", True):
        with pytest.raises(ValidationError):
            Settings(model_adapter_timeout_seconds=value)
