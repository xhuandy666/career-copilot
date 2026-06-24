"""Local secret store endpoints."""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse

from career_copilot_api.schemas.common import ApiEnvelope, ApiError
from career_copilot_api.schemas.secrets import LocalSecretUpsertRequest
from career_copilot_api.services.run_service import http_status_for_envelope
from career_copilot_api.services.secret_service import SecretService, SecretStoreError
from career_copilot_api.services.session_service import SESSION_HEADER

router = APIRouter(prefix="/api/secrets", tags=["secrets"])


def secret_service(
    request: Request,
    x_career_session_id: str | None = Header(default=None, alias=SESSION_HEADER),
) -> SecretService:
    """Return the app-scoped local secret service."""
    if x_career_session_id:
        return request.app.state.session_service_registry.services_for(x_career_session_id).secret_service
    return request.app.state.secret_service


@router.get("", response_model=ApiEnvelope)
def list_secrets(service: SecretService = Depends(secret_service)) -> ApiEnvelope:
    """List local secret metadata without returning secret values."""
    data = service.list_secrets()
    return ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        status="succeeded",
        data=data.model_dump(mode="json"),
    )


@router.put("/{provider}", response_model=ApiEnvelope)
def upsert_secret(
    provider: str,
    payload: LocalSecretUpsertRequest,
    service: SecretService = Depends(secret_service),
) -> ApiEnvelope | JSONResponse:
    """Save one provider secret in the local secret store."""
    try:
        result = service.upsert_secret(provider, payload.value)
    except SecretStoreError as exc:
        envelope = _secret_error(str(exc))
        return JSONResponse(
            status_code=http_status_for_envelope(envelope),
            content=envelope.model_dump(mode="json"),
        )
    return ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        status="succeeded",
        data=result.model_dump(mode="json"),
    )


@router.delete("/{provider}", response_model=ApiEnvelope)
def delete_secret(
    provider: str,
    service: SecretService = Depends(secret_service),
) -> ApiEnvelope | JSONResponse:
    """Delete one provider secret from the local secret store."""
    try:
        result = service.delete_secret(provider)
    except SecretStoreError as exc:
        envelope = _secret_error(str(exc))
        return JSONResponse(
            status_code=http_status_for_envelope(envelope),
            content=envelope.model_dump(mode="json"),
        )
    return ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        status="succeeded",
        data=result.model_dump(mode="json"),
    )


def _secret_error(message: str) -> ApiEnvelope:
    return ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        status="failed",
        error=ApiError(
            code="secret_store_failed",
            message=message,
            retryable=True,
            safe_to_show=True,
            next_action="请确认 provider 名称受支持，并重新填写本地 API key。",
        ),
    )
