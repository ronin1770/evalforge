"""Provider retry metadata is parsed without exposing provider payloads."""

from datetime import datetime, timezone
from email.utils import format_datetime
from types import SimpleNamespace

from app.model_adapters.retry_hints import provider_retry_after, retry_after


def test_http_retry_after_values():
    now = datetime(2026, 12, 17, tzinfo=timezone.utc)
    assert retry_after("2.5") == 2.5
    assert (
        retry_after(format_datetime(now.replace(second=10), usegmt=True), now=now) == 10
    )
    for value in ("bad", "-1", "inf", "NaN", True, None):
        assert retry_after(value) is None


def test_provider_headers_and_gemini_retry_info():
    error = SimpleNamespace(response=SimpleNamespace(headers={"retry-after": "3"}))
    assert provider_retry_after(error) == 3
    milliseconds = SimpleNamespace(
        response=SimpleNamespace(headers={"retry-after-ms": "1500"})
    )
    assert provider_retry_after(milliseconds) == 1.5
    gemini = SimpleNamespace(
        details=[
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "1.5s"}
        ]
    )
    assert provider_retry_after(gemini) == 1.5
