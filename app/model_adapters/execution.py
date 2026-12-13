"""Common generation deadline and authoritative latency measurement."""

import asyncio
import time

from pydantic import ValidationError

from app.core.config import get_settings
from app.model_adapters.contracts import ModelRequest, ModelResponse, TokenEstimate
from app.model_adapters.errors import AdapterError, AdapterErrorCode
from app.model_adapters.registry import ModelAdapter, normalize_provider


async def execute_token_count(
    adapter: ModelAdapter, request: ModelRequest
) -> TokenEstimate:
    """Count independently, using the generation deadline and safe error mapping."""
    deadline = request.timeout_seconds
    if deadline is None:
        deadline = get_settings().model_adapter_timeout_seconds
    try:
        estimate = await asyncio.wait_for(
            adapter.count_tokens(request), timeout=deadline
        )
        return TokenEstimate.model_validate(estimate)
    except asyncio.CancelledError:
        raise
    except (asyncio.TimeoutError, TimeoutError):
        raise AdapterError(AdapterErrorCode.TIMEOUT) from None
    except ValidationError:
        raise AdapterError(AdapterErrorCode.INVALID_RESPONSE) from None
    except AdapterError:
        raise
    except Exception:
        raise AdapterError(AdapterErrorCode.UNKNOWN_ERROR) from None


async def execute_generation(
    adapter: ModelAdapter, request: ModelRequest
) -> ModelResponse:
    """Invoke one adapter with a deadline; never swallow external cancellation."""
    deadline = request.timeout_seconds
    if deadline is None:
        deadline = get_settings().model_adapter_timeout_seconds
    started = time.perf_counter()

    async def invoke_and_normalize() -> ModelResponse:
        response = await adapter.generate(request)
        # Validate the normalized provider result inside the measured interval.
        response = ModelResponse.model_validate(response)
        if response.latency_ms is not None:
            raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
        if normalize_provider(response.provider) != normalize_provider(
            adapter.provider
        ):
            raise AdapterError(AdapterErrorCode.INVALID_RESPONSE)
        return response

    try:
        response = await asyncio.wait_for(invoke_and_normalize(), timeout=deadline)
    except asyncio.CancelledError:
        raise
    except (asyncio.TimeoutError, TimeoutError):
        raise AdapterError(AdapterErrorCode.TIMEOUT) from None
    except ValidationError:
        raise AdapterError(AdapterErrorCode.INVALID_RESPONSE) from None
    except AdapterError:
        raise
    except Exception:
        raise AdapterError(AdapterErrorCode.UNKNOWN_ERROR) from None
    # model_copy avoids a second validation outside the timed normalization phase.
    elapsed_ms = max(0.0, (time.perf_counter() - started) * 1000)
    return response.model_copy(update={"latency_ms": elapsed_ms})
