"""Short-lived private payload storage for Redis worker execution."""

from __future__ import annotations

import json
import os
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from career_copilot_api.schemas.context import GlobalContext
from career_copilot_api.schemas.runs import CreateRunRequest

DEFAULT_RUN_PAYLOAD_ROOT = Path(".career-agent/run-payloads")
RUN_PAYLOAD_ROOT_ENV = "CAREER_COPILOT_RUN_PAYLOAD_ROOT"
RUN_ID_RE = re.compile(r"run_[0-9a-f]{12}")
SESSION_ID_RE = re.compile(r"(?:legacy|ccs_[A-Za-z0-9_-]{24,96})")


class RunPayload(BaseModel):
    """One short-lived payload needed by a worker to execute a run."""

    run_id: str
    session_id: str
    created_at: str
    request: CreateRunRequest
    context: GlobalContext


class RunPayloadStore:
    """Store private run payload files for Redis worker handoff."""

    def __init__(self, root: Path | str | None = None):
        """Create a payload store."""
        self.root = Path(root) if root is not None else _resolve_root()

    def save(self, *, run_id: str, session_id: str, request: CreateRunRequest, context: GlobalContext, created_at: str) -> None:
        """Save a run payload with restrictive permissions."""
        payload = RunPayload(
            run_id=_validate_run_id(run_id),
            session_id=_validate_session_id(session_id),
            created_at=created_at,
            request=request,
            context=context,
        )
        path = self._path(payload.session_id, payload.run_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(path.parent, 0o700)
        path.write_text(payload.model_dump_json(), encoding="utf-8")
        os.chmod(path, 0o600)

    def load(self, *, run_id: str, session_id: str) -> RunPayload | None:
        """Load a run payload if it exists."""
        path = self._path(_validate_session_id(session_id), _validate_run_id(run_id))
        if not path.exists():
            return None
        return RunPayload.model_validate(json.loads(path.read_text(encoding="utf-8")))

    def delete(self, *, run_id: str, session_id: str) -> None:
        """Delete a run payload file and empty parent directories."""
        path = self._path(_validate_session_id(session_id), _validate_run_id(run_id))
        if path.exists():
            path.unlink()
        session_dir = path.parent
        if session_dir.exists() and not any(session_dir.iterdir()):
            session_dir.rmdir()

    def cleanup_old(self, *, older_than_hours: float) -> list[str]:
        """Delete payload files older than a TTL and return deleted ids."""
        if older_than_hours <= 0:
            raise ValueError("Run payload TTL must be greater than 0 hours.")
        if not self.root.exists():
            return []
        cutoff_ts = datetime.now(UTC).timestamp() - older_than_hours * 3600
        deleted: list[str] = []
        for path in self.root.glob("*/*.json"):
            if not path.is_file() or path.stat().st_mtime >= cutoff_ts:
                continue
            deleted.append(path.stem)
            path.unlink()
        for session_dir in sorted((p for p in self.root.iterdir() if p.is_dir()), reverse=True):
            if not any(session_dir.iterdir()):
                session_dir.rmdir()
        if self.root.exists() and not any(self.root.iterdir()):
            shutil.rmtree(self.root)
        return deleted

    def _path(self, session_id: str, run_id: str) -> Path:
        return self.root / session_id / f"{run_id}.json"


def _resolve_root() -> Path:
    configured = os.getenv(RUN_PAYLOAD_ROOT_ENV)
    if configured:
        return Path(configured)
    return DEFAULT_RUN_PAYLOAD_ROOT


def _validate_run_id(value: str) -> str:
    if not RUN_ID_RE.fullmatch(value):
        raise ValueError("Invalid run id.")
    return value


def _validate_session_id(value: str) -> str:
    if not SESSION_ID_RE.fullmatch(value):
        raise ValueError("Invalid session id.")
    return value
