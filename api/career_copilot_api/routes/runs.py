"""Run creation and status endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse

from career_copilot_api.schemas.common import ApiEnvelope
from career_copilot_api.schemas.runs import CreateRunRequest
from career_copilot_api.services.run_service import RunService, http_status_for_envelope
from career_copilot_api.services.session_service import SESSION_HEADER

router = APIRouter(prefix="/api/runs", tags=["runs"])


def run_service(
    request: Request,
    x_career_session_id: str | None = Header(default=None, alias=SESSION_HEADER),
) -> RunService:
    """Return the app-scoped run service."""
    if x_career_session_id:
        return request.app.state.session_service_registry.services_for(x_career_session_id).run_service
    return request.app.state.run_service


@router.post("", response_model=ApiEnvelope)
def create_run(
    payload: CreateRunRequest,
    service: RunService = Depends(run_service),
) -> ApiEnvelope | JSONResponse:
    """Create a queued module run."""
    envelope = service.create_run(payload)
    status_code = http_status_for_envelope(envelope)
    if status_code == 200:
        return envelope
    return JSONResponse(
        status_code=status_code,
        content=envelope.model_dump(mode="json"),
    )


@router.get("", response_model=ApiEnvelope)
def list_runs(
    limit: int = 10,
    service: RunService = Depends(run_service),
) -> ApiEnvelope:
    """List recent persisted runs for the local web workbench."""
    return service.list_runs(limit=limit)


@router.get("/export", response_model=ApiEnvelope)
def export_runs(service: RunService = Depends(run_service)) -> ApiEnvelope:
    """Export persisted web run metadata."""
    return service.export_runs()


@router.get("/{run_id}", response_model=ApiEnvelope)
def get_run(run_id: str, service: RunService = Depends(run_service)) -> ApiEnvelope | JSONResponse:
    """Read one run envelope."""
    envelope = service.get_run(run_id)
    if envelope.error is None or envelope.error.code != "run_not_found":
        return envelope
    status_code = http_status_for_envelope(envelope)
    return JSONResponse(
        status_code=status_code,
        content=envelope.model_dump(mode="json"),
    )


@router.post("/{run_id}/cancel", response_model=ApiEnvelope)
def cancel_run(run_id: str, service: RunService = Depends(run_service)) -> ApiEnvelope | JSONResponse:
    """Cancel a queued or running local run."""
    envelope = service.cancel_run(run_id)
    status_code = http_status_for_envelope(envelope)
    if status_code == 200:
        return envelope
    return JSONResponse(status_code=status_code, content=envelope.model_dump(mode="json"))


@router.post("/{run_id}/rerun", response_model=ApiEnvelope)
def rerun(run_id: str, service: RunService = Depends(run_service)) -> ApiEnvelope | JSONResponse:
    """Create a new run from the saved safe request snapshot."""
    envelope = service.rerun(run_id)
    status_code = http_status_for_envelope(envelope)
    if status_code == 200:
        return envelope
    return JSONResponse(status_code=status_code, content=envelope.model_dump(mode="json"))


@router.delete("/{run_id}", response_model=ApiEnvelope)
def delete_run(run_id: str, service: RunService = Depends(run_service)) -> ApiEnvelope | JSONResponse:
    """Delete a persisted local run."""
    envelope = service.delete_run(run_id)
    status_code = http_status_for_envelope(envelope)
    if status_code == 200:
        return envelope
    return JSONResponse(status_code=status_code, content=envelope.model_dump(mode="json"))
