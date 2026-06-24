"""Run service for V0.2 API skeleton."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from concurrent.futures import Executor, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import Condition, Lock
from time import monotonic
from typing import Any, Callable, Protocol, cast
from uuid import uuid4

from career_agent.engine import CareerAgentLLMError
from career_agent.io import InputReadError
from career_copilot_api.schemas.common import (
    ApiEnvelope,
    ApiError,
    HistoryRun,
    RunMeta,
    RunStatus,
    WorkflowStatus,
    WorkflowStep,
)
from career_copilot_api.schemas.context import SourceRef
from career_copilot_api.schemas.runs import CreateRunRequest
from career_copilot_api.services.context_service import ContextService
from career_copilot_api.services.run_payload_store import RunPayloadStore
from career_copilot_api.services.run_store import WebRunStore
from career_copilot_api.services.runner_service import (
    ModuleRunner,
    RunCancellationRequested,
    SourceResolutionError,
)

if False:  # pragma: no cover
    from career_copilot_api.services.redis_runtime import (
        RedisRunQueue,
        RedisRunStateStore,
    )

RUN_WORKERS_ENV = "CAREER_COPILOT_RUN_WORKERS"
MAX_ACTIVE_RUNS_ENV = "CAREER_COPILOT_MAX_ACTIVE_RUNS"
MAX_SESSION_ACTIVE_RUNS_ENV = "CAREER_COPILOT_MAX_SESSION_ACTIVE_RUNS"
MAX_SESSION_RUNNING_RUNS_ENV = "CAREER_COPILOT_MAX_SESSION_RUNNING_RUNS"
DEFAULT_RUN_WORKERS = 2
DEFAULT_MAX_ACTIVE_RUNS = 20
DEFAULT_MAX_SESSION_ACTIVE_RUNS = 2
DEFAULT_MAX_SESSION_RUNNING_RUNS = 1
LEGACY_SESSION_ID = "legacy"
RUN_BACKEND_ENV = "CAREER_COPILOT_RUN_BACKEND"


class RunScheduler(Protocol):
    """Schedule a run after RunService has persisted the queued envelope."""

    def enqueue(
        self,
        *,
        service: RunService,
        request: CreateRunRequest,
        context: object,
        run_id: str,
        created_at: str,
        target_role: str,
        provider: str | None,
        model: str | None,
    ) -> ApiError | None:
        """Schedule a run or return an enqueue error."""


class ThreadPoolRunScheduler:
    """Schedule runs into the local in-process executor."""

    def __init__(self, executor: Executor):
        """Create a scheduler backed by an executor."""
        self.executor = executor
        self._lock = Lock()

    def enqueue(
        self,
        *,
        service: RunService,
        request: CreateRunRequest,
        context: object,
        run_id: str,
        created_at: str,
        target_role: str,
        provider: str | None,
        model: str | None,
    ) -> ApiError | None:
        """Submit a run to the executor."""
        with self._lock:
            executor = self.executor
        executor.submit(
            service.execute_existing_run,
            request,
            context,
            run_id,
            created_at,
            target_role,
            provider,
            model,
        )
        return None

    def rotate_executor(self, *, max_workers: int) -> Executor:
        """Swap to a fresh executor for future submissions."""
        with self._lock:
            old_executor = self.executor
            self.executor = ThreadPoolExecutor(max_workers=max_workers)
            new_executor = self.executor
        shutdown = getattr(old_executor, "shutdown", None)
        if callable(shutdown):
            shutdown(wait=False, cancel_futures=False)
        return new_executor


class RedisRunScheduler:
    """Schedule runs through a Redis queue for external workers."""

    def __init__(
        self,
        *,
        queue: RedisRunQueue,
        state_store: RedisRunStateStore,
        payload_store: RunPayloadStore,
    ):
        """Create a Redis scheduler."""
        self.queue = queue
        self.state_store = state_store
        self.payload_store = payload_store

    def enqueue(
        self,
        *,
        service: RunService,
        request: CreateRunRequest,
        context: object,
        run_id: str,
        created_at: str,
        target_role: str,
        provider: str | None,
        model: str | None,
    ) -> ApiError | None:
        """Persist a private payload and enqueue a minimal Redis job."""
        del target_role, provider, model
        try:
            self.payload_store.save(
                run_id=run_id,
                session_id=service.session_id,
                request=request,
                context=context,  # type: ignore[arg-type]
                created_at=created_at,
            )
            self.queue.enqueue(run_id=run_id, session_id=service.session_id, created_at=created_at)
        except Exception as exc:
            service.concurrency_limiter.release(run_id)
            self.payload_store.delete(run_id=run_id, session_id=service.session_id)
            return ApiError(
                code="run_enqueue_failed",
                message="任务入队失败，请稍后重试。",
                retryable=True,
                safe_to_show=True,
                details={"reason": type(exc).__name__},
                next_action="请稍后重试；如果持续失败，请联系维护者检查 Redis/worker 状态。",
            )
        return None


class UnavailableRunScheduler:
    """Return a structured error when the configured scheduler is unavailable."""

    def __init__(self, *, code: str, message: str):
        """Create an unavailable scheduler."""
        self.code = code
        self.message = message

    def enqueue(
        self,
        *,
        service: RunService,
        request: CreateRunRequest,
        context: object,
        run_id: str,
        created_at: str,
        target_role: str,
        provider: str | None,
        model: str | None,
    ) -> ApiError | None:
        """Return a structured scheduler availability error."""
        del request, context, created_at, target_role, provider, model
        service.concurrency_limiter.release(run_id)
        return ApiError(
            code=self.code,
            message=self.message,
            retryable=True,
            safe_to_show=True,
            next_action="请稍后重试；如果持续失败，请联系维护者检查 Redis/worker 状态。",
        )


@dataclass(frozen=True)
class RunConcurrencyConfig:
    """In-process run concurrency settings for the single-node demo."""

    workers: int = DEFAULT_RUN_WORKERS
    max_active_runs: int = DEFAULT_MAX_ACTIVE_RUNS
    max_session_active_runs: int = DEFAULT_MAX_SESSION_ACTIVE_RUNS
    max_session_running_runs: int = DEFAULT_MAX_SESSION_RUNNING_RUNS

    @classmethod
    def from_env(cls) -> RunConcurrencyConfig:
        """Read concurrency settings from env with safe fallback defaults."""
        return cls(
            workers=_positive_int_env(RUN_WORKERS_ENV, DEFAULT_RUN_WORKERS),
            max_active_runs=_positive_int_env(MAX_ACTIVE_RUNS_ENV, DEFAULT_MAX_ACTIVE_RUNS),
            max_session_active_runs=_positive_int_env(
                MAX_SESSION_ACTIVE_RUNS_ENV,
                DEFAULT_MAX_SESSION_ACTIVE_RUNS,
            ),
            max_session_running_runs=_positive_int_env(
                MAX_SESSION_RUNNING_RUNS_ENV,
                DEFAULT_MAX_SESSION_RUNNING_RUNS,
            ),
        )


class RunConcurrencyLimiter:
    """Shared in-memory backpressure for active and per-session runs."""

    def __init__(self, config: RunConcurrencyConfig | None = None):
        """Create a limiter with conservative env-backed defaults."""
        self.config = config or RunConcurrencyConfig.from_env()
        self._condition = Condition()
        self._runs: dict[str, dict[str, object]] = {}
        self._session_active: dict[str, int] = {}
        self._session_running: dict[str, int] = {}

    def try_reserve(self, *, run_id: str, session_id: str) -> ApiError | None:
        """Reserve an active slot before a run enters the executor queue."""
        with self._condition:
            active_count = len(self._runs)
            if active_count >= self.config.max_active_runs:
                return _run_queue_full_error(active_count=active_count, config=self.config)
            session_active = self._session_active.get(session_id, 0)
            if session_active >= self.config.max_session_active_runs:
                return _session_run_limit_error(session_id=session_id, config=self.config)
            self._runs[run_id] = {"session_id": session_id, "running": False}
            self._session_active[session_id] = session_active + 1
            return None

    def wait_to_start(
        self,
        *,
        run_id: str,
        cancel_requested: Callable[[], bool],
    ) -> bool:
        """Wait until this run can consume the per-session running slot."""
        with self._condition:
            while True:
                reservation = self._runs.get(run_id)
                if reservation is None or cancel_requested():
                    return False
                session_id = cast(str, reservation["session_id"])
                session_running = self._session_running.get(session_id, 0)
                if session_running < self.config.max_session_running_runs:
                    reservation["running"] = True
                    self._session_running[session_id] = session_running + 1
                    return True
                self._condition.wait(timeout=0.2)

    def release(self, run_id: str) -> None:
        """Release active/running accounting for a terminal or cancelled run."""
        with self._condition:
            reservation = self._runs.pop(run_id, None)
            if reservation is None:
                return
            session_id = cast(str, reservation["session_id"])
            self._decrement(self._session_active, session_id)
            if reservation.get("running") is True:
                self._decrement(self._session_running, session_id)
            self._condition.notify_all()

    @staticmethod
    def _decrement(counter: dict[str, int], key: str) -> None:
        value = counter.get(key, 0) - 1
        if value > 0:
            counter[key] = value
        else:
            counter.pop(key, None)


class RunService:
    """Create and inspect module runs.

    The current local implementation uses a background executor for live runs
    and SQLite for recoverable local run state.
    """

    def __init__(
        self,
        context_service: ContextService | None = None,
        runner: ModuleRunner | None = None,
        executor: Executor | None = None,
        store: WebRunStore | None = None,
        concurrency_limiter: RunConcurrencyLimiter | None = None,
        session_id: str = LEGACY_SESSION_ID,
        scheduler: RunScheduler | None = None,
        state_store: Any | None = None,
        payload_store: RunPayloadStore | None = None,
        recover_interrupted_runs: bool = True,
    ):
        """Create a run service with SQLite-backed local run history."""
        self.concurrency_limiter = concurrency_limiter or RunConcurrencyLimiter()
        self.context_service = context_service or ContextService()
        self.runner = runner or ModuleRunner()
        self.executor = executor or ThreadPoolExecutor(max_workers=self.concurrency_limiter.config.workers)
        self.store = store or WebRunStore()
        self.session_id = session_id
        self.state_store = state_store
        self.payload_store = payload_store or RunPayloadStore()
        self.scheduler = scheduler or ThreadPoolRunScheduler(self.executor)
        self._runs: dict[str, ApiEnvelope] = {}
        self._cancelled_run_ids: set[str] = set()
        self._deleted_run_ids: set[str] = set()
        self._lock = Lock()
        if recover_interrupted_runs:
            self._recover_interrupted_runs()

    def create_run(self, request: CreateRunRequest) -> ApiEnvelope:
        """Create one module run and schedule background execution."""
        context = self.context_service.get_default_context()
        error = _validate_required_inputs(request, context)
        existing = self._idempotent_active_run(request)
        if existing is not None:
            return existing
        run_id = f"run_{uuid4().hex[:12]}"
        now = _now()
        target_role = _run_target_role(request, context)
        provider, model = _run_llm_summary(request, context)
        if error:
            envelope = _base_envelope(
                request,
                run_id,
                now,
                target_role=target_role,
                provider=provider,
                model=model,
                status="needs_input",
                error=error,
            )
            self._store_run(run_id, envelope, request=request)
            return envelope
        limit_error = self.concurrency_limiter.try_reserve(run_id=run_id, session_id=self.session_id)
        if limit_error:
            return _base_envelope(
                request,
                run_id,
                now,
                target_role=target_role,
                provider=provider,
                model=model,
                status="failed",
                error=limit_error,
            )
        queued = _base_envelope(
            request,
            run_id,
            now,
            target_role=target_role,
            provider=provider,
            model=model,
            status="queued",
        )
        self._store_run(run_id, queued, request=request)
        self._record_idempotency(request, run_id)
        enqueue_error = self.scheduler.enqueue(
            service=self,
            request=request,
            context=context,
            run_id=run_id,
            created_at=now,
            target_role=target_role,
            provider=provider,
            model=model,
        )
        if enqueue_error:
            failed = _failed_envelope(
                request,
                run_id,
                now,
                target_role=target_role,
                provider=provider,
                model=model,
                error=enqueue_error,
                current_steps=queued.workflow_steps,
            )
            self._store_run(run_id, failed)
            return failed
        return queued

    def execute_existing_run(
        self,
        request: CreateRunRequest,
        context: object,
        run_id: str,
        created_at: str,
        target_role: str,
        provider: str | None,
        model: str | None,
    ) -> None:
        """Execute a previously persisted queued run from a scheduler or worker."""
        start_monotonic = monotonic()
        if self._is_deleted(run_id):
            self.concurrency_limiter.release(run_id)
            self.payload_store.delete(run_id=run_id, session_id=self.session_id)
            return
        if self._is_cancelled(run_id):
            if self._is_deleted(run_id):
                self.concurrency_limiter.release(run_id)
                self.payload_store.delete(run_id=run_id, session_id=self.session_id)
                return
            self._store_run(
                run_id,
                _cancelled_envelope(
                    request,
                    run_id,
                    created_at,
                    target_role=target_role,
                    provider=provider,
                    model=model,
                ),
            )
            self.concurrency_limiter.release(run_id)
            self.payload_store.delete(run_id=run_id, session_id=self.session_id)
            return
        can_start = self.concurrency_limiter.wait_to_start(
            run_id=run_id,
            cancel_requested=lambda: self._is_cancelled(run_id),
        )
        if not can_start:
            if self._is_deleted(run_id):
                self.concurrency_limiter.release(run_id)
                self.payload_store.delete(run_id=run_id, session_id=self.session_id)
                return
            self._store_run(
                run_id,
                _cancelled_envelope(
                    request,
                    run_id,
                    created_at,
                    target_role=target_role,
                    provider=provider,
                    model=model,
                ),
            )
            self.concurrency_limiter.release(run_id)
            self.payload_store.delete(run_id=run_id, session_id=self.session_id)
            return
        running = _base_envelope(
            request,
            run_id,
            created_at,
            target_role=target_role,
            provider=provider,
            model=model,
            status="running",
        )
        started_at = _now()
        running.meta = running.meta.model_copy(
            update={
                "started_at": started_at,
                "queue_wait_ms": _elapsed_ms(created_at, started_at),
            }
        )
        running = _envelope_with_running_step(running, _first_step_id(request))
        self._store_run(run_id, running)
        if self._is_cancelled(run_id):
            if self._is_deleted(run_id):
                self.concurrency_limiter.release(run_id)
                self.payload_store.delete(run_id=run_id, session_id=self.session_id)
                return
            self._store_run(
                run_id,
                _cancelled_existing_envelope(running),
            )
            self.concurrency_limiter.release(run_id)
            self.payload_store.delete(run_id=run_id, session_id=self.session_id)
            return
        progress_callback = self._progress_callback(
            request,
            run_id,
            created_at,
            target_role=target_role,
            provider=provider,
            model=model,
        )
        try:
            execution = self.runner.run(
                request,
                context,  # type: ignore[arg-type]
                run_id,
                cancel_requested=lambda: self._is_cancelled(run_id),
                progress_callback=progress_callback,
            )
        except RunCancellationRequested:
            current = self._current_envelope(run_id)
            envelope = _cancelled_existing_envelope(current) if current else _cancelled_envelope(
                request,
                run_id,
                created_at,
                target_role=target_role,
                provider=provider,
                model=model,
            )
        except CareerAgentLLMError as exc:
            envelope = _failed_envelope(
                request,
                run_id,
                created_at,
                target_role=target_role,
                provider=provider,
                model=model,
                error=_llm_error(request, exc),
                current_steps=self._current_steps(run_id, request),
            )
        except (InputReadError, SourceResolutionError, ValueError) as exc:
            envelope = _failed_envelope(
                request,
                run_id,
                created_at,
                target_role=target_role,
                provider=provider,
                model=model,
                error=_input_error(request, exc),
                current_steps=self._current_steps(run_id, request),
            )
        except Exception as exc:
            envelope = _failed_envelope(
                request,
                run_id,
                created_at,
                target_role=target_role,
                provider=provider,
                model=model,
                error=_unexpected_error(request, exc),
                current_steps=self._current_steps(run_id, request),
            )
        else:
            finished_at = _now()
            envelope = ApiEnvelope(
                request_id=f"req_{uuid4().hex[:12]}",
                run_id=run_id,
                status="succeeded",
                module=request.module,
                mode=request.mode,
                data=execution.data,
                workflow_steps=_finished_steps(request, "succeeded"),
                artifacts=execution.artifacts,
                error=None,
                meta=RunMeta(
                    provider=execution.provider,
                    model=execution.model,
                    target_role=target_role,
                    raw_inputs_saved=request.privacy.persist_raw_inputs,
                    created_at=created_at,
                    updated_at=finished_at,
                    queued_at=created_at,
                    started_at=started_at,
                    finished_at=finished_at,
                    queue_wait_ms=_elapsed_ms(created_at, started_at),
                    run_duration_ms=int((monotonic() - start_monotonic) * 1000),
                ),
            )
        if self._is_cancelled(run_id):
            current = self._current_envelope(run_id)
            envelope = _cancelled_existing_envelope(current) if current else _cancelled_envelope(
                request,
                run_id,
                created_at,
                target_role=target_role,
                provider=provider,
                model=model,
            )
        if self._is_deleted(run_id):
            self.concurrency_limiter.release(run_id)
            self.payload_store.delete(run_id=run_id, session_id=self.session_id)
            return
        self._store_run(run_id, envelope)
        self.concurrency_limiter.release(run_id)
        self.payload_store.delete(run_id=run_id, session_id=self.session_id)

    def get_run(self, run_id: str) -> ApiEnvelope:
        """Return a run envelope or a structured not-found error."""
        if self.state_store is not None:
            hot = self.state_store.get_state(run_id)
            if hot is not None:
                if hot.status == "cancelling":
                    return self._finalize_cancelled_run(run_id, hot)
                if hot.status in {"running", "cancelling"} and not self.state_store.has_heartbeat(run_id):
                    recovered = _recovered_cancelled_envelope(hot)
                    self._store_run(run_id, recovered)
                    self.concurrency_limiter.release(run_id)
                    self.payload_store.delete(run_id=run_id, session_id=self.session_id)
                    return recovered
                with self._lock:
                    self._runs[run_id] = hot
                return hot
        with self._lock:
            existing = self._runs.get(run_id)
        if existing:
            if existing.status == "cancelling":
                return self._finalize_cancelled_run(run_id, existing)
            return existing
        persisted = self.store.get_run(run_id)
        if persisted:
            if persisted.status == "cancelling":
                return self._finalize_cancelled_run(run_id, persisted)
            with self._lock:
                self._runs[run_id] = persisted
            return persisted
        return ApiEnvelope(
            request_id=f"req_{uuid4().hex[:12]}",
            run_id=run_id,
            status="failed",
            error=ApiError(
                code="run_not_found",
                message=f"Run '{run_id}' was not found.",
                retryable=False,
                safe_to_show=True,
                next_action="请确认 run_id 是否来自当前本地 API 会话。",
            ),
        )

    def list_runs(self, *, limit: int = 10) -> ApiEnvelope:
        """Return recent persisted run summaries without raw user inputs."""
        bounded_limit = min(max(limit, 1), 100)
        runs = self.store.list_runs(limit=bounded_limit)
        summaries = [
            _history_run(envelope)
            for envelope in sorted(
                runs,
                key=lambda item: item.meta.created_at or "",
                reverse=True,
            )
        ]
        return ApiEnvelope(
            request_id=f"req_{uuid4().hex[:12]}",
            status="succeeded",
            data={
                "runs": [summary.model_dump(mode="json") for summary in summaries],
                "count": len(summaries),
            },
        )

    def cancel_run(self, run_id: str) -> ApiEnvelope:
        """Request cancellation for a queued or running run."""
        run = self.get_run(run_id)
        if run.error and run.error.code == "run_not_found":
            return run
        if run.status == "cancelled":
            return run
        if run.status not in {"queued", "running", "cancelling"}:
            return _run_action_error(
                run_id,
                "run_not_cancellable",
                f"Run '{run_id}' is already {run.status}.",
                next_action="只有 queued、running 或 cancelling 状态的任务可以取消或等待取消完成。",
            )
        return self._finalize_cancelled_run(run_id, run)

    def _finalize_cancelled_run(self, run_id: str, run: ApiEnvelope) -> ApiEnvelope:
        """Persist terminal cancellation and immediately free run capacity."""
        with self._lock:
            self._cancelled_run_ids.add(run_id)
        if self.state_store is not None:
            self.state_store.set_cancelled(run_id)
        cancelled = _cancelled_existing_envelope(run)
        self._store_run(run_id, cancelled)
        self.concurrency_limiter.release(run_id)
        self.payload_store.delete(run_id=run_id, session_id=self.session_id)
        self._rotate_threadpool_for_future_runs(run)
        return cancelled

    def _rotate_threadpool_for_future_runs(self, run: ApiEnvelope) -> None:
        if run.status not in {"running", "cancelling"}:
            return
        if not isinstance(self.scheduler, ThreadPoolRunScheduler):
            return
        self.executor = self.scheduler.rotate_executor(
            max_workers=self.concurrency_limiter.config.workers,
        )

    def delete_run(self, run_id: str) -> ApiEnvelope:
        """Delete one persisted run and its local report directory when safe."""
        run = self.get_run(run_id)
        if run.error and run.error.code == "run_not_found":
            return run
        if run.status in {"queued", "running", "cancelling"}:
            return _run_action_error(
                run_id,
                "run_not_deletable",
                f"Run '{run_id}' is still {run.status}.",
                next_action="请先取消或等待任务结束后再删除历史记录。",
        )
        with self._lock:
            self._runs.pop(run_id, None)
            self._deleted_run_ids.add(run_id)
            if run.status != "cancelled":
                self._cancelled_run_ids.discard(run_id)
        if self.state_store is not None:
            self.state_store.set_deleted(run_id)
            self.state_store.delete_run_keys(run_id)
        deleted = self.store.delete_run(run_id)
        for artifact in run.artifacts:
            _delete_artifact_parent(artifact.path, self.runner.reports_root)
            break
        return ApiEnvelope(
            request_id=f"req_{uuid4().hex[:12]}",
            run_id=run_id,
            status="succeeded",
            module=run.module,
            mode=run.mode,
            data={"deleted": deleted, "run_id": run_id},
            meta=run.meta.model_copy(update={"updated_at": _now()}),
        )

    def export_runs(self) -> ApiEnvelope:
        """Return a JSON-ready export of persisted web run metadata."""
        runs = self.store.export_runs()
        return ApiEnvelope(
            request_id=f"req_{uuid4().hex[:12]}",
            status="succeeded",
            data={
                "version": 1,
                "exported_at": _now(),
                "runs": [_export_run(envelope) for envelope in runs],
                "count": len(runs),
            },
        )

    def rerun(self, run_id: str, request_override: CreateRunRequest | None = None) -> ApiEnvelope:
        """Create a new run from an explicit override or saved safe request snapshot."""
        original = self.get_run(run_id)
        if original.error and original.error.code == "run_not_found":
            return original
        request = request_override or self.store.get_request(run_id)
        if request is None:
            return _run_action_error(
                run_id,
                "rerun_not_available",
                f"Run '{run_id}' does not have a rerunnable request snapshot.",
                next_action="请从对应模块页面重新填写本次运行材料后再运行。",
            )
        return self.create_run(request)

    def _store_run(
        self,
        run_id: str,
        envelope: ApiEnvelope,
        *,
        request: CreateRunRequest | None = None,
    ) -> None:
        with self._lock:
            self._runs[run_id] = envelope
        self.store.upsert_run(envelope=envelope, request=request)
        if self.state_store is not None:
            self.state_store.put_state(envelope)

    def _is_cancelled(self, run_id: str) -> bool:
        if self.state_store is not None and self.state_store.is_cancelled(run_id):
            return True
        with self._lock:
            return run_id in self._cancelled_run_ids

    def _is_deleted(self, run_id: str) -> bool:
        if self.state_store is not None and self.state_store.is_deleted(run_id):
            return True
        with self._lock:
            return run_id in self._deleted_run_ids

    def _current_envelope(self, run_id: str) -> ApiEnvelope | None:
        with self._lock:
            return self._runs.get(run_id)

    def _current_steps(self, run_id: str, request: CreateRunRequest) -> list[WorkflowStep]:
        current = self._current_envelope(run_id)
        return current.workflow_steps if current else _initial_steps(request)

    def _progress_callback(
        self,
        request: CreateRunRequest,
        run_id: str,
        created_at: str,
        *,
        target_role: str,
        provider: str | None,
        model: str | None,
    ) -> Callable[[str], None]:
        def report(step_id: str) -> None:
            if self._is_cancelled(run_id):
                raise RunCancellationRequested("Run cancellation was requested.")
            if self.state_store is not None:
                self.state_store.heartbeat(run_id)
            current = self._current_envelope(run_id)
            if current and current.status == "cancelling":
                raise RunCancellationRequested("Run cancellation was requested.")
            envelope = _progress_envelope(
                request,
                run_id,
                created_at,
                target_role=target_role,
                provider=provider,
                model=model,
                current=current,
                step_id=step_id,
            )
            self._store_run(run_id, envelope)

        return report

    def _idempotent_active_run(self, request: CreateRunRequest) -> ApiEnvelope | None:
        if self.state_store is None:
            return None
        existing_run_id = self.state_store.idempotency_get(_idempotency_hash(self.session_id, request))
        if not existing_run_id:
            return None
        existing = self.get_run(existing_run_id)
        if existing.status in {"queued", "running", "cancelling", "succeeded"}:
            return existing
        return None

    def _record_idempotency(self, request: CreateRunRequest, run_id: str) -> None:
        if self.state_store is None:
            return
        self.state_store.idempotency_set(_idempotency_hash(self.session_id, request), run_id)

    def _recover_interrupted_runs(self) -> None:
        for run_id in self.store.active_run_ids():
            envelope = self.store.get_run(run_id)
            if envelope is None:
                continue
            recovered = _recovered_cancelled_envelope(envelope)
            self._store_run(run_id, recovered)


def _base_envelope(
    request: CreateRunRequest,
    run_id: str,
    created_at: str,
    *,
    target_role: str,
    provider: str | None,
    model: str | None,
    status: RunStatus,
    error: ApiError | None = None,
) -> ApiEnvelope:
    return ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        run_id=run_id,
        status=status,
        module=request.module,
        mode=request.mode,
        data=None,
        workflow_steps=_initial_steps(request),
        artifacts=[],
        error=error,
        meta=RunMeta(
            provider=provider,
            model=model,
            target_role=target_role,
            raw_inputs_saved=request.privacy.persist_raw_inputs,
            created_at=created_at,
            updated_at=_now(),
            queued_at=created_at,
        ),
    )


def _progress_envelope(
    request: CreateRunRequest,
    run_id: str,
    created_at: str,
    *,
    target_role: str,
    provider: str | None,
    model: str | None,
    current: ApiEnvelope | None,
    step_id: str,
) -> ApiEnvelope:
    steps = _steps_with_running_step(current.workflow_steps if current else _initial_steps(request), step_id)
    return ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        run_id=run_id,
        status="running",
        module=request.module,
        mode=request.mode,
        data=current.data if current else None,
        workflow_steps=steps,
        artifacts=current.artifacts if current else [],
        error=None,
        meta=_run_meta_for_progress(
            current,
            target_role=target_role,
            provider=provider,
            model=model,
            raw_inputs_saved=request.privacy.persist_raw_inputs,
            created_at=created_at,
        ),
    )


def _failed_envelope(
    request: CreateRunRequest,
    run_id: str,
    created_at: str,
    *,
    target_role: str,
    provider: str | None,
    model: str | None,
    error: ApiError,
    current_steps: list[WorkflowStep],
) -> ApiEnvelope:
    return ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        run_id=run_id,
        status="failed",
        module=request.module,
        mode=request.mode,
        data=None,
        workflow_steps=_steps_with_terminal_failure(current_steps),
        artifacts=[],
        error=error,
        meta=RunMeta(
            provider=provider,
            model=model,
            target_role=target_role,
            raw_inputs_saved=request.privacy.persist_raw_inputs,
            created_at=created_at,
            updated_at=_now(),
        ),
    )


def _run_meta_for_progress(
    current: ApiEnvelope | None,
    *,
    target_role: str,
    provider: str | None,
    model: str | None,
    raw_inputs_saved: bool,
    created_at: str,
) -> RunMeta:
    if current:
        return current.meta.model_copy(update={"updated_at": _now()})
    return RunMeta(
        provider=provider,
        model=model,
        target_role=target_role,
        raw_inputs_saved=raw_inputs_saved,
        created_at=created_at,
        updated_at=_now(),
        queued_at=created_at,
    )


def _cancelled_envelope(
    request: CreateRunRequest,
    run_id: str,
    created_at: str,
    *,
    target_role: str,
    provider: str | None,
    model: str | None,
) -> ApiEnvelope:
    return ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        run_id=run_id,
        status="cancelled",
        module=request.module,
        mode=request.mode,
        data=None,
        workflow_steps=[
            WorkflowStep(
                id=step.id,
                label=step.label,
                status="skipped",
                detail="用户已请求取消本次运行。",
            )
            for step in _initial_steps(request)
        ],
        artifacts=[],
        error=ApiError(
            code="run_cancelled",
            message=f"Run '{run_id}' was cancelled.",
            retryable=True,
            safe_to_show=True,
            details=_error_details(request),
            next_action="可以调整输入后重新运行。",
        ),
        meta=RunMeta(
            provider=provider,
            model=model,
            target_role=target_role,
            raw_inputs_saved=request.privacy.persist_raw_inputs,
            created_at=created_at,
            updated_at=_now(),
            queued_at=created_at,
            finished_at=_now(),
        ),
    )


def _cancelled_existing_envelope(envelope: ApiEnvelope) -> ApiEnvelope:
    """Return a terminal cancellation envelope from an existing run snapshot."""
    return ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        run_id=envelope.run_id,
        status="cancelled",
        module=envelope.module,
        mode=envelope.mode,
        data=envelope.data,
        workflow_steps=[
            WorkflowStep(
                id=step.id,
                label=step.label,
                status=_cancelled_step_status(step),
                detail="用户已请求取消本次运行。",
            )
            for step in envelope.workflow_steps
        ],
        artifacts=envelope.artifacts,
        error=ApiError(
            code="run_cancelled",
            message=f"Run '{envelope.run_id}' was cancelled.",
            retryable=True,
            safe_to_show=True,
            next_action="可以调整输入后重新运行。",
        ),
        meta=envelope.meta.model_copy(update={"updated_at": _now()}),
    )


def _recovered_cancelled_envelope(envelope: ApiEnvelope) -> ApiEnvelope:
    """Return a cancelled envelope for runs interrupted by service restart."""
    return ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        run_id=envelope.run_id,
        status="cancelled",
        module=envelope.module,
        mode=envelope.mode,
        data=envelope.data,
        workflow_steps=[
            WorkflowStep(
                id=step.id,
                label=step.label,
                status=_recovered_step_status(step),
                detail="服务重启后，本地后台任务状态已失效。",
            )
            for step in envelope.workflow_steps
        ],
        artifacts=envelope.artifacts,
        error=ApiError(
            code="run_interrupted",
            message=f"Run '{envelope.run_id}' was interrupted by API service restart.",
            retryable=True,
            safe_to_show=True,
            next_action="请检查已写出的 artifacts；如需完整结果，请重新运行。",
        ),
        meta=envelope.meta.model_copy(update={"updated_at": _now()}),
    )


def _run_action_error(run_id: str, code: str, message: str, *, next_action: str) -> ApiEnvelope:
    return ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        run_id=run_id,
        status="failed",
        error=ApiError(
            code=code,
            message=message,
            retryable=False,
            safe_to_show=True,
            next_action=next_action,
        ),
    )


def _delete_artifact_parent(path_text: str, reports_root: Path | str) -> None:
    artifact_path = Path(path_text)
    reports_root_path = Path(reports_root).resolve()
    parent = artifact_path.parent.resolve()
    if reports_root_path not in parent.parents and parent != reports_root_path:
        return
    if parent.is_dir():
        shutil.rmtree(parent)


def _export_run(envelope: ApiEnvelope) -> dict[str, Any]:
    summary = _history_run(envelope).model_dump(mode="json")
    return {
        **summary,
        "workflow_steps": [step.model_dump(mode="json") for step in envelope.workflow_steps],
        "artifacts": [artifact.model_dump(mode="json") for artifact in envelope.artifacts],
        "error": envelope.error.model_dump(mode="json") if envelope.error else None,
    }


def _llm_error(request: CreateRunRequest, exc: Exception) -> ApiError:
    message = str(exc)
    code = _llm_error_code(message)
    return ApiError(
        code=code,
        message=message,
        retryable=True,
        safe_to_show=True,
        details=_error_details(request),
        next_action=_llm_next_action(code),
    )


def _llm_error_code(message: str) -> str:
    if "llm_not_configured" in message:
        return "llm_not_configured"
    lowered = message.lower()
    if "401" in message or "unauthorized" in lowered or "invalid_api_key" in lowered:
        return "llm_auth_failed"
    if "schema 校验失败" in message or "schema validation" in lowered:
        return "schema_validation_failed"
    return "llm_request_failed"


def _llm_next_action(code: str) -> str:
    if code == "llm_auth_failed":
        return (
            "请检查 Settings 中临时填写的 API Key，或更新后端 .env 中对应 provider 的环境变量；"
            "401 通常表示 key 无效、过期、账户权限不足或 provider/model 与 key 不匹配。"
        )
    return "请检查 Settings 中的 provider/model/API key 或本地模型服务后重试。"


def _input_error(request: CreateRunRequest, exc: Exception) -> ApiError:
    message = str(exc)
    if "local_secret_store" in message:
        return ApiError(
            code="local_secret_missing",
            message=message,
            retryable=True,
            safe_to_show=True,
            details=_error_details(request),
            next_action="请先在 Settings 中保存当前 provider 的本地 API key，或改用会话 key / 后端环境变量。",
        )
    if isinstance(exc, SourceResolutionError):
        kind = _source_kind_from_message(str(exc))
        details = _error_details(request)
        if kind:
            details["kind"] = kind
        return ApiError(
            code="unsupported_source_kind",
            message=str(exc),
            retryable=False,
            safe_to_show=True,
            details=details,
            next_action="当前本地 API 第一版支持 text、saved_context 与 uploaded_file；历史 artifact 引用会在后续阶段接入。",
        )
    if "Uploaded file" in message or "uploaded file" in message:
        return ApiError(
            code="uploaded_file_not_found",
            message=message,
            retryable=True,
            safe_to_show=True,
            details=_error_details(request),
            next_action="请重新上传文件后再运行。",
        )
    return ApiError(
        code="missing_required_input",
        message=message,
        retryable=True,
        safe_to_show=True,
        details=_error_details(request),
        next_action="请补充本次运行需要的文本输入；文件上传和历史 artifact 引用会在后续阶段接入。",
    )


def _unexpected_error(request: CreateRunRequest, exc: Exception) -> ApiError:
    return ApiError(
        code="run_failed",
        message=str(exc),
        retryable=True,
        safe_to_show=True,
        details=_error_details(request),
        next_action="请保留 run_id 和错误信息，再检查后端日志或重试。",
    )


def _error_details(request: CreateRunRequest) -> dict[str, str]:
    details: dict[str, str] = {"module": request.module}
    if request.mode:
        details["mode"] = request.mode
    provider = request.llm.provider
    if provider:
        details["provider"] = provider
    return details


def _run_target_role(request: CreateRunRequest, context: object) -> str:
    request_role = request.inputs.target_role
    if isinstance(request_role, str) and request_role.strip():
        return request_role.strip()
    context_role = getattr(context, "target_role", "")
    if isinstance(context_role, str) and context_role.strip():
        return context_role.strip()
    return "未设置"


def _run_llm_summary(request: CreateRunRequest, context: object) -> tuple[str | None, str | None]:
    llm_settings = getattr(context, "llm", None)
    provider = request.llm.provider or getattr(llm_settings, "provider", None)
    model = request.llm.model or getattr(llm_settings, "model", None)
    return provider, model


def _history_run(envelope: ApiEnvelope) -> HistoryRun:
    return HistoryRun(
        run_id=envelope.run_id or "",
        module=envelope.module or "profile",
        mode=envelope.mode,
        status=envelope.status,
        target_role=envelope.meta.target_role or "未设置",
        provider=envelope.meta.provider or "environment",
        model=envelope.meta.model or "default",
        created_at=envelope.meta.created_at or "",
        updated_at=envelope.meta.updated_at,
        artifacts=len(envelope.artifacts),
        raw_inputs_saved=envelope.meta.raw_inputs_saved,
    )


def _finished_steps(request: CreateRunRequest, status: WorkflowStatus) -> list[WorkflowStep]:
    return [
        WorkflowStep(
            id=step.id,
            label=step.label,
            status=status,
            detail=_terminal_step_detail(step, status),
        )
        for step in _initial_steps(request)
    ]


def _envelope_with_running_step(envelope: ApiEnvelope, step_id: str | None) -> ApiEnvelope:
    if step_id is None:
        return envelope
    return envelope.model_copy(
        update={
            "workflow_steps": _steps_with_running_step(envelope.workflow_steps, step_id),
            "meta": envelope.meta.model_copy(update={"updated_at": _now()}),
        }
    )


def _steps_with_running_step(steps: list[WorkflowStep], step_id: str) -> list[WorkflowStep]:
    step_ids = [step.id for step in steps]
    if step_id not in step_ids:
        return steps
    running_index = step_ids.index(step_id)
    updated: list[WorkflowStep] = []
    for index, step in enumerate(steps):
        if index < running_index:
            updated.append(
                WorkflowStep(
                    id=step.id,
                    label=step.label,
                    status="succeeded",
                    detail=_terminal_step_detail(step, "succeeded"),
                )
            )
        elif index == running_index:
            updated.append(
                WorkflowStep(
                    id=step.id,
                    label=step.label,
                    status="running",
                    detail=_running_step_detail(step),
                )
            )
        else:
            updated.append(
                WorkflowStep(
                    id=step.id,
                    label=step.label,
                    status="pending",
                    detail=_pending_step_detail(step),
                )
            )
    return updated


def _steps_with_terminal_failure(steps: list[WorkflowStep]) -> list[WorkflowStep]:
    if not steps:
        return steps
    has_running = any(step.status == "running" for step in steps)
    failed_assigned = False
    updated: list[WorkflowStep] = []
    for step in steps:
        if step.status == "succeeded":
            updated.append(step)
            continue
        if step.status == "running" or (not has_running and not failed_assigned):
            updated.append(
                WorkflowStep(
                    id=step.id,
                    label=step.label,
                    status="failed",
                    detail="此阶段失败，详情见本次运行错误信息。",
                )
            )
            failed_assigned = True
            continue
        updated.append(
            WorkflowStep(
                id=step.id,
                label=step.label,
                status="skipped",
                detail="前序阶段失败，未继续执行。",
            )
        )
    return updated


def _cancelled_step_status(step: WorkflowStep) -> WorkflowStatus:
    if step.status == "succeeded":
        return "succeeded"
    if step.status == "running":
        return "failed"
    return "skipped"


def _recovered_step_status(step: WorkflowStep) -> WorkflowStatus:
    if step.status == "succeeded":
        return "succeeded"
    if step.status == "pending":
        return "skipped"
    return "failed"


def _first_step_id(request: CreateRunRequest) -> str | None:
    steps = _initial_steps(request)
    return steps[0].id if steps else None


def _running_step_detail(step: WorkflowStep) -> str:
    details = _step_details_by_id()
    return details.get(step.id, (step.detail, step.detail, step.detail))[1]


def _pending_step_detail(step: WorkflowStep) -> str:
    details = _step_details_by_id()
    return details.get(step.id, (step.detail, step.detail, step.detail))[0]


def _terminal_step_detail(step: WorkflowStep, status: WorkflowStatus) -> str:
    if status == "succeeded":
        details = _step_details_by_id()
        return details.get(step.id, (step.detail, step.detail, step.detail))[2]
    if status == "failed":
        return "此阶段失败，详情见本次运行错误信息。"
    if status == "skipped":
        return "前序阶段未完成，已跳过。"
    return step.detail


def _step_details_by_id() -> dict[str, tuple[str, str, str]]:
    return {
        "plan_search": (
            "等待根据 JD、简历和偏好规划 GitHub 搜索 query。",
            "正在根据 JD、简历和偏好规划 GitHub 搜索 query。",
            "已生成搜索 query 和项目方向判断。",
        ),
        "search_github": (
            "等待调用 GitHub Search 获取真实候选仓库。",
            "正在调用 GitHub Search 获取真实候选仓库。",
            "已获取并归一化候选仓库。",
        ),
        "enrich_evidence": (
            "等待抓取 README 与近期 commit 构建 evidence pool。",
            "正在抓取 README 与近期 commit 构建 evidence pool。",
            "已构建可校验的 GitHub evidence pool。",
        ),
        "profile_repositories": (
            "等待基于证据生成仓库画像。",
            "正在基于 README、commit 和 metadata 生成仓库画像。",
            "已生成仓库画像。",
        ),
        "evaluate_fit": (
            "等待评估仓库与 JD、简历、时间预算和偏好的匹配。",
            "正在评估仓库与 JD、简历、时间预算和偏好的匹配。",
            "已完成项目匹配评估。",
        ),
        "rank_projects": (
            "等待生成最终推荐、简历 bullet 和项目面试 Q&A。",
            "正在生成最终推荐、简历 bullet 和项目面试 Q&A。",
            "已生成最终项目研究结果。",
        ),
        "resume_project_analysis": (
            "等待分析简历中的已有项目。",
            "正在分析简历中的已有项目。",
            "已完成已有项目分析。",
        ),
        "job_readiness_plan": (
            "等待生成求职准备诊断。",
            "正在生成求职准备诊断。",
            "已完成求职准备诊断。",
        ),
        "resume_experience_rewrite": (
            "等待改写用户显式提供的经历。",
            "正在改写用户显式提供的经历。",
            "已完成简历经历优化。",
        ),
        "generate_interview": (
            "等待生成讲义、追问和检查清单。",
            "正在生成讲义、追问和检查清单。",
            "已完成面试准备内容生成。",
        ),
    }


def _validate_required_inputs(
    request: CreateRunRequest,
    context: object,
) -> ApiError | None:
    """Validate only first-order user inputs needed before a run can start."""
    context_resume = getattr(context, "resume_source", None)
    context_jd = getattr(context, "jd_source", None)
    context_topic = getattr(getattr(context, "interview", None), "topic", None)
    unsupported = _unsupported_source_error(request, context_jd, context_resume)
    if unsupported:
        return unsupported
    has_jd = _has_source(request.inputs.jd_source, context_jd)
    has_resume = _has_source(request.inputs.resume_source, context_resume)
    has_topic = (
        _has_text(request.inputs.topic)
        or _has_text(context_topic)
        or _has_text(request.inputs.follow_up)
    )

    if request.module == "project":
        if not has_jd:
            return _missing_input("project", None, "JD")
        if not has_resume:
            return _missing_input("project", None, "简历")
    if request.module == "profile" and request.mode != "rewrite" and not has_resume:
        return _missing_input("profile", request.mode, "简历")
    if request.module == "profile" and request.mode == "rewrite":
        if not _has_source(request.inputs.experience_source, None):
            return _missing_input(
                "profile",
                request.mode,
                "待改写经历",
                next_action="请在 Profile「经历改写」页面的待改写经历输入框中粘贴完整经历后再运行。",
            )
    if request.module == "interview" and request.mode == "knowledge_qa":
        if not has_topic and not has_jd:
            return _missing_input("interview", request.mode, "面试 topic 或 JD")
    if request.module == "interview" and request.mode == "mock_interview":
        if not has_resume:
            return _missing_input("interview", request.mode, "简历")
    return None


def _unsupported_source_error(
    request: CreateRunRequest,
    context_jd: object | None,
    context_resume: object | None,
) -> ApiError | None:
    sources: list[tuple[str, SourceRef | None, object | None]] = [
        ("jd_source", request.inputs.jd_source, context_jd),
        ("resume_source", request.inputs.resume_source, context_resume),
        ("experience_source", request.inputs.experience_source, None),
    ]
    for label, source, saved_source in sources:
        unsupported = _unsupported_source_ref(source, saved_source)
        if unsupported:
            details = _error_details(request)
            details["field"] = label
            details["kind"] = unsupported
            return ApiError(
                code="unsupported_source_kind",
                message=f"Source kind '{unsupported}' is reserved but not implemented yet.",
                retryable=False,
                safe_to_show=True,
                details=details,
                next_action="当前本地 API 第一版支持 text、saved_context 与 uploaded_file；历史 artifact 引用会在后续阶段接入。",
            )
    return None


def _unsupported_source_ref(source: SourceRef | None, saved_source: object | None) -> str | None:
    if source is None:
        return _unsupported_direct_source(saved_source)
    if source.kind == "saved_context":
        return _unsupported_direct_source(saved_source)
    return _unsupported_direct_source(source)


def _unsupported_direct_source(source: object | None) -> str | None:
    if source is None:
        return None
    kind = getattr(source, "kind", None)
    if kind in {"text", "saved_context", "uploaded_file"}:
        return None
    if kind == "artifact":
        return cast(str, kind)
    return None


def _has_source(source: object, saved_context_source: object | None) -> bool:
    """Return whether a source reference can satisfy first-order validation."""
    if source is None:
        return _has_source_ref(saved_context_source)
    kind = getattr(source, "kind", None)
    if kind == "saved_context":
        return _has_source_ref(saved_context_source)
    return _has_source_ref(source)


def _has_source_ref(source: object | None) -> bool:
    if source is None:
        return False
    kind = getattr(source, "kind", None)
    if kind == "text":
        return _has_text(getattr(source, "text", None))
    if kind == "uploaded_file":
        return _has_text(getattr(source, "file_id", None))
    if kind == "artifact":
        return _has_text(getattr(source, "artifact_id", None))
    return False


def _has_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _missing_input(
    module: str,
    mode: object,
    label: str,
    *,
    next_action: str | None = None,
) -> ApiError:
    details = {"module": module}
    if mode:
        details["mode"] = str(mode)
    return ApiError(
        code="missing_required_input",
        message=f"Missing required input: {label}.",
        retryable=True,
        safe_to_show=True,
        details=details,
        next_action=next_action or f"请先在 Settings 中补充{label}，或在本次运行请求中显式提供。",
    )


def http_status_for_envelope(envelope: ApiEnvelope) -> int:
    """Map a unified API envelope to the HTTP status promised by the contract."""
    if envelope.error is None:
        return 200
    return http_status_for_error_code(envelope.error.code)


def http_status_for_error_code(code: str) -> int:
    """Return the HTTP status for one API error code."""
    if code in {
        "missing_required_input",
        "request_validation_failed",
        "unsupported_mode",
        "unsupported_source_kind",
        "upload_failed",
        "upload_cleanup_failed",
        "secret_store_failed",
    }:
        return 422
    if code in {
        "llm_not_configured",
        "llm_auth_failed",
        "local_secret_missing",
        "privacy_confirmation_required",
        "run_not_cancellable",
        "run_not_deletable",
        "rerun_not_available",
        "feedback_not_configured",
    }:
        return 409
    if code in {"run_queue_full", "session_run_limit_exceeded"}:
        return 429
    if code in {"run_cancelled", "run_interrupted"}:
        return 200
    if code in {
        "llm_request_failed",
        "llm_validation_failed",
        "schema_validation_failed",
        "github_search_failed",
        "feedback_delivery_failed",
        "redis_unavailable",
        "run_enqueue_failed",
        "run_worker_failed",
        "run_worker_timeout",
    }:
        return 502
    if code in {"run_not_found", "artifact_not_found", "uploaded_file_not_found"}:
        return 404
    return 500


def _idempotency_hash(session_id: str, request: CreateRunRequest) -> str:
    payload: dict[str, Any] = {
        "session_id": session_id,
        "request": request.model_dump(mode="json"),
    }
    request_payload = payload.get("request")
    api_key_source = (
        request_payload.get("llm", {}).get("api_key_source", {})
        if isinstance(request_payload, dict)
        else {}
    )
    if isinstance(api_key_source, dict):
        api_key_source["value"] = "***"
    rendered = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(rendered.encode("utf-8")).hexdigest()


def _elapsed_ms(start_iso: str | None, end_iso: str | None) -> int | None:
    if not start_iso or not end_iso:
        return None
    try:
        start = datetime.fromisoformat(start_iso)
        end = datetime.fromisoformat(end_iso)
    except ValueError:
        return None
    return max(0, int((end - start).total_seconds() * 1000))


def _positive_int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _run_queue_full_error(*, active_count: int, config: RunConcurrencyConfig) -> ApiError:
    return ApiError(
        code="run_queue_full",
        message="当前使用人数较多，请稍后重试。",
        retryable=True,
        safe_to_show=True,
        details={
            "active_count": str(active_count),
            "max_active_runs": str(config.max_active_runs),
        },
        next_action="请等待已有任务完成后再重新提交。",
    )


def _session_run_limit_error(*, session_id: str, config: RunConcurrencyConfig) -> ApiError:
    del session_id
    return ApiError(
        code="session_run_limit_exceeded",
        message="当前使用人数较多，请稍后重试。",
        retryable=True,
        safe_to_show=True,
        details={
            "max_session_active_runs": str(config.max_session_active_runs),
            "max_session_running_runs": str(config.max_session_running_runs),
        },
        next_action="请等待当前会话已有任务完成后再重新提交。",
    )


def _source_kind_from_message(message: str) -> str | None:
    marker = "Source kind '"
    if marker not in message:
        return None
    tail = message.split(marker, 1)[1]
    return tail.split("'", 1)[0] or None


def _initial_steps(request: CreateRunRequest) -> list[WorkflowStep]:
    if request.module == "project":
        return [
            WorkflowStep(
                id="plan_search",
                label="规划搜索",
                status="pending",
                detail=_step_details_by_id()["plan_search"][0],
            ),
            WorkflowStep(
                id="search_github",
                label="搜索候选仓库",
                status="pending",
                detail=_step_details_by_id()["search_github"][0],
            ),
            WorkflowStep(
                id="enrich_evidence",
                label="补全 GitHub 证据",
                status="pending",
                detail=_step_details_by_id()["enrich_evidence"][0],
            ),
            WorkflowStep(
                id="profile_repositories",
                label="生成仓库画像",
                status="pending",
                detail=_step_details_by_id()["profile_repositories"][0],
            ),
            WorkflowStep(
                id="evaluate_fit",
                label="评估用户匹配",
                status="pending",
                detail=_step_details_by_id()["evaluate_fit"][0],
            ),
            WorkflowStep(
                id="rank_projects",
                label="生成最终推荐",
                status="pending",
                detail=_step_details_by_id()["rank_projects"][0],
            ),
        ]
    if request.module == "profile":
        if request.mode == "projects":
            step_id = "resume_project_analysis"
            label = "已有项目分析"
        elif request.mode == "readiness":
            step_id = "job_readiness_plan"
            label = "求职准备诊断"
        else:
            step_id = "resume_experience_rewrite"
            label = "简历经历优化"
        return [
            WorkflowStep(
                id=step_id,
                label=label,
                status="pending",
                detail=_step_details_by_id()[step_id][0],
            )
        ]
    return [
        WorkflowStep(
            id="generate_interview",
            label="生成问答或模拟面试",
            status="pending",
            detail=_step_details_by_id()["generate_interview"][0],
        )
    ]


def _now() -> str:
    return datetime.now(UTC).isoformat()
