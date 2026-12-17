"""Worker retry and terminal-outcome behavior without external provider calls."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

from app.core.config import Settings
from app.experiment_worker import Worker
from app.model_adapters.contracts import ModelResponse, TokenUsage
from app.model_adapters.errors import AdapterError, AdapterErrorCode


def test_retry_success_persists_success(monkeypatch):
    settings = Settings(
        worker_database_url="postgresql+psycopg://unused:unused@localhost/unused"
    )
    worker = Worker(settings)
    monkeypatch.setattr(worker, "_credential", lambda *_: "test-key")
    monkeypatch.setattr(worker, "_check_lease", lambda *_: None)
    attempt_numbers = iter((1, 2, 3))
    monkeypatch.setattr(worker, "_begin_attempt", lambda *_: next(attempt_numbers))
    monkeypatch.setattr(worker.registry, "resolve", lambda *_: object())
    calls = 0

    async def generate(_adapter, _request):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise AdapterError(AdapterErrorCode.RATE_LIMIT)
        return ModelResponse(
            provider="openai",
            model="test-model",
            response_text="ok",
            usage=TokenUsage(),
            latency_ms=1.5,
        )

    persisted = []
    monkeypatch.setattr("app.experiment_worker.execute_generation", generate)
    monkeypatch.setattr(
        worker, "_persist", lambda *args, **kwargs: persisted.append((args, kwargs))
    )
    tenant, run, token = uuid4(), uuid4(), uuid4()
    item = SimpleNamespace(id=uuid4(), prompt="test", context=None)
    model = SimpleNamespace(
        id=uuid4(),
        provider_configuration_id=uuid4(),
        provider_name="openai",
        model_name="test-model",
        parameters={},
    )
    asyncio.run(
        worker._combination(
            tenant,
            run,
            token,
            item,
            model,
            datetime.now(timezone.utc) + timedelta(minutes=1),
        )
    )
    assert calls == 2
    assert len(persisted) == 1
    assert persisted[0][0][-2].response_text == "ok"
    assert persisted[0][0][-1] is None


def test_permanent_error_is_not_retried(monkeypatch):
    settings = Settings(
        worker_database_url="postgresql+psycopg://unused:unused@localhost/unused"
    )
    worker = Worker(settings)
    monkeypatch.setattr(worker, "_credential", lambda *_: "test-key")
    monkeypatch.setattr(worker, "_check_lease", lambda *_: None)
    monkeypatch.setattr(worker, "_begin_attempt", lambda *_: 1)
    monkeypatch.setattr(worker.registry, "resolve", lambda *_: object())
    calls = 0

    async def generate(_adapter, _request):
        nonlocal calls
        calls += 1
        raise AdapterError(AdapterErrorCode.AUTHENTICATION_ERROR)

    persisted = []
    monkeypatch.setattr("app.experiment_worker.execute_generation", generate)
    monkeypatch.setattr(
        worker, "_persist", lambda *args, **kwargs: persisted.append((args, kwargs))
    )
    model = SimpleNamespace(
        id=uuid4(),
        provider_configuration_id=uuid4(),
        provider_name="openai",
        model_name="test-model",
        parameters={},
    )
    item = SimpleNamespace(id=uuid4(), prompt="test", context=None)
    asyncio.run(
        worker._combination(
            uuid4(),
            uuid4(),
            uuid4(),
            item,
            model,
            datetime.now(timezone.utc) + timedelta(minutes=1),
        )
    )
    assert calls == 1
    assert persisted[0][0][-3] == 1
    assert persisted[0][0][-1].code == AdapterErrorCode.AUTHENTICATION_ERROR


def test_recovered_exhausted_attempts_make_no_provider_call(monkeypatch):
    settings = Settings(
        worker_database_url="postgresql+psycopg://unused:unused@localhost/unused"
    )
    worker = Worker(settings)
    monkeypatch.setattr(worker, "_begin_attempt", lambda *_: -3)
    monkeypatch.setattr(
        worker,
        "_credential",
        lambda *_: (_ for _ in ()).throw(AssertionError("called")),
    )
    persisted = []
    monkeypatch.setattr(
        worker, "_persist", lambda *args, **kwargs: persisted.append((args, kwargs))
    )
    item = SimpleNamespace(id=uuid4(), prompt="test", context=None)
    model = SimpleNamespace(
        id=uuid4(),
        provider_configuration_id=uuid4(),
        provider_name="openai",
        model_name="test-model",
        parameters={},
    )
    asyncio.run(
        worker._combination(
            uuid4(),
            uuid4(),
            uuid4(),
            item,
            model,
            datetime.now(timezone.utc) + timedelta(minutes=1),
        )
    )
    assert persisted[0][0][-3] == 3
    assert persisted[0][0][-1].code == AdapterErrorCode.UNKNOWN_ERROR
    assert persisted[0][1] == {"exhausted": True}


def test_in_time_success_persists_after_deadline(monkeypatch):
    worker = Worker(
        Settings(
            worker_database_url="postgresql+psycopg://unused:unused@localhost/unused"
        )
    )
    monkeypatch.setattr(worker, "_begin_attempt", lambda *_: 1)
    monkeypatch.setattr(worker, "_check_lease", lambda *_: None)
    monkeypatch.setattr(worker, "_credential", lambda *_: "test-key")
    monkeypatch.setattr(worker.registry, "resolve", lambda *_: object())
    persisted = []
    monkeypatch.setattr(
        worker, "_persist", lambda *args, **kwargs: persisted.append(args) or True
    )
    deadline = datetime.now(timezone.utc) + timedelta(milliseconds=100)

    async def generate(*_):
        return ModelResponse(
            provider="openai", model="test", response_text="ok", usage=TokenUsage()
        )

    monkeypatch.setattr("app.experiment_worker.execute_generation", generate)
    item = SimpleNamespace(id=uuid4(), prompt="test", context=None)
    model = SimpleNamespace(
        id=uuid4(),
        provider_configuration_id=uuid4(),
        provider_name="openai",
        model_name="test",
        parameters={},
    )
    # The provider completes before the deadline. Persistence crosses it.
    original_persist = worker._persist

    def delayed_persist(*args, **kwargs):
        import time

        time.sleep(0.12)
        return original_persist(*args, **kwargs)

    monkeypatch.setattr(worker, "_persist", delayed_persist)
    asyncio.run(worker._combination(uuid4(), uuid4(), uuid4(), item, model, deadline))
    assert len(persisted) == 1


def test_oversized_retry_hint_stops_without_second_call(monkeypatch):
    worker = Worker(
        Settings(
            worker_database_url="postgresql+psycopg://unused:unused@localhost/unused"
        )
    )
    monkeypatch.setattr(worker, "_begin_attempt", lambda *_: 1)
    monkeypatch.setattr(worker, "_check_lease", lambda *_: None)
    monkeypatch.setattr(worker, "_credential", lambda *_: "test-key")
    monkeypatch.setattr(worker.registry, "resolve", lambda *_: object())
    calls = []
    persisted = []

    async def generate(*_):
        calls.append(1)
        raise AdapterError(AdapterErrorCode.RATE_LIMIT, retry_after_seconds=100)

    monkeypatch.setattr("app.experiment_worker.execute_generation", generate)
    monkeypatch.setattr(
        worker, "_persist", lambda *args, **kwargs: persisted.append(args) or True
    )
    item = SimpleNamespace(id=uuid4(), prompt="test", context=None)
    model = SimpleNamespace(
        id=uuid4(),
        provider_configuration_id=uuid4(),
        provider_name="openai",
        model_name="test",
        parameters={},
    )
    asyncio.run(
        worker._combination(
            uuid4(),
            uuid4(),
            uuid4(),
            item,
            model,
            datetime.now(timezone.utc) + timedelta(minutes=1),
        )
    )
    assert len(calls) == 1
    assert persisted[0][-1].code == AdapterErrorCode.RATE_LIMIT
