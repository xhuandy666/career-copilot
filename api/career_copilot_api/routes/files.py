"""Uploaded file endpoints."""

from __future__ import annotations

from urllib.parse import unquote

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse

from career_agent.io import InputReadError
from career_copilot_api.schemas.common import ApiEnvelope, ApiError
from career_copilot_api.schemas.files import UploadCleanupResult, UploadedFileList
from career_copilot_api.services.file_service import FileService
from career_copilot_api.services.run_service import http_status_for_envelope
from career_copilot_api.services.session_service import SESSION_HEADER

router = APIRouter(prefix="/api/files", tags=["files"])


def file_service(
    request: Request,
    x_career_session_id: str | None = Header(default=None, alias=SESSION_HEADER),
) -> FileService:
    """Return the app-scoped file service."""
    if x_career_session_id:
        return request.app.state.session_service_registry.services_for(x_career_session_id).file_service
    return request.app.state.file_service


@router.post("", response_model=ApiEnvelope)
async def upload_file(
    request: Request,
    x_filename: str = Header(default=""),
    content_type: str | None = Header(default=None),
    service: FileService = Depends(file_service),
) -> ApiEnvelope | JSONResponse:
    """Upload one local input file and return a SourceRef-compatible file_id."""
    try:
        uploaded = service.save_upload(
            filename=unquote(x_filename),
            content=await request.body(),
            content_type=content_type,
        )
    except InputReadError as exc:
        envelope = _file_error("upload_failed", str(exc))
        return JSONResponse(
            status_code=http_status_for_envelope(envelope),
            content=envelope.model_dump(mode="json"),
        )
    return ApiEnvelope(
        request_id=f"req_{uploaded.file_id.removeprefix('file_')}",
        status="succeeded",
        data=uploaded.model_dump(mode="json"),
    )


@router.get("", response_model=ApiEnvelope)
def list_files(service: FileService = Depends(file_service)) -> ApiEnvelope:
    """List local uploads without exposing file paths or contents."""
    uploads: UploadedFileList = service.list_uploads()
    return ApiEnvelope(
        request_id="req_upload_list",
        status="succeeded",
        data=uploads.model_dump(mode="json"),
    )


@router.delete("", response_model=ApiEnvelope)
def cleanup_files(
    older_than_hours: float = Query(default=24.0, gt=0),
    service: FileService = Depends(file_service),
) -> ApiEnvelope | JSONResponse:
    """Delete local uploaded files older than the requested age threshold."""
    try:
        cleanup = service.cleanup_old_uploads(older_than_hours=older_than_hours)
    except InputReadError as exc:
        envelope = _file_error("upload_cleanup_failed", str(exc), retryable=False)
        return JSONResponse(
            status_code=http_status_for_envelope(envelope),
            content=envelope.model_dump(mode="json"),
        )
    return _cleanup_envelope(cleanup)


@router.delete("/{file_id}", response_model=ApiEnvelope)
def delete_file(file_id: str, service: FileService = Depends(file_service)) -> ApiEnvelope | JSONResponse:
    """Delete one local uploaded file."""
    try:
        service.delete(file_id)
    except InputReadError as exc:
        envelope = _file_error("uploaded_file_not_found", str(exc), retryable=False)
        return JSONResponse(
            status_code=http_status_for_envelope(envelope),
            content=envelope.model_dump(mode="json"),
        )
    return ApiEnvelope(
        request_id=f"req_{file_id.removeprefix('file_')}",
        status="succeeded",
        data={"deleted": True, "file_id": file_id},
    )


def _cleanup_envelope(cleanup: UploadCleanupResult) -> ApiEnvelope:
    return ApiEnvelope(
        request_id="req_upload_cleanup",
        status="succeeded",
        data=cleanup.model_dump(mode="json"),
    )


def _file_error(code: str, message: str, *, retryable: bool = True) -> ApiEnvelope:
    return ApiEnvelope(
        request_id="req_file_error",
        status="failed",
        error=ApiError(
            code=code,
            message=message,
            retryable=retryable,
            safe_to_show=True,
            next_action="请重新选择 .txt、.md、.pdf 或 .docx 文件，确认大小不超过 5MB 后重试。",
        ),
    )
