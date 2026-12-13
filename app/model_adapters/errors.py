"""Safe, normalized failures from model adapters."""

import math
from enum import Enum


class AdapterErrorCode(str, Enum):
    INVALID_REQUEST = "invalid_request"
    AUTHENTICATION_ERROR = "authentication_error"
    PERMISSION_DENIED = "permission_denied"
    MODEL_NOT_FOUND = "model_not_found"
    UNSUPPORTED_PARAMETER = "unsupported_parameter"
    RATE_LIMIT = "rate_limit"
    QUOTA_EXCEEDED = "quota_exceeded"
    TIMEOUT = "timeout"
    CONNECTION_ERROR = "connection_error"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    INVALID_RESPONSE = "invalid_response"
    UNKNOWN_ERROR = "unknown_error"


RETRYABLE_CODES = {
    AdapterErrorCode.RATE_LIMIT,
    AdapterErrorCode.TIMEOUT,
    AdapterErrorCode.CONNECTION_ERROR,
    AdapterErrorCode.PROVIDER_UNAVAILABLE,
}

SAFE_MESSAGES = {
    AdapterErrorCode.INVALID_REQUEST: "The model request is invalid.",
    AdapterErrorCode.AUTHENTICATION_ERROR: "Provider authentication failed.",
    AdapterErrorCode.PERMISSION_DENIED: "Provider access was denied.",
    AdapterErrorCode.MODEL_NOT_FOUND: "The requested model was not found.",
    AdapterErrorCode.UNSUPPORTED_PARAMETER: "A requested setting is unsupported.",
    AdapterErrorCode.RATE_LIMIT: "The provider rate limit was reached.",
    AdapterErrorCode.QUOTA_EXCEEDED: "The provider quota was exceeded.",
    AdapterErrorCode.TIMEOUT: "The model request timed out.",
    AdapterErrorCode.CONNECTION_ERROR: "Could not connect to the provider.",
    AdapterErrorCode.PROVIDER_UNAVAILABLE: "The provider is unavailable.",
    AdapterErrorCode.INVALID_RESPONSE: "The provider returned an invalid response.",
    AdapterErrorCode.UNKNOWN_ERROR: "The model request failed.",
}


class AdapterError(Exception):
    """Expose only fixed safe messages; never wrap raw provider text into str()."""

    def __init__(
        self,
        code: AdapterErrorCode,
        *,
        retryable: bool | None = None,
        provider_request_id: str | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        if retry_after_seconds is not None and (
            isinstance(retry_after_seconds, bool)
            or not math.isfinite(retry_after_seconds)
            or retry_after_seconds < 0
        ):
            raise ValueError("retry_after_seconds must be finite and non-negative")
        self.code = AdapterErrorCode(code)
        self.message = SAFE_MESSAGES[self.code]
        self.retryable = (
            self.code in RETRYABLE_CODES if retryable is None else retryable
        )
        self.provider_request_id = provider_request_id
        self.retry_after_seconds = retry_after_seconds
        super().__init__(self.message)
