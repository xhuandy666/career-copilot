"""Optional Redis runtime primitives for V0.5 run execution."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from career_copilot_api.schemas.common import ApiEnvelope, ApiError

RUN_BACKEND_ENV = "CAREER_COPILOT_RUN_BACKEND"
REDIS_URL_ENV = "CAREER_COPILOT_REDIS_URL"
REDIS_KEY_PREFIX_ENV = "CAREER_COPILOT_REDIS_KEY_PREFIX"
REDIS_QUEUE_NAME_ENV = "CAREER_COPILOT_REDIS_QUEUE_NAME"
REDIS_RUN_TTL_ENV = "CAREER_COPILOT_REDIS_RUN_TTL_SECONDS"
REDIS_HEARTBEAT_TTL_ENV = "CAREER_COPILOT_REDIS_HEARTBEAT_TTL_SECONDS"
REDIS_JOB_TIMEOUT_ENV = "CAREER_COPILOT_REDIS_JOB_TIMEOUT_SECONDS"
WORKER_CONCURRENCY_ENV = "CAREER_COPILOT_WORKER_CONCURRENCY"
IDEMPOTENCY_TTL_ENV = "CAREER_COPILOT_RUN_IDEMPOTENCY_TTL_SECONDS"
ENABLE_GITHUB_CACHE_ENV = "CAREER_COPILOT_ENABLE_GITHUB_CACHE"
ENABLE_LLM_TASK_CACHE_ENV = "CAREER_COPILOT_ENABLE_LLM_TASK_CACHE"
DEFAULT_REDIS_URL = "redis://redis:6379/0"
DEFAULT_PREFIX = "career"
DEFAULT_QUEUE_NAME = "career-copilot-runs"
DEFAULT_RUN_TTL_SECONDS = 86400
DEFAULT_HEARTBEAT_TTL_SECONDS = 300
DEFAULT_JOB_TIMEOUT_SECONDS = 900
DEFAULT_WORKER_CONCURRENCY = 1
DEFAULT_IDEMPOTENCY_TTL_SECONDS = 1800


class RedisRuntimeError(RuntimeError):
    """Raised when optional Redis runtime functionality is unavailable."""


@dataclass(frozen=True)
class RedisRuntimeConfig:
    """Environment-backed Redis runtime configuration."""

    backend: str = "threadpool"
    url: str = DEFAULT_REDIS_URL
    key_prefix: str = DEFAULT_PREFIX
    queue_name: str = DEFAULT_QUEUE_NAME
    run_ttl_seconds: int = DEFAULT_RUN_TTL_SECONDS
    heartbeat_ttl_seconds: int = DEFAULT_HEARTBEAT_TTL_SECONDS
    job_timeout_seconds: int = DEFAULT_JOB_TIMEOUT_SECONDS
    worker_concurrency: int = DEFAULT_WORKER_CONCURRENCY
    idempotency_ttl_seconds: int = DEFAULT_IDEMPOTENCY_TTL_SECONDS
    enable_github_cache: bool = True
    enable_llm_task_cache: bool = False

    @classmethod
    def from_env(cls) -> RedisRuntimeConfig:
        """Build Redis runtime config from environment variables."""
        backend = os.getenv(RUN_BACKEND_ENV, "threadpool").strip().lower() or "threadpool"
        if backend not in {"threadpool", "redis"}:
            backend = "threadpool"
        return cls(
            backend=backend,
            url=os.getenv(REDIS_URL_ENV, DEFAULT_REDIS_URL).strip() or DEFAULT_REDIS_URL,
            key_prefix=_safe_key_part(os.getenv(REDIS_KEY_PREFIX_ENV, DEFAULT_PREFIX), DEFAULT_PREFIX),
            queue_name=_safe_key_part(os.getenv(REDIS_QUEUE_NAME_ENV, DEFAULT_QUEUE_NAME), DEFAULT_QUEUE_NAME),
            run_ttl_seconds=_positive_int_env(REDIS_RUN_TTL_ENV, DEFAULT_RUN_TTL_SECONDS),
            heartbeat_ttl_seconds=_positive_int_env(
                REDIS_HEARTBEAT_TTL_ENV,
                DEFAULT_HEARTBEAT_TTL_SECONDS,
            ),
            job_timeout_seconds=_positive_int_env(REDIS_JOB_TIMEOUT_ENV, DEFAULT_JOB_TIMEOUT_SECONDS),
            worker_concurrency=_positive_int_env(WORKER_CONCURRENCY_ENV, DEFAULT_WORKER_CONCURRENCY),
            idempotency_ttl_seconds=_positive_int_env(
                IDEMPOTENCY_TTL_ENV,
                DEFAULT_IDEMPOTENCY_TTL_SECONDS,
            ),
            enable_github_cache=_bool_env(ENABLE_GITHUB_CACHE_ENV, True),
            enable_llm_task_cache=_bool_env(ENABLE_LLM_TASK_CACHE_ENV, False),
        )

    @property
    def is_redis_backend(self) -> bool:
        """Return whether API run creation should enqueue to Redis."""
        return self.backend == "redis"


class RedisClientFactory:
    """Create optional Redis clients without making Redis a hard import for threadpool mode."""

    def __init__(self, config: RedisRuntimeConfig | None = None):
        """Create a Redis client factory."""
        self.config = config or RedisRuntimeConfig.from_env()

    def create(self) -> Any:
        """Return a Redis client or raise RedisRuntimeError."""
        try:
            import redis  # type: ignore[import-not-found]
        except Exception as exc:  # pragma: no cover - exercised when dependency is absent
            raise RedisRuntimeError("Python package 'redis' is not installed.") from exc
        try:
            client = redis.Redis.from_url(self.config.url, decode_responses=True)
            client.ping()
        except Exception as exc:
            raise RedisRuntimeError("Redis is unavailable.") from exc
        return client


class RedisRunStateStore:
    """Short-lived Redis state/progress/cancel/heartbeat storage."""

    def __init__(self, client: Any, config: RedisRuntimeConfig | None = None):
        """Create a Redis run state store."""
        self.client = client
        self.config = config or RedisRuntimeConfig.from_env()

    def put_state(self, envelope: ApiEnvelope) -> None:
        """Store one hot run envelope with TTL."""
        if not envelope.run_id:
            return
        self.client.setex(
            self._key("run", envelope.run_id, "state"),
            self.config.run_ttl_seconds,
            envelope.model_dump_json(),
        )
        self.client.setex(
            self._key("run", envelope.run_id, "progress"),
            self.config.run_ttl_seconds,
            json.dumps(
                {
                    "run_id": envelope.run_id,
                    "status": envelope.status,
                    "workflow_steps": [
                        step.model_dump(mode="json") for step in envelope.workflow_steps
                    ],
                    "updated_at": envelope.meta.updated_at,
                },
                ensure_ascii=False,
            ),
        )

    def get_state(self, run_id: str) -> ApiEnvelope | None:
        """Return a hot run envelope if available."""
        payload = self.client.get(self._key("run", run_id, "state"))
        if not payload:
            return None
        return ApiEnvelope.model_validate(json.loads(str(payload)))

    def set_cancelled(self, run_id: str) -> None:
        """Set the cancellation token for a run."""
        self.client.setex(
            self._key("run", run_id, "cancel"),
            self.config.run_ttl_seconds,
            "1",
        )

    def is_cancelled(self, run_id: str) -> bool:
        """Return whether a run has a Redis cancellation token."""
        return bool(self.client.exists(self._key("run", run_id, "cancel")))

    def set_deleted(self, run_id: str) -> None:
        """Set a short-lived tombstone so workers do not recreate deleted runs."""
        self.client.setex(
            self._key("run", run_id, "deleted"),
            self.config.run_ttl_seconds,
            "1",
        )

    def is_deleted(self, run_id: str) -> bool:
        """Return whether a run was deleted while a worker was still unwinding."""
        return bool(self.client.exists(self._key("run", run_id, "deleted")))

    def heartbeat(self, run_id: str) -> None:
        """Refresh worker heartbeat for one running run."""
        self.client.setex(
            self._key("run", run_id, "heartbeat"),
            self.config.heartbeat_ttl_seconds,
            _now(),
        )

    def has_heartbeat(self, run_id: str) -> bool:
        """Return whether a run still has a fresh heartbeat key."""
        return bool(self.client.exists(self._key("run", run_id, "heartbeat")))

    def idempotency_get(self, key_hash: str) -> str | None:
        """Return a previously associated run id for an idempotency hash."""
        value = self.client.get(self._key("idempotency", key_hash))
        return str(value) if value else None

    def idempotency_set(self, key_hash: str, run_id: str) -> None:
        """Associate an idempotency hash with a run id."""
        self.client.setex(
            self._key("idempotency", key_hash),
            self.config.idempotency_ttl_seconds,
            run_id,
        )

    def delete_run_keys(self, run_id: str) -> None:
        """Delete hot runtime keys for a run."""
        self.client.delete(
            self._key("run", run_id, "state"),
            self._key("run", run_id, "progress"),
            self._key("run", run_id, "cancel"),
            self._key("run", run_id, "heartbeat"),
        )

    def _key(self, *parts: str) -> str:
        return ":".join([self.config.key_prefix, *parts])


class RedisRunQueue:
    """Tiny Redis list queue for run jobs."""

    def __init__(self, client: Any, config: RedisRuntimeConfig | None = None):
        """Create a Redis-backed queue."""
        self.client = client
        self.config = config or RedisRuntimeConfig.from_env()

    def enqueue(self, *, run_id: str, session_id: str, created_at: str) -> None:
        """Push one run job into the pending queue."""
        payload = {
            "run_id": run_id,
            "session_id": session_id,
            "created_at": created_at,
            "queue_name": self.config.queue_name,
            "schema_version": 1,
        }
        self.client.lpush(self._pending_key(), json.dumps(payload, ensure_ascii=False))

    def dequeue(self, *, timeout_seconds: int = 5) -> dict[str, Any] | None:
        """Block for one pending run job."""
        item = self.client.brpop(self._pending_key(), timeout=timeout_seconds)
        if not item:
            return None
        _queue, payload = item
        return json.loads(str(payload))

    def _pending_key(self) -> str:
        return ":".join([self.config.key_prefix, "queue", self.config.queue_name, "pending"])


class RedisRunConcurrencyLimiter:
    """Redis-backed active and running run limiter."""

    def __init__(self, client: Any, config: Any, redis_config: RedisRuntimeConfig | None = None):
        """Create a Redis limiter."""
        self.client = client
        self.config = config
        self.redis_config = redis_config or RedisRuntimeConfig.from_env()

    def try_reserve(self, *, run_id: str, session_id: str) -> Any | None:
        """Reserve an active run slot."""
        active_key = self._key("limiter", "active")
        session_active_key = self._key("limiter", "session", session_id, "active")
        run_key = self._key("limiter", "run", run_id)
        active_count = int(self.client.scard(active_key) or 0)
        if active_count >= self.config.max_active_runs:
            return _run_queue_full_error(active_count=active_count, config=self.config)
        session_active = int(self.client.scard(session_active_key) or 0)
        if session_active >= self.config.max_session_active_runs:
            return _session_run_limit_error(session_id=session_id, config=self.config)
        pipe = self.client.pipeline()
        pipe.sadd(active_key, run_id)
        pipe.sadd(session_active_key, run_id)
        pipe.hset(run_key, mapping={"session_id": session_id, "running": "0"})
        for key in (active_key, session_active_key, run_key):
            pipe.expire(key, self.redis_config.run_ttl_seconds)
        pipe.execute()
        return None

    def wait_to_start(self, *, run_id: str, cancel_requested: Any) -> bool:
        """Wait until this run can consume a per-session running slot."""
        run_key = self._key("limiter", "run", run_id)
        while True:
            if cancel_requested():
                return False
            session_id = self.client.hget(run_key, "session_id")
            if not session_id:
                return False
            session_running_key = self._key("limiter", "session", str(session_id), "running")
            session_running = int(self.client.scard(session_running_key) or 0)
            if session_running < self.config.max_session_running_runs:
                pipe = self.client.pipeline()
                pipe.sadd(session_running_key, run_id)
                pipe.hset(run_key, "running", "1")
                pipe.expire(session_running_key, self.redis_config.run_ttl_seconds)
                pipe.expire(run_key, self.redis_config.run_ttl_seconds)
                pipe.execute()
                return True
            time.sleep(0.2)

    def release(self, run_id: str) -> None:
        """Release Redis limiter accounting for a run."""
        run_key = self._key("limiter", "run", run_id)
        session_id = self.client.hget(run_key, "session_id")
        pipe = self.client.pipeline()
        pipe.srem(self._key("limiter", "active"), run_id)
        if session_id:
            pipe.srem(self._key("limiter", "session", str(session_id), "active"), run_id)
            pipe.srem(self._key("limiter", "session", str(session_id), "running"), run_id)
        pipe.delete(run_key)
        pipe.execute()

    def _key(self, *parts: str) -> str:
        return ":".join([self.redis_config.key_prefix, *parts])


def redis_health(config: RedisRuntimeConfig | None = None) -> dict[str, object]:
    """Return non-sensitive Redis health details."""
    resolved = config or RedisRuntimeConfig.from_env()
    result: dict[str, object] = {
        "backend": resolved.backend,
        "configured": bool(resolved.url),
        "available": False,
        "queue_name": resolved.queue_name,
    }
    try:
        RedisClientFactory(resolved).create()
    except RedisRuntimeError as exc:
        result["error"] = str(exc)
        return result
    result["available"] = True
    return result


def _run_queue_full_error(*, active_count: int, config: Any) -> ApiError:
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


def _session_run_limit_error(*, session_id: str, config: Any) -> ApiError:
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


def _safe_key_part(value: str | None, default: str) -> str:
    text = (value or default).strip()
    if not text:
        return default
    return "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in text)


def _positive_int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _bool_env(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _now() -> str:
    return datetime.now(UTC).isoformat()
