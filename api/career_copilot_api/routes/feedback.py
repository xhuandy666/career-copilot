"""Feedback endpoints."""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from career_copilot_api.schemas.common import ApiEnvelope, ApiError
from career_copilot_api.schemas.feedback import FeedbackRequest, FeedbackResult
from career_copilot_api.services.feedback_service import (
    FeedbackDeliveryError,
    FeedbackNotConfiguredError,
    FeedbackService,
)
from career_copilot_api.services.run_service import http_status_for_envelope
from career_copilot_api.services.session_service import SESSION_HEADER

router = APIRouter(prefix="/api/feedback", tags=["feedback"])


@router.post("", response_model=ApiEnvelope)
def submit_feedback(
    payload: FeedbackRequest,
    request: Request,
    x_career_session_id: str | None = Header(default=None, alias=SESSION_HEADER),
) -> ApiEnvelope | JSONResponse:
    """Send public demo feedback to the configured maintainer inbox."""
    service: FeedbackService = request.app.state.feedback_service
    try:
        service.send(payload, session_id=x_career_session_id)
    except FeedbackNotConfiguredError as exc:
        envelope = _feedback_error(
            "feedback_not_configured",
            str(exc),
            retryable=False,
            next_action="请稍后再试，或等待维护者配置反馈邮箱。",
        )
        return JSONResponse(
            status_code=http_status_for_envelope(envelope),
            content=envelope.model_dump(mode="json"),
        )
    except FeedbackDeliveryError:
        envelope = _feedback_error(
            "feedback_delivery_failed",
            "Feedback email delivery failed.",
            retryable=True,
            next_action="邮件服务暂时不可用，请稍后重试。",
        )
        return JSONResponse(
            status_code=http_status_for_envelope(envelope),
            content=envelope.model_dump(mode="json"),
        )
    result = FeedbackResult(sent=True)
    return ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        status="succeeded",
        data=result.model_dump(mode="json"),
    )


def _feedback_error(code: str, message: str, *, retryable: bool, next_action: str) -> ApiEnvelope:
    return ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        status="failed",
        error=ApiError(
            code=code,
            message=message,
            retryable=retryable,
            safe_to_show=True,
            next_action=next_action,
        ),
    )
