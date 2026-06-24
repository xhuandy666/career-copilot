"""Artifact browsing endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse

from career_copilot_api.schemas.common import ApiEnvelope
from career_copilot_api.services.artifact_service import ArtifactService
from career_copilot_api.services.run_service import http_status_for_envelope
from career_copilot_api.services.session_service import SESSION_HEADER

router = APIRouter(prefix="/api/runs/{run_id}/artifacts", tags=["artifacts"])


def artifact_service(
    request: Request,
    x_career_session_id: str | None = Header(default=None, alias=SESSION_HEADER),
) -> ArtifactService:
    """Return the app-scoped artifact service."""
    if x_career_session_id:
        return request.app.state.session_service_registry.services_for(
            x_career_session_id
        ).artifact_service
    return request.app.state.artifact_service


@router.get("", response_model=ApiEnvelope)
def list_artifacts(
    run_id: str,
    service: ArtifactService = Depends(artifact_service),
) -> ApiEnvelope | JSONResponse:
    """List artifacts indexed for a run."""
    envelope = service.list_artifacts(run_id)
    status_code = http_status_for_envelope(envelope)
    if status_code == 200:
        return envelope
    return JSONResponse(status_code=status_code, content=envelope.model_dump(mode="json"))


@router.get("/export/markdown", response_model=ApiEnvelope)
def export_markdown(
    run_id: str,
    service: ArtifactService = Depends(artifact_service),
) -> ApiEnvelope | JSONResponse:
    """Export indexed Markdown artifacts as one Markdown document."""
    envelope = service.export_markdown(run_id)
    status_code = http_status_for_envelope(envelope)
    if status_code == 200:
        return envelope
    return JSONResponse(status_code=status_code, content=envelope.model_dump(mode="json"))


@router.get("/{artifact_name:path}", response_model=ApiEnvelope)
def read_artifact(
    run_id: str,
    artifact_name: str,
    service: ArtifactService = Depends(artifact_service),
) -> ApiEnvelope | JSONResponse:
    """Read one text artifact indexed for a run."""
    envelope = service.read_artifact(run_id, artifact_name)
    status_code = http_status_for_envelope(envelope)
    if status_code == 200:
        return envelope
    return JSONResponse(status_code=status_code, content=envelope.model_dump(mode="json"))
