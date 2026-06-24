"""Uploaded file API schemas."""

from __future__ import annotations

from pydantic import BaseModel


class UploadedFileRef(BaseModel):
    """Metadata returned after a local file upload."""

    file_id: str
    filename: str
    content_type: str | None = None
    size_bytes: int
    source_kind: str = "uploaded_file"


class UploadedFileSummary(BaseModel):
    """Non-sensitive metadata for one local uploaded file."""

    file_id: str
    filename: str
    size_bytes: int
    source_kind: str = "uploaded_file"
    created_at: str | None = None
    updated_at: str | None = None


class UploadedFileList(BaseModel):
    """List response for local uploaded files."""

    files: list[UploadedFileSummary]
    count: int


class UploadCleanupResult(BaseModel):
    """Summary returned after cleaning old local uploads."""

    deleted_file_ids: list[str]
    deleted_count: int
    older_than_hours: float
