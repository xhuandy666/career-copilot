"""Redis worker entrypoint for V0.5 run execution."""

from __future__ import annotations

import logging
import signal
import time
from pathlib import Path
from threading import Event, Thread
from typing import Any

from career_copilot_api.services.context_service import ContextService
from career_copilot_api.services.file_service import FileService
from career_copilot_api.services.redis_runtime import RedisRuntimeConfig
from career_copilot_api.services.run_payload_store import RunPayloadStore
from career_copilot_api.services.run_service import (
    LEGACY_SESSION_ID,
    _run_llm_summary,
    _run_target_role,
)
from career_copilot_api.services.runner_service import ModuleRunner
from career_copilot_api.services.runtime_factory import (
    create_run_runtime,
    create_worker_run_service,
)
from career_copilot_api.services.secret_service import SecretService
from career_copilot_api.services.session_service import DEFAULT_SESSION_ROOT

LOG = logging.getLogger("career_copilot_worker")
REPORTS_ROOT = Path("reports/web")


def main() -> int:
    """Run the Redis worker loop."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    stop = _StopFlag()
    signal.signal(signal.SIGTERM, stop.handle)
    signal.signal(signal.SIGINT, stop.handle)
    runtime = create_run_runtime(backend_config=RedisRuntimeConfig.from_env())
    if not runtime.backend_config.is_redis_backend:
        LOG.info("Worker idle because CAREER_COPILOT_RUN_BACKEND is %s", runtime.backend)
        while not stop.value:
            time.sleep(1.0)
        return 0
    if runtime.queue is None:
        LOG.error("Worker cannot start: %s", runtime.redis_error or "Redis queue unavailable")
        return 1
    LOG.info("Worker started queue=%s concurrency=%s", runtime.backend_config.queue_name, runtime.backend_config.worker_concurrency)
    payload_store = runtime.payload_store or RunPayloadStore()
    while not stop.value:
        job = runtime.queue.dequeue(timeout_seconds=5)
        if job is None:
            continue
        _handle_job(job, runtime, payload_store)
    LOG.info("Worker stopped")
    return 0


class _StopFlag:
    """Mutable stop flag for signal handlers."""

    def __init__(self) -> None:
        self.value = False

    def handle(self, signum: int, frame: object) -> None:
        del signum, frame
        self.value = True


def _handle_job(job: dict[str, Any], runtime: object, payload_store: RunPayloadStore) -> None:
    run_id = str(job.get("run_id") or "")
    session_id = str(job.get("session_id") or LEGACY_SESSION_ID)
    if not run_id:
        LOG.warning("Skipping job without run_id")
        return
    payload = payload_store.load(run_id=run_id, session_id=session_id)
    if payload is None:
        LOG.warning("Skipping run %s because payload is missing", run_id)
        return
    services = _worker_services(session_id=session_id, runtime=runtime)
    run = services.get_run(run_id)
    if run.status not in {"queued", "running", "cancelling"}:
        LOG.info("Skipping terminal run %s status=%s", run_id, run.status)
        payload_store.delete(run_id=run_id, session_id=session_id)
        return
    if services._is_cancelled(run_id):  # noqa: SLF001 - worker shares RunService cancellation semantics.
        services.cancel_run(run_id)
        payload_store.delete(run_id=run_id, session_id=session_id)
        return
    target_role = _run_target_role(payload.request, payload.context)
    provider, model = _run_llm_summary(payload.request, payload.context)
    LOG.info("Worker executing run=%s session=%s module=%s", run_id, session_id, payload.request.module)
    stop_heartbeat = _start_heartbeat(runtime, run_id)
    try:
        services.execute_existing_run(
            payload.request,
            payload.context,
            run_id,
            payload.created_at,
            target_role,
            provider,
            model,
        )
    finally:
        stop_heartbeat()


def _start_heartbeat(runtime: object, run_id: str):
    state_store = getattr(runtime, "state_store", None)
    if state_store is None:
        return lambda: None
    stop = Event()

    def beat() -> None:
        while not stop.is_set():
            state_store.heartbeat(run_id)
            stop.wait(5.0)

    thread = Thread(target=beat, daemon=True)
    thread.start()

    def finish() -> None:
        stop.set()
        thread.join(timeout=1.0)

    return finish


def _worker_services(*, session_id: str, runtime: object):
    if session_id == LEGACY_SESSION_ID:
        context_service = ContextService()
        file_service = FileService()
        secret_service = SecretService()
        runner = ModuleRunner(file_service=file_service, secret_service=secret_service)
        return create_worker_run_service(
            session_id=session_id,
            context_service=context_service,
            runner=runner,
            runtime=runtime,  # type: ignore[arg-type]
            store_path=Path(".career-agent/web-runs.sqlite3"),
        )
    session_root = DEFAULT_SESSION_ROOT / session_id
    context_service = ContextService(session_root / "web-context.json")
    file_service = FileService(session_root / "uploads")
    secret_service = SecretService(session_root / "web-secrets.json")
    runner = ModuleRunner(
        REPORTS_ROOT / "sessions" / session_id,
        file_service=file_service,
        secret_service=secret_service,
    )
    return create_worker_run_service(
        session_id=session_id,
        context_service=context_service,
        runner=runner,
        runtime=runtime,  # type: ignore[arg-type]
        store_path=session_root / "web-runs.sqlite3",
    )


if __name__ == "__main__":
    raise SystemExit(main())
