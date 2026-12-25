"""PostgreSQL-backed, tenant-scoped experiment execution worker."""

import asyncio
import logging
import math
import random
import re
import signal
import time
from datetime import datetime, timedelta, timezone
from uuid import UUID

from pydantic import SecretStr
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.audit import record_event
from app.core.config import Settings, get_settings
from app.core.environment_providers import environment_key, require_environment
from app.core.exceptions import ApplicationError
from app.core.logging import configure_logging
from app.db.models import (
    ExperimentRun,
    ExperimentRunItem,
    ExperimentRunModel,
    Membership,
    ModelProvider,
    ModelResponse,
    ProviderConfiguration,
    User,
)
from app.db.session import create_database_engine
from app.db.tenant_context import set_identity, set_tenant
from app.model_adapters.contracts import AdapterRuntimeConfig, ModelRequest
from app.model_adapters.errors import AdapterError, AdapterErrorCode
from app.model_adapters.execution import execute_generation
from app.model_adapters.registry import supported_registry

logger = logging.getLogger(__name__)
TERMINAL = ("completed", "failed")
MAX_RESPONSE_BYTES = 1024 * 1024
SAFE_PROVIDER_ID = re.compile(r"[A-Za-z0-9_.:-]{1,255}\Z", re.ASCII)
EXHAUSTED_MESSAGE = "Execution attempt exhausted without a committed provider outcome."


def _safe_provider_id(value: str | None) -> str | None:
    return (
        value if isinstance(value, str) and SAFE_PROVIDER_ID.fullmatch(value) else None
    )


def _validated_outcome(
    response, error: AdapterError | None, *, exhausted=False
) -> dict:
    """Validate normalized metrics and prepare only safe, bounded result fields."""
    if response is not None:
        usage = response.usage
        for field in ("input_tokens", "output_tokens", "total_tokens"):
            value = getattr(usage, field)
            if value is not None and (
                type(value) is not int or value < 0 or value > 2147483647
            ):
                raise ValueError(f"invalid {field}")
        latency = response.latency_ms
        if latency is not None:
            if (
                isinstance(latency, bool)
                or not isinstance(latency, (int, float))
                or not math.isfinite(latency)
                or latency < 0
                or latency > 2147483647
            ):
                raise ValueError("invalid latency_ms")
        if not isinstance(response.response_text, str):
            raise ValueError("invalid response_text")
        oversized = len(response.response_text.encode("utf-8")) > MAX_RESPONSE_BYTES
    else:
        usage = None
        latency = None
        oversized = False
    effective_error = (
        AdapterError(AdapterErrorCode.INVALID_RESPONSE) if oversized else error
    )
    return dict(
        status="failed" if effective_error else "completed",
        response_text=None
        if oversized
        else response.response_text
        if response
        else None,
        input_tokens=usage.input_tokens if usage else None,
        output_tokens=usage.output_tokens if usage else None,
        total_tokens=usage.total_tokens if usage else None,
        latency_ms=round(latency) if latency is not None else None,
        finish_reason=response.finish_reason.value
        if response and not oversized
        else None,
        provider_response_id=_safe_provider_id(
            response.provider_request_id
            if response
            else error.provider_request_id
            if error
            else None
        ),
        error_code=effective_error.code.value if effective_error else None,
        error_message=EXHAUSTED_MESSAGE
        if exhausted
        else effective_error.message
        if effective_error
        else None,
    )


class LeaseLost(Exception):
    """The worker no longer owns the run."""


class EnvironmentSettingUnavailable(AdapterError):
    """A fixed, server-authored setting error safe for run results."""

    def __init__(self, error: ApplicationError):
        super().__init__(AdapterErrorCode.AUTHENTICATION_ERROR)
        self.message = error.message


