"""Minimal LLM validation endpoint."""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse

from career_agent.llm import LLMClient, LLMUnavailable
from career_copilot_api.schemas.common import ApiEnvelope, ApiError
from career_copilot_api.schemas.secrets import LLMValidationRequest, LLMValidationResult
from career_copilot_api.services.run_service import http_status_for_envelope
from career_copilot_api.services.runner_service import (
    SourceResolutionError,
    resolve_llm_config,
)
from career_copilot_api.services.secret_service import SecretService
from career_copilot_api.services.session_service import SESSION_HEADER

router = APIRouter(prefix="/api/llm", tags=["llm"])

VALIDATION_PROMPT = "请只回复两个汉字：可用"


def secret_service(
    request: Request,
    x_career_session_id: str | None = Header(default=None, alias=SESSION_HEADER),
) -> SecretService:
    """Return the app-scoped local secret service."""
    if x_career_session_id:
        return request.app.state.session_service_registry.services_for(x_career_session_id).secret_service
    return request.app.state.secret_service


@router.post("/validate", response_model=ApiEnvelope)
def validate_llm(
    payload: LLMValidationRequest,
    request: Request,
    service: SecretService = Depends(secret_service),
) -> ApiEnvelope | JSONResponse:
    """Run a tiny provider round-trip without storing or echoing the API key."""
    context = request.app.state.context_service.get_default_context()
    try:
        config = resolve_llm_config(payload.llm, context.llm, service)
        config = config.__class__.from_values(
            provider=config.provider,
            model=config.model,
            api_key=config.api_key,
            base_url=config.base_url,
            temperature=0,
            max_tokens=16,
            json_mode=False,
            timeout=min(config.timeout or 15, 20),
            fallback_provider=config.fallback_provider,
        )
        sample = LLMClient(config).generate(VALIDATION_PROMPT).strip()
    except SourceResolutionError as exc:
        envelope = _validation_error(
            code="local_secret_missing",
            message=str(exc),
            next_action="请先保存当前 provider 的本地 API key，或改用本次会话 key / 后端环境变量。",
        )
        return JSONResponse(
            status_code=http_status_for_envelope(envelope),
            content=envelope.model_dump(mode="json"),
        )
    except (LLMUnavailable, ValueError) as exc:
        envelope = _validation_error(
            code="llm_validation_failed",
            message=str(exc),
            next_action="请检查 provider、model、base URL、API key 和网络连通性后再验证。",
        )
        return JSONResponse(status_code=502, content=envelope.model_dump(mode="json"))

    result = LLMValidationResult(
        ok=True,
        provider=config.provider,
        model=config.model,
        sample=sample[:80] or "ok",
    )
    return ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        status="succeeded",
        data=result.model_dump(mode="json"),
    )


def _validation_error(*, code: str, message: str, next_action: str) -> ApiEnvelope:
    return ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        status="failed",
        error=ApiError(
            code=code,
            message=message,
            retryable=True,
            safe_to_show=True,
            next_action=next_action,
        ),
    )
