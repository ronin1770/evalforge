"""Parse bounded, non-sensitive retry timing from provider error metadata."""

import math
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any


def retry_after(value: Any, *, now: datetime | None = None) -> float | None:
    """Accept HTTP delta seconds or an HTTP date; reject invalid hints."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        seconds = float(value)
    elif isinstance(value, str):
        try:
            seconds = float(value.strip())
        except ValueError:
            try:
                date = parsedate_to_datetime(value)
                if date.tzinfo is None:
                    return None
                seconds = (date - (now or datetime.now(timezone.utc))).total_seconds()
            except (TypeError, ValueError, IndexError, OverflowError):
                return None
    else:
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


def provider_retry_after(exc: Any) -> float | None:
    """Read only recognized response headers and Gemini RetryInfo metadata."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if headers is not None:
        value = headers.get("retry-after")
        parsed = retry_after(value)
        if parsed is not None:
            return parsed
        milliseconds = retry_after(headers.get("retry-after-ms"))
        if milliseconds is not None:
            return milliseconds / 1000
    details = getattr(exc, "details", None)
    if isinstance(details, dict):
        details = details.get("error", details)
        if isinstance(details, dict):
            details = details.get("details")
    if isinstance(details, list):
        for detail in details:
            if not isinstance(detail, dict):
                continue
            if not str(detail.get("@type", "")).endswith("google.rpc.RetryInfo"):
                continue
            delay = detail.get("retryDelay")
            if isinstance(delay, str) and delay.endswith("s"):
                return retry_after(delay[:-1])
    return None