class Worker:
    def __init__(self, settings: Settings):
        if not settings.worker_database_url:
            raise ValueError("WORKER_DATABASE_URL is required")
        if not 10 <= settings.experiment_lease_seconds <= 3600:
            raise ValueError("experiment_lease_seconds must be 10..3600")
        if (
            settings.experiment_worker_concurrency < 1
            or settings.experiment_max_attempts < 1
        ):
            raise ValueError("worker concurrency and attempts must be positive")
        self.settings = settings
        self.engine = create_database_engine(settings.worker_database_url)
        self.sessions = sessionmaker(
            bind=self.engine, expire_on_commit=False, autoflush=False
        )
        self.registry = supported_registry()

    def _claim(self):
        with self.engine.begin() as connection:
            row = connection.execute(
                text(
                    "SELECT run_id, tenant_id, token "
                    "FROM evalforge.claim_next_experiment_run(:lease)"
                ),
                {"lease": self.settings.experiment_lease_seconds},
            ).first()
            return tuple(row) if row else None

    def _session(self, tenant_id: UUID) -> Session:
        session = self.sessions()
        # The service identity is inactive for login but is a real tenant member.
        email = f"evalforge-worker+{tenant_id}@internal.invalid"
        user_id = session.scalar(
            select(User.id).where(User.email == email, User.is_active.is_(False))
        )
        if user_id is None:
            session.close()
            raise RuntimeError("Worker service identity is not provisioned")
        set_identity(session, user_id)
        set_tenant(session, tenant_id)
        member = session.scalar(
            select(Membership.id).where(
                Membership.user_id == user_id,
                Membership.tenant_id == tenant_id,
                Membership.status == "active",
            )
        )
        if member is None:
            session.close()
            raise RuntimeError("Worker service membership is not provisioned")
        return session

    def _owned(
        self, session: Session, run_id: UUID, token: UUID, *, lock: bool = False
    ) -> ExperimentRun:
        query = select(ExperimentRun).where(
            ExperimentRun.id == run_id,
            ExperimentRun.tenant_id == UUID(session.info["rls_tenant_id"]),
            ExperimentRun.status == "running",
            ExperimentRun.execution_version == 2,
            ExperimentRun.lease_token == token,
            ExperimentRun.lease_expires_at > func.now(),
        )
        if lock:
            query = query.with_for_update()
        run = session.scalar(query)
        if run is None:
            raise LeaseLost()
        return run

    def _heartbeat(self, tenant_id: UUID, run_id: UUID, token: UUID) -> None:
        with self._session(tenant_id) as session:
            run = self._owned(session, run_id, token, lock=True)
            run.heartbeat_at = session.scalar(select(func.now()))
            run.lease_expires_at = run.heartbeat_at + timedelta(
                seconds=self.settings.experiment_lease_seconds
            )
            session.commit()

    def _check_lease(self, tenant_id: UUID, run_id: UUID, token: UUID) -> None:
        with self._session(tenant_id) as session:
            self._owned(session, run_id, token)

    def _audit_claim(self, tenant_id: UUID, run_id: UUID) -> None:
        with self._session(tenant_id) as session:
            record_event(
                session,
                action="experiment_run.claim",
                resource_type="experiment_run",
                resource_id=run_id,
                tenant_id=tenant_id,
                user_id=UUID(session.info["rls_user_id"]),
                status="success",
            )
            session.commit()

    async def _heartbeat_loop(self, tenant_id: UUID, run_id: UUID, token: UUID) -> None:
        while True:
            await asyncio.sleep(self.settings.experiment_lease_seconds / 3)
            self._heartbeat(tenant_id, run_id, token)

    def _load(self, tenant_id: UUID, run_id: UUID, token: UUID):
        with self._session(tenant_id) as session:
            run = self._owned(session, run_id, token, lock=True)
            items = list(
                session.scalars(
                    select(ExperimentRunItem)
                    .where(ExperimentRunItem.experiment_run_id == run_id)
                    .order_by(ExperimentRunItem.ordinal, ExperimentRunItem.id)
                )
            )
            models = list(
                session.scalars(
                    select(ExperimentRunModel)
                    .where(ExperimentRunModel.experiment_run_id == run_id)
                    .order_by(ExperimentRunModel.id)
                )
            )
            done = set(
                session.execute(
                    select(
                        ModelResponse.experiment_run_item_id,
                        ModelResponse.experiment_run_model_id,
                    ).where(
                        ModelResponse.experiment_run_id == run_id,
                        ModelResponse.status.in_(TERMINAL),
                    )
                ).all()
            )
            success, failed = session.execute(
                select(
                    func.count().filter(ModelResponse.status == "completed"),
                    func.count().filter(ModelResponse.status == "failed"),
                ).where(ModelResponse.experiment_run_id == run_id)
            ).one()
            run.successful_combinations = success
            run.failed_combinations = failed
            run.completed_combinations = success + failed
            if run.claim_count > 1:
                logger.info(
                    "event=run_reclaimed tenant=%s run=%s claim_count=%s completed=%s",
                    tenant_id,
                    run_id,
                    run.claim_count,
                    run.completed_combinations,
                )
            session.commit()
            return run.created_at, items, models, done

    def _credential(self, tenant_id: UUID, configuration_id: UUID | None) -> str:
        if configuration_id is None:
            raise AdapterError(AdapterErrorCode.INVALID_REQUEST)
        with self._session(tenant_id) as session:
            configuration = session.scalar(
                select(ProviderConfiguration).where(
                    ProviderConfiguration.id == configuration_id,
                    ProviderConfiguration.tenant_id == tenant_id,
                    ProviderConfiguration.is_active.is_(True),
                )
            )
            if configuration is None:
                raise AdapterError(AdapterErrorCode.AUTHENTICATION_ERROR)
            if configuration.credential_source == "environment":
                provider = session.scalar(
                    select(ModelProvider.name).where(
                        ModelProvider.id == configuration.provider_id
                    )
                )
                from app.model_adapters.registry import normalize_provider

                normalized = normalize_provider(provider) if provider else ""
                try:
                    require_environment(self.settings, normalized)
                    return environment_key(self.settings, normalized)
                except ApplicationError as exc:
                    raise EnvironmentSettingUnavailable(exc) from None
                except KeyError:
                    raise AdapterError(AdapterErrorCode.AUTHENTICATION_ERROR) from None
            try:
                return configuration.get_credentials(self.settings)
            except (ValueError, RuntimeError):
                raise AdapterError(AdapterErrorCode.AUTHENTICATION_ERROR) from None

    def _begin_attempt(
        self, tenant_id: UUID, run_id: UUID, token: UUID, item_id: UUID, model_id: UUID
    ) -> int:
        """Reserve one durable attempt before an external provider call."""
        with self._session(tenant_id) as session:
            self._owned(session, run_id, token, lock=True)
            result = session.scalar(
                select(ModelResponse).where(
                    ModelResponse.experiment_run_id == run_id,
                    ModelResponse.experiment_run_item_id == item_id,
                    ModelResponse.experiment_run_model_id == model_id,
                )
            )
            if result is not None and result.status in TERMINAL:
                return 0
            if (
                result is not None
                and result.attempt_count >= self.settings.experiment_max_attempts
            ):
                return -result.attempt_count
            if result is None:
                result = ModelResponse(
                    tenant_id=tenant_id,
                    experiment_run_id=run_id,
                    experiment_run_item_id=item_id,
                    experiment_run_model_id=model_id,
                    status="running",
                    attempt_count=1,
                )
                session.add(result)
            else:
                result.status = "running"
                result.attempt_count += 1
            session.commit()
            return result.attempt_count

    def _persist(
        self,
        tenant_id: UUID,
        run_id: UUID,
        token: UUID,
        item_id: UUID,
        model_id: UUID,
        attempts: int,
        response,
        error: AdapterError | None,
        *,
        exhausted: bool = False,
    ) -> bool:
        with self._session(tenant_id) as session:
            run = self._owned(session, run_id, token, lock=True)
            existing = session.scalar(
                select(ModelResponse).where(
                    ModelResponse.experiment_run_id == run_id,
                    ModelResponse.experiment_run_item_id == item_id,
                    ModelResponse.experiment_run_model_id == model_id,
                )
            )
            if existing is not None and existing.status in TERMINAL:
                return False
            outcome = _validated_outcome(response, error, exhausted=exhausted)
            values = dict(
                tenant_id=tenant_id,
                experiment_run_id=run_id,
                experiment_run_item_id=item_id,
                experiment_run_model_id=model_id,
                attempt_count=attempts,
                **outcome,
            )
            if existing is None:
                session.add(ModelResponse(**values))
            else:
                for key, value in values.items():
                    setattr(existing, key, value)
            run.completed_combinations += 1
            if outcome["status"] == "failed":
                run.failed_combinations += 1
            else:
                run.successful_combinations += 1
            session.commit()
            logger.info(
                "result tenant=%s run=%s item=%s model=%s "
                "status=%s attempts=%s error=%s",
                tenant_id,
                run_id,
                item_id,
                model_id,
                outcome["status"],
                attempts,
                outcome["error_code"],
            )
            return True

    def _finish(
        self, tenant_id: UUID, run_id: UUID, token: UUID, failure: str | None = None
    ) -> None:
        with self._session(tenant_id) as session:
            run = self._owned(session, run_id, token, lock=True)
            success, failed = session.execute(
                select(
                    func.count().filter(ModelResponse.status == "completed"),
                    func.count().filter(ModelResponse.status == "failed"),
                ).where(ModelResponse.experiment_run_id == run_id)
            ).one()
            run.successful_combinations = success
            run.failed_combinations = failed
            run.completed_combinations = success + failed
            if failure is None and run.completed_combinations != run.total_combinations:
                raise RuntimeError("Run has unfinished combinations")
            run.status = "failed" if failure else "completed"
            run.failure_summary = failure
            run.completed_at = session.scalar(select(func.now()))
            run.lease_token = None
            run.lease_expires_at = None
            record_event(
                session,
                action="experiment_run.failed"
                if failure
                else "experiment_run.completed",
                resource_type="experiment_run",
                resource_id=run_id,
                tenant_id=tenant_id,
                user_id=UUID(session.info["rls_user_id"]),
                status="success",
            )
            session.commit()
            logger.info(
                "finalized tenant=%s run=%s status=%s completed=%s "
                "total=%s failures=%s",
                tenant_id,
                run_id,
                run.status,
                run.completed_combinations,
                run.total_combinations,
                run.failed_combinations,
            )

    async def _combination(
        self,
        tenant_id: UUID,
        run_id: UUID,
        token: UUID,
        item,
        model,
        deadline: datetime,
        semaphore: asyncio.Semaphore | None = None,
    ) -> None:
        started = time.perf_counter()
        response = None
        error = None
        attempts = 0
        exhausted = False
        transient_failures = 0
        semaphore = semaphore or asyncio.Semaphore(
            self.settings.experiment_worker_concurrency
        )
        for attempt in range(1, self.settings.experiment_max_attempts + 1):
            if datetime.now(timezone.utc) >= deadline:
                return
            reserved = self._begin_attempt(tenant_id, run_id, token, item.id, model.id)
            if reserved == 0:
                return
            if reserved < 0:
                attempts = -reserved
                error = AdapterError(AdapterErrorCode.UNKNOWN_ERROR)
                exhausted = True
                break
            attempts = reserved
            try:
                credential = self._credential(
                    tenant_id, model.provider_configuration_id
                )
                adapter = self.registry.resolve(
                    AdapterRuntimeConfig(
                        provider=model.provider_name, credentials=SecretStr(credential)
                    )
                )
                request = ModelRequest(
                    model=model.model_name,
                    prompt=item.prompt,
                    context=item.context,
                    temperature=model.parameters.get("temperature"),
                    max_output_tokens=model.parameters.get("max_output_tokens"),
                    timeout_seconds=min(
                        model.parameters.get("timeout_seconds")
                        or self.settings.model_adapter_timeout_seconds,
                        max(
                            0.001,
                            (deadline - datetime.now(timezone.utc)).total_seconds(),
                        ),
                    ),
                )
                # Capacity covers the provider call, never retry waiting.
                async with semaphore:
                    if datetime.now(timezone.utc) >= deadline:
                        return
                    self._check_lease(tenant_id, run_id, token)
                    response = await execute_generation(adapter, request)
                    completed_at = datetime.now(timezone.utc)
                error = None
                break
            except AdapterError as exc:
                completed_at = datetime.now(timezone.utc)
                error = exc
                logger.info(
                    "attempt tenant=%s run=%s item=%s model=%s attempt=%s error=%s",
                    tenant_id,
                    run_id,
                    item.id,
                    model.id,
                    attempts,
                    exc.code.value,
                )
                if (
                    not exc.retryable
                    or attempts == self.settings.experiment_max_attempts
                ):
                    break
                delay = min(
                    self.settings.experiment_max_retry_delay_seconds,
                    2 ** (attempt - 1) + random.random(),
                )
                if exc.retry_after_seconds is not None:
                    delay = max(delay, exc.retry_after_seconds)
                remaining = (deadline - completed_at).total_seconds()
                if (
                    delay > self.settings.experiment_max_retry_delay_seconds
                    or delay >= remaining
                ):
                    logger.info(
                        "event=retry_stopped tenant=%s run=%s item=%s model=%s "
                        "attempt=%s error=%s reason=delay_limit",
                        tenant_id,
                        run_id,
                        item.id,
                        model.id,
                        attempts,
                        exc.code.value,
                    )
                    break
                transient_failures += 1
                logger.info(
                    "event=retry_scheduled tenant=%s run=%s item=%s model=%s "
                    "attempt=%s error=%s delay_ms=%s",
                    tenant_id,
                    run_id,
                    item.id,
                    model.id,
                    attempts,
                    exc.code.value,
                    round(delay * 1000),
                )
                await asyncio.sleep(delay)
                logger.info(
                    "event=retry_resumed tenant=%s run=%s item=%s model=%s attempt=%s",
                    tenant_id,
                    run_id,
                    item.id,
                    model.id,
                    attempts + 1,
                )
        # Deadline eligibility is decided at provider completion. The locked
        # _persist transaction arbitrates against finalization and lease loss.
        if exhausted or completed_at <= deadline:
            try:
                written = self._persist(
                    tenant_id,
                    run_id,
                    token,
                    item.id,
                    model.id,
                    attempts,
                    response,
                    error,
                    exhausted=exhausted,
                )
            except LeaseLost:
                logger.info(
                    "event=outcome_rejected tenant=%s run=%s item=%s model=%s "
                    "attempt=%s reason=lease_or_run_closed",
                    tenant_id,
                    run_id,
                    item.id,
                    model.id,
                    attempts,
                )
                raise
            if not written:
                return
            logger.info(
                "event=combination_finished tenant=%s run=%s item=%s model=%s "
                "attempt=%s status=%s error=%s transient_failures=%s "
                "duration_ms=%s provider_latency_ms=%s",
                tenant_id,
                run_id,
                item.id,
                model.id,
                attempts,
                "failed" if error else "completed",
                error.code.value if error else None,
                transient_failures,
                round((time.perf_counter() - started) * 1000),
                response.latency_ms if response else None,
            )

    async def process(self, run_id: UUID, tenant_id: UUID, token: UUID) -> None:
        heartbeat = asyncio.create_task(self._heartbeat_loop(tenant_id, run_id, token))
        try:
            self._audit_claim(tenant_id, run_id)
            created, items, models, done = self._load(tenant_id, run_id, token)
            deadline = created + timedelta(
                seconds=self.settings.experiment_run_deadline_seconds
            )
            semaphore = asyncio.Semaphore(self.settings.experiment_worker_concurrency)

            async def invoke(item, model):
                await self._combination(
                    tenant_id, run_id, token, item, model, deadline, semaphore
                )

            tasks = [
                asyncio.create_task(invoke(item, model))
                for item in items
                for model in models
                if (item.id, model.id) not in done
            ]
            if tasks:
                await asyncio.gather(*tasks)
            if datetime.now(timezone.utc) >= deadline:
                self._finish(tenant_id, run_id, token, "Run deadline exceeded")
            else:
                self._finish(tenant_id, run_id, token)
        except LeaseLost:
            logger.info("Lease lost for run %s", run_id)
        except Exception:
            logger.exception("Experiment run %s failed", run_id)
            try:
                self._finish(tenant_id, run_id, token, "Run execution failed")
            except LeaseLost:
                pass
            except Exception:
                logger.exception("Could not finalize failed run %s", run_id)
        finally:
            heartbeat.cancel()
            try:
                await heartbeat
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.exception("Heartbeat stopped for run %s", run_id)

    async def serve(self) -> None:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for name in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(name, stop.set)
            except NotImplementedError:
                pass
        while not stop.is_set():
            claim = self._claim()
            if claim is None:
                try:
                    await asyncio.wait_for(
                        stop.wait(), timeout=self.settings.experiment_poll_seconds
                    )
                except asyncio.TimeoutError:
                    pass
                continue
            logger.info("claimed run=%s tenant=%s", claim[0], claim[1])
            await self.process(*claim)


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    asyncio.run(Worker(settings).serve())


if __name__ == "__main__":
    main()
