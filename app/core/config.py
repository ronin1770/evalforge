"""Environment-based application configuration."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings loaded from environment variables and an optional .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "EvalForge"
    app_version: str = "0.1.0"
    environment: Literal["development", "testing", "staging", "production"] = (
        "development"
    )
    debug: bool = False
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"
    database_url: str = (
        "postgresql+psycopg://evalforge_app:change-me@localhost:5432/evalforge"
    )
    migration_database_url: str = (
        "postgresql+psycopg://evalforge_migrator:change-me@localhost:5432/evalforge"
    )
    provider_credential_encryption_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    gemini_model: str | None = None
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str | None = None
    openai_api_key: SecretStr | None = None
    openai_model: str | None = None
    jwt_signing_key: SecretStr
    jwt_issuer: str = "evalforge"
    jwt_audience: str = "evalforge-api"
    access_token_minutes: int = 15
    refresh_session_days: int = 7
    max_request_body_bytes: int = 16 * 1024
    max_dataset_import_bytes: int = 10 * 1024 * 1024
    max_dataset_import_overhead_bytes: int = 64 * 1024
    max_dataset_import_records: int = 10000
    max_argon2_concurrency: int = 4
    model_adapter_timeout_seconds: float = 60.0
    max_experiment_combinations: int = 1000
    experiment_worker_concurrency: int = 3
    experiment_max_attempts: int = 3
    experiment_max_retry_delay_seconds: float = 30.0
    experiment_run_deadline_seconds: int = 7200
    experiment_lease_seconds: int = 120
    experiment_poll_seconds: float = 2.0
    worker_database_url: str | None = None
    registration_rate_limit_per_ip: int = 10
    login_rate_limit_per_ip: int = 20
    login_rate_limit_per_email_ip: int = 5
    refresh_rate_limit_per_ip: int = 30
    logout_rate_limit_per_ip: int = 30
    recovery_rate_limit_per_ip: int = 10
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from_address: str | None = None
    smtp_use_tls: bool = True
    password_reset_base_url: str | None = None
    frontend_public_origin: str = "http://localhost:3000"
    trusted_proxy_ips: str = ""

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        """Normalize and validate the configured log level."""
        normalized = value.upper()
        allowed_levels = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}
        if normalized not in allowed_levels:
            msg = f"log_level must be one of: {', '.join(sorted(allowed_levels))}"
            raise ValueError(msg)
        return normalized

    @field_validator("api_v1_prefix")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        """Require a normalized absolute API prefix."""
        if not value.startswith("/") or value.endswith("/"):
            raise ValueError("api_v1_prefix must start with '/' and not end with '/'")
        return value

    @field_validator("jwt_signing_key")
    @classmethod
    def validate_signing_key(cls, value: SecretStr) -> SecretStr:
        """Require enough key material for HS256."""
        if len(value.get_secret_value().encode("utf-8")) < 32:
            raise ValueError("jwt_signing_key must contain at least 32 bytes")
        return value

    @field_validator(
        "access_token_minutes",
        "refresh_session_days",
        "max_request_body_bytes",
        "max_dataset_import_bytes",
        "max_dataset_import_overhead_bytes",
        "max_dataset_import_records",
        "max_argon2_concurrency",
        "registration_rate_limit_per_ip",
        "login_rate_limit_per_ip",
        "login_rate_limit_per_email_ip",
        "refresh_rate_limit_per_ip",
        "logout_rate_limit_per_ip",
        "max_experiment_combinations",
        "experiment_worker_concurrency",
        "experiment_max_attempts",
        "experiment_run_deadline_seconds",
        "experiment_lease_seconds",
    )
    @classmethod
    def validate_positive_integer(cls, value: int) -> int:
        """Reject unsafe disabled or negative security limits."""
        if value <= 0:
            raise ValueError("security limits and lifetimes must be positive")
        return value

    @field_validator("model_adapter_timeout_seconds", mode="before")
    @classmethod
    def validate_adapter_timeout(cls, value: object) -> object:
        import math

        if isinstance(value, bool):
            raise ValueError("model adapter timeout must be finite and positive")
        try:
            number = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError) as exc:
            raise ValueError("model adapter timeout must be numeric") from exc
        if not math.isfinite(number) or number <= 0:
            raise ValueError("model adapter timeout must be finite and positive")
        return value

    @field_validator("experiment_lease_seconds")
    @classmethod
    def validate_worker_lease(cls, value: int) -> int:
        if not 10 <= value <= 3600:
            raise ValueError("worker lease must be between 10 and 3600 seconds")
        return value

    @field_validator("experiment_poll_seconds", "experiment_max_retry_delay_seconds")
    @classmethod
    def validate_worker_poll(cls, value: float) -> float:
        import math

        if not math.isfinite(value) or value <= 0:
            raise ValueError("worker poll interval must be finite and positive")
        return value

    @property
    def trusted_proxy_ip_set(self) -> frozenset[str]:
        """Return the configured exact-match proxy allowlist."""
        return frozenset(
            item.strip() for item in self.trusted_proxy_ips.split(",") if item.strip()
        )


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings instance."""
    return Settings()
