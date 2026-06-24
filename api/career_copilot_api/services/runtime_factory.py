"""Factories for app/session/worker run runtime wiring."""

from __future__ import annotations

from concurrent.futures import Executor
from pathlib import Path
from typing import Any

from career_copilot_api.services.context_service import ContextService
from career_copilot_api.services.redis_runtime import (
    RedisClientFactory,
    RedisRunConcurrencyLimiter,
    RedisRunQueue,
    RedisRunStateStore,
    RedisRuntimeConfig,
    RedisRuntimeError,
)
from career_copilot_api.services.run_payload_store import RunPayloadStore
from career_copilot_api.services.run_service import (
    RedisRunScheduler,
    RunConcurrencyConfig,
    RunConcurrencyLimiter,
    RunScheduler,
    RunService,
    UnavailableRunScheduler,
)
from career_copilot_api.services.run_store import WebRunStore
from career_copilot_api.services.runner_service import ModuleRunner


class RunRuntime:
    """Shared run runtime components."""

    def __init__(
        self,
        *,
        backend_config: RedisRuntimeConfig,
        concurrency_config: RunConcurrencyConfig,
        limiter: Any,
        redis_client: Any | None = None,
        state_store: RedisRunStateStore | None = None,
        queue: RedisRunQueue | None = None,
        payload_store: RunPayloadStore | None = None,
        redis_error: str | None = None,
    ):
        """Create a run runtime container."""
        self.backend_config = backend_config
        self.concurrency_config = concurrency_config
        self.limiter = limiter
        self.redis_client = redis_client
        self.state_store = state_store
        self.queue = queue
        self.payload_store = payload_store or RunPayloadStore()
        self.redis_error = redis_error

    @property
    def backend(self) -> str:
        """Return the configured run backend name."""
        return self.backend_config.backend


def create_run_runtime(
    *,
    concurrency_config: RunConcurrencyConfig | None = None,
    backend_config: RedisRuntimeConfig | None = None,
) -> RunRuntime:
    """Create shared runtime components for API services."""
    resolved_concurrency = concurrency_config or RunConcurrencyConfig.from_env()
    resolved_backend = backend_config or RedisRuntimeConfig.from_env()
    payload_store = RunPayloadStore()
    if not resolved_backend.is_redis_backend:
        return RunRuntime(
            backend_config=resolved_backend,
            concurrency_config=resolved_concurrency,
            limiter=RunConcurrencyLimiter(resolved_concurrency),
            payload_store=payload_store,
        )
    try:
        redis_client = RedisClientFactory(resolved_backend).create()
    except RedisRuntimeError as exc:
        return RunRuntime(
            backend_config=resolved_backend,
            concurrency_config=resolved_concurrency,
            limiter=RunConcurrencyLimiter(resolved_concurrency),
            payload_store=payload_store,
            redis_error=str(exc),
        )
    return RunRuntime(
        backend_config=resolved_backend,
        concurrency_config=resolved_concurrency,
        limiter=RedisRunConcurrencyLimiter(redis_client, resolved_concurrency, resolved_backend),
        redis_client=redis_client,
        state_store=RedisRunStateStore(redis_client, resolved_backend),
        queue=RedisRunQueue(redis_client, resolved_backend),
        payload_store=payload_store,
    )


def create_run_service(
    *,
    context_service: ContextService,
    runner: ModuleRunner,
    runtime: RunRuntime,
    executor: Executor | None = None,
    store: WebRunStore | None = None,
    session_id: str,
) -> RunService:
    """Create a RunService using the configured backend."""
    scheduler: RunScheduler | None = None
    recover_interrupted = True
    if runtime.backend_config.is_redis_backend:
        recover_interrupted = False
        if runtime.queue is not None and runtime.state_store is not None:
            scheduler = RedisRunScheduler(
                queue=runtime.queue,
                state_store=runtime.state_store,
                payload_store=runtime.payload_store,
            )
        else:
            scheduler = UnavailableRunScheduler(
                code="redis_unavailable",
                message="Redis 运行队列暂时不可用，请稍后重试。",
            )
    return RunService(
        context_service,
        runner,
        executor=executor,
        store=store,
        concurrency_limiter=runtime.limiter,
        session_id=session_id,
        scheduler=scheduler,
        state_store=runtime.state_store,
        payload_store=runtime.payload_store,
        recover_interrupted_runs=recover_interrupted,
    )


def create_worker_run_service(
    *,
    session_id: str,
    context_service: ContextService,
    runner: ModuleRunner,
    runtime: RunRuntime,
    store_path: Path,
) -> RunService:
    """Create a worker-side RunService for one session."""
    return RunService(
        context_service,
        runner,
        store=WebRunStore(store_path),
        concurrency_limiter=runtime.limiter,
        session_id=session_id,
        state_store=runtime.state_store,
        payload_store=runtime.payload_store,
        recover_interrupted_runs=False,
    )
