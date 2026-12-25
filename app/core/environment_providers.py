"""Server-only provider environment settings."""

from app.core.config import Settings
from app.core.exceptions import ApplicationError

KEY_NAMES = {
    "google": "GEMINI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
}
MODEL_NAMES = {
    "google": "GEMINI_MODEL",
    "anthropic": "ANTHROPIC_MODEL",
    "openai": "OPENAI_MODEL",
}


def _required(settings: Settings, provider: str, variable: str) -> str:
    value = getattr(settings, variable.lower(), None)
    if hasattr(value, "get_secret_value"):
        value = value.get_secret_value()
    if not isinstance(value, str) or not value.strip():
        raise ApplicationError(
            f"{provider} requires {variable}.",
            code="provider_environment_unavailable",
            status_code=409,
        )
    return value.strip()


def environment_key(settings: Settings, provider: str) -> str:
    return _required(settings, provider, KEY_NAMES[provider])


def environment_model(settings: Settings, provider: str) -> str:
    return _required(settings, provider, MODEL_NAMES[provider])


def require_environment(settings: Settings, provider: str) -> None:
    environment_key(settings, provider)
    environment_model(settings, provider)
