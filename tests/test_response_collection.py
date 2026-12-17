"""P2-12 normalized outcome and recovery boundary checks."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.exceptions import ApplicationError
from app.experiment_worker import (
    MAX_RESPONSE_BYTES,
    LeaseLost,
    Worker,
    _validated_outcome,
)
from app.model_adapters.contracts import FinishReason, TokenUsage
from app.model_adapters.errors import AdapterError, AdapterErrorCode
from app.tenancy import experiment_runs as result_service


def _response(**updates):
    fields = dict(
        response_text="ok",
        usage=TokenUsage(),
        latency_ms=1.25,
        finish_reason=FinishReason.COMPLETED,
        provider_request_id="req-1",
    )
    fields.update(updates)
    return SimpleNamespace(**fields)


def test_success_null_usage_and_safe_id():
    outcome = _validated_outcome(_response(), None)
    assert outcome["status"] == "completed"
    assert outcome["response_text"] == "ok"
    assert outcome["input_tokens"] is None
    assert outcome["total_tokens"] is None
    assert outcome["latency_ms"] == 1
    assert outcome["provider_response_id"] == "req-1"
    assert (
        _validated_outcome(_response(provider_request_id="Bearer secret"), None)[
            "provider_response_id"
        ]
        is None
    )
    assert (
        _validated_outcome(_response(provider_request_id="x" * 256), None)[
            "provider_response_id"
        ]
        is None
    )
    assert (
        _validated_outcome(
            None, AdapterError(AdapterErrorCode.TIMEOUT, provider_request_id="bad id")
        )["provider_response_id"]
        is None
    )


def test_invalid_metrics_and_oversized_response():
    for latency in (-1, float("nan"), 2147483648):
        with pytest.raises(ValueError, match="latency"):
            _validated_outcome(_response(latency_ms=latency), None)
    for count in (-1, 1.5, 2147483648):
        with pytest.raises(ValueError, match="input_tokens"):
            _validated_outcome(
                _response(
                    usage=SimpleNamespace(
                        input_tokens=count, output_tokens=None, total_tokens=None
                    )
                ),
                None,
            )
    outcome = _validated_outcome(
        _response(response_text="é" * (MAX_RESPONSE_BYTES // 2 + 1)), None
    )
    assert outcome["status"] == "failed"
    assert outcome["response_text"] is None
    assert outcome["error_code"] == "invalid_response"
    assert outcome["error_message"] == "The provider returned an invalid response."


def test_exhausted_message_is_fixed():
    outcome = _validated_outcome(
        None, AdapterError(AdapterErrorCode.UNKNOWN_ERROR), exhausted=True
    )
    assert outcome["error_code"] == "unknown_error"
    assert (
        outcome["error_message"]
        == "Execution attempt exhausted without a committed provider outcome."
    )


def test_expired_deadline_does_not_create_result(monkeypatch):
    worker = Worker(
        Settings(
            worker_database_url="postgresql+psycopg://unused:unused@localhost/unused"
        )
    )
    monkeypatch.setattr(
        worker, "_begin_attempt", lambda *_: pytest.fail("reserved after deadline")
    )
    monkeypatch.setattr(
        worker, "_persist", lambda *_, **__: pytest.fail("fabricated response")
    )
    item = SimpleNamespace(id=uuid4())
    model = SimpleNamespace(id=uuid4())
    asyncio.run(
        worker._combination(
            uuid4(),
            uuid4(),
            uuid4(),
            item,
            model,
            datetime.now(timezone.utc) - timedelta(seconds=1),
        )
    )


def test_result_query_scopes_filters_and_pages(monkeypatch):
    tenant, run, experiment, item, model, result = (uuid4() for _ in range(6))
    monkeypatch.setattr(result_service, "get_run", lambda *args: object())

    class Session:
        def execute(self, query):
            statement = str(query.compile(compile_kwargs={"literal_binds": True}))
            for value in (tenant, run, item, model, result):
                assert value.hex in statement
            assert "model_responses.status = 'failed'" in statement
            assert "LIMIT 5 OFFSET 2" in statement
            return []

    context = SimpleNamespace(tenant_id=tenant)
    assert (
        result_service.list_results(
            Session(),
            context,
            experiment,
            run,
            5,
            2,
            dataset_item_id=item,
            experiment_model_id=model,
            status="failed",
            result_id=result,
        )
        == []
    )


def test_result_route_and_authentication(client):
    routes = client.get("/openapi.json").json()["paths"]
    base = (
        "/api/v1/tenants/{tenant_id}/experiments/{experiment_id}/runs/{run_id}/results"
    )
    assert base in routes
    assert base + "/{result_id}" in routes
    parameters = {p["name"] for p in routes[base]["get"]["parameters"]}
    assert {
        "dataset_item_id",
        "experiment_model_id",
        "status",
        "limit",
        "offset",
    } <= parameters
    path = (
        base.replace("{tenant_id}", str(uuid4()))
        .replace("{experiment_id}", str(uuid4()))
        .replace("{run_id}", str(uuid4()))
    )
    assert client.get(path + "/" + str(uuid4())).status_code == 401


def test_stale_lease_and_terminal_replay_do_not_write(monkeypatch):
    worker = Worker(
        Settings(
            worker_database_url="postgresql+psycopg://unused:unused@localhost/unused"
        )
    )

    class Session:
        status = "completed"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def scalar(self, *_):
            return self

        def commit(self):
            pytest.fail("result changed")

    monkeypatch.setattr(worker, "_session", lambda *_: Session())
    monkeypatch.setattr(
        worker, "_owned", lambda *_, **__: (_ for _ in ()).throw(LeaseLost())
    )
    args = (uuid4(), uuid4(), uuid4(), uuid4(), uuid4(), 1, _response(), None)
    with pytest.raises(LeaseLost):
        worker._persist(*args)
    monkeypatch.setattr(worker, "_owned", lambda *_, **__: object())
    worker._persist(*args)


def test_guessed_result_id_returns_not_found(monkeypatch):
    monkeypatch.setattr(result_service, "get_run", lambda *args: object())

    class Session:
        def execute(self, *_):
            return []

    with pytest.raises(ApplicationError) as caught:
        result_service.get_result(
            Session(), SimpleNamespace(tenant_id=uuid4()), uuid4(), uuid4(), uuid4()
        )
    assert caught.value.status_code == 404
