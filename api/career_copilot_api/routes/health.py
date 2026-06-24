"""Health endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request

from career_agent.llm import SUPPORTED_PROVIDERS
from career_copilot_api.services.redis_runtime import RedisRuntimeConfig, redis_health

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health(request: Request) -> dict[str, object]:
    """Return local API health and provider capabilities."""
    runtime = getattr(request.app.state, "run_runtime", None)
    backend_config = getattr(runtime, "backend_config", None) or RedisRuntimeConfig.from_env()
    redis = redis_health(backend_config)
    if runtime is not None and getattr(runtime, "redis_error", None):
        redis["error"] = runtime.redis_error
    return {
        "status": "ok",
        "version": "0.2-local",
        "storage": "local",
        "run_backend": backend_config.backend,
        "redis": redis,
        "llm_providers": sorted(SUPPORTED_PROVIDERS),
    }
