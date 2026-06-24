"""Local uploaded-file storage and source resolution."""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from career_agent.io import (
    MAX_INPUT_FILE_BYTES,
    InputReadError,
    extract_resume_text,
    read_text_or_literal,
)
from career_copilot_api.schemas.files import (
    UploadCleanupResult,
    UploadedFileList,
    UploadedFileRef,
    UploadedFileSummary,
)

DEFAULT_UPLOAD_ROOT = Path(".career-agent/uploads")
ALLOWED_UPLOAD_SUFFIXES = {".txt", ".md", ".pdf", ".docx"}


@dataclass(frozen=True)
class ResolvedUpload:
    """Resolved upload path and metadata."""

    file_id: str
    path: Path
    filename: str
    content_type: str | None
    size_bytes: int


class FileService:
    """Store and resolve local uploads for the V0.2 API."""

    def __init__(self, root: Path | str = DEFAULT_UPLOAD_ROOT):
        """Create a local file store under root."""
        self.root = Path(root)

    def save_upload(
        self,
        *,
        filename: str,
        content: bytes,
        content_type: str | None = None,
    ) -> UploadedFileRef:
        """Persist one uploaded file and return a stable file reference."""
        clean_name = _safe_filename(filename)
        suffix = Path(clean_name).suffix.lower()
        if suffix not in ALLOWED_UPLOAD_SUFFIXES:
            raise InputReadError(
                f"Unsupported uploaded file format '{suffix}'. Use .txt, .md, .pdf, or .docx."
            )
        if not content:
            raise InputReadError("Uploaded file is empty.")
        if len(content) > MAX_INPUT_FILE_BYTES:
            raise InputReadError(
                f"Uploaded file {clean_name} is too large ({len(content)} bytes); "
                f"limit is {MAX_INPUT_FILE_BYTES} bytes."
            )

        file_id = f"file_{uuid4().hex[:16]}"
        upload_dir = self.root / file_id
        upload_dir.mkdir(parents=True, exist_ok=False)
        os.chmod(upload_dir, 0o700)
        path = upload_dir / clean_name
        path.write_bytes(content)
        os.chmod(path, 0o600)
        return UploadedFileRef(
            file_id=file_id,
            filename=clean_name,
            content_type=content_type,
            size_bytes=len(content),
        )

    def resolve(self, file_id: str) -> ResolvedUpload:
        """Resolve a file_id to a local upload path."""
        if not re.fullmatch(r"file_[0-9a-f]{16}", file_id):
            raise InputReadError("Invalid uploaded file id.")
        upload_dir = self.root / file_id
        if not upload_dir.is_dir():
            raise InputReadError(f"Uploaded file '{file_id}' was not found.")
        files = [path for path in upload_dir.iterdir() if path.is_file()]
        if len(files) != 1:
            raise InputReadError(f"Uploaded file '{file_id}' is not available.")
        path = files[0]
        return ResolvedUpload(
            file_id=file_id,
            path=path,
            filename=path.name,
            content_type=None,
            size_bytes=path.stat().st_size,
        )

    def list_uploads(self) -> UploadedFileList:
        """Return non-sensitive metadata for current local uploads."""
        if not self.root.exists():
            return UploadedFileList(files=[], count=0)
        uploads: list[UploadedFileSummary] = []
        for upload_dir in self.root.iterdir():
            if not upload_dir.is_dir():
                continue
            file_id = upload_dir.name
            if not re.fullmatch(r"file_[0-9a-f]{16}", file_id):
                continue
            try:
                resolved = self.resolve(file_id)
            except InputReadError:
                continue
            file_stat = resolved.path.stat()
            dir_stat = upload_dir.stat()
            uploads.append(
                UploadedFileSummary(
                    file_id=file_id,
                    filename=resolved.filename,
                    size_bytes=resolved.size_bytes,
                    created_at=datetime.fromtimestamp(dir_stat.st_ctime, tz=UTC).isoformat(),
                    updated_at=datetime.fromtimestamp(file_stat.st_mtime, tz=UTC).isoformat(),
                )
            )
        uploads.sort(key=lambda item: item.updated_at or "", reverse=True)
        return UploadedFileList(files=uploads, count=len(uploads))

    def read_text(self, file_id: str) -> str:
        """Read an uploaded JD/topic-style text file."""
        resolved = self.resolve(file_id)
        text, _ = read_text_or_literal(str(resolved.path), "")
        return text

    def read_resume_text(self, file_id: str) -> str:
        """Extract text from an uploaded resume file."""
        resolved = self.resolve(file_id)
        text, _ = extract_resume_text(str(resolved.path), "")
        return text

    def delete(self, file_id: str) -> None:
        """Delete one uploaded file reference."""
        resolved = self.resolve(file_id)
        resolved.path.unlink()
        resolved.path.parent.rmdir()

    def cleanup_old_uploads(self, *, older_than_hours: float = 24.0) -> UploadCleanupResult:
        """Delete upload directories older than the provided age threshold."""
        if older_than_hours <= 0:
            raise InputReadError("Upload cleanup threshold must be greater than 0 hours.")
        if not self.root.exists():
            return UploadCleanupResult(
                deleted_file_ids=[],
                deleted_count=0,
                older_than_hours=older_than_hours,
            )
        cutoff = datetime.now(UTC) - timedelta(hours=older_than_hours)
        deleted: list[str] = []
        for upload_dir in self.root.iterdir():
            if not upload_dir.is_dir():
                continue
            file_id = upload_dir.name
            if not re.fullmatch(r"file_[0-9a-f]{16}", file_id):
                continue
            modified_at = datetime.fromtimestamp(upload_dir.stat().st_mtime, tz=UTC)
            if modified_at >= cutoff:
                continue
            shutil.rmtree(upload_dir)
            deleted.append(file_id)
        return UploadCleanupResult(
            deleted_file_ids=deleted,
            deleted_count=len(deleted),
            older_than_hours=older_than_hours,
        )


def _safe_filename(filename: str) -> str:
    rendered = Path(filename).name.strip()
    if not rendered:
        raise InputReadError("Uploaded filename is required.")
    if rendered.lower() in {".env", ".env.local"}:
        raise InputReadError(f"Refusing to store sensitive input file: {rendered}")
    if Path(rendered).suffix.lower() in {".key", ".pem", ".p12", ".pfx"}:
        raise InputReadError(f"Refusing to store sensitive input file: {rendered}")
    return rendered
