"""Settings context endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Request

from career_copilot_api.schemas.context import GlobalContext, UpdateContextRequest
from career_copilot_api.services.context_service import ContextService
from career_copilot_api.services.session_service import SESSION_HEADER

router = APIRouter(prefix="/api/context", tags=["context"])


def context_service(
    request: Request,
    x_career_session_id: str | None = Header(default=None, alias=SESSION_HEADER),
) -> ContextService:
    """Return the app-scoped context service."""
    if x_career_session_id:
        return request.app.state.session_service_registry.services_for(
            x_career_session_id
        ).context_service
    return request.app.state.context_service


@router.get("/default", response_model=GlobalContext)
def get_default_context(service: ContextService = Depends(context_service)) -> GlobalContext:
    """Read the local default context."""
    return service.get_default_context()


@router.put("/default", response_model=GlobalContext)
def update_default_context(
    payload: UpdateContextRequest,
    service: ContextService = Depends(context_service),
) -> GlobalContext:
    """Save settings without triggering a workflow run."""
    return service.update_default_context(payload)
