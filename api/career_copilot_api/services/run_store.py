"""SQLite-backed storage for local Web/API run state."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from career_copilot_api.schemas.common import ApiEnvelope
from career_copilot_api.schemas.runs import CreateRunRequest

DEFAULT_WEB_RUNS_DB = Path(".career-agent/web-runs.sqlite3")
WEB_RUNS_DB_ENV = "CAREER_COPILOT_WEB_RUNS_DB"
ACTIVE_STATUSES = {"queued", "running", "cancelling"}


class WebRunStore:
    """Small SQLite repository for local FastAPI run envelopes."""

    def __init__(self, db_path: Path | str | None = None):
        """Create a local run store and ensure the schema exists."""
        self.db_path = _resolve_db_path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(self.db_path.parent, 0o700)
        self._ensure_schema()
        self._ensure_private_permissions()

    def upsert_run(
        self,
        *,
        envelope: ApiEnvelope,
        request: CreateRunRequest | None = None,
        request_json: dict[str, Any] | None = None,
    ) -> None:
        """Persist the latest envelope and optional sanitized request snapshot."""
        if not envelope.run_id:
            return
        existing_request = request_json
        if existing_request is None and request is not None:
            existing_request = sanitize_run_request(request)
        now = envelope.meta.updated_at or envelope.meta.created_at or ""
        created_at = envelope.meta.created_at or now
        with self._connect() as conn:
            if existing_request is None:
                existing_row = conn.execute(
                    "SELECT request_json FROM web_runs WHERE run_id = ?",
                    (envelope.run_id,),
                ).fetchone()
                existing_request_text = (
                    str(existing_row["request_json"]) if existing_row and existing_row["request_json"] else None
                )
            else:
                existing_request_text = json.dumps(existing_request, ensure_ascii=False)
            conn.execute(
                """
                INSERT INTO web_runs (
                  run_id, status, module, mode, created_at, updated_at,
                  request_json, envelope_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                  status = excluded.status,
                  module = excluded.module,
                  mode = excluded.mode,
                  updated_at = excluded.updated_at,
                  request_json = COALESCE(excluded.request_json, web_runs.request_json),
                  envelope_json = excluded.envelope_json
                """,
                (
                    envelope.run_id,
                    envelope.status,
                    envelope.module,
                    envelope.mode,
                    created_at,
                    now,
                    existing_request_text,
                    envelope.model_dump_json(),
                ),
            )

    def get_run(self, run_id: str) -> ApiEnvelope | None:
        """Return one persisted run envelope."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT envelope_json FROM web_runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        if row is None:
            return None
        return ApiEnvelope.model_validate(json.loads(str(row["envelope_json"])))

    def get_request(self, run_id: str) -> CreateRunRequest | None:
        """Return the sanitized request snapshot for one run."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT request_json FROM web_runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        if row is None or row["request_json"] is None:
            return None
        return CreateRunRequest.model_validate(json.loads(str(row["request_json"])))

    def list_runs(self, *, limit: int = 10) -> list[ApiEnvelope]:
        """Return recent run envelopes in reverse update order."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT envelope_json FROM web_runs
                ORDER BY created_at DESC, rowid DESC
                LIMIT ?
                """,
                (min(max(limit, 1), 100),),
            ).fetchall()
        return [ApiEnvelope.model_validate(json.loads(str(row["envelope_json"]))) for row in rows]

    def export_runs(self) -> list[ApiEnvelope]:
        """Return all persisted run envelopes in reverse creation order."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT envelope_json FROM web_runs
                ORDER BY created_at DESC, rowid DESC
                """
            ).fetchall()
        return [ApiEnvelope.model_validate(json.loads(str(row["envelope_json"]))) for row in rows]

    def delete_run(self, run_id: str) -> bool:
        """Delete one persisted run."""
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM web_runs WHERE run_id = ?", (run_id,))
        return cursor.rowcount > 0

    def active_run_ids(self) -> list[str]:
        """Return run IDs that were active when the service last stopped."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT run_id FROM web_runs WHERE status IN ('queued', 'running', 'cancelling')"
            ).fetchall()
        return [str(row["run_id"]) for row in rows]

    def _ensure_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS web_runs (
                  run_id TEXT PRIMARY KEY,
                  status TEXT NOT NULL,
                  module TEXT,
                  mode TEXT,
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL,
                  request_json TEXT,
                  envelope_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_web_runs_created_at
                ON web_runs(created_at DESC)
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_web_runs_status
                ON web_runs(status)
                """
            )

    def _ensure_private_permissions(self) -> None:
        if self.db_path.exists():
            os.chmod(self.db_path, 0o600)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn


def sanitize_run_request(request: CreateRunRequest) -> dict[str, Any]:
    """Return a request snapshot safe for local rerun metadata storage."""
    data = request.model_dump(mode="json")
    api_key_source = data.get("llm", {}).get("api_key_source", {})
    if isinstance(api_key_source, dict):
        api_key_source.pop("value", None)
    if not request.privacy.persist_raw_inputs:
        inputs = data.get("inputs", {})
        if isinstance(inputs, dict):
            for key in ("jd_source", "resume_source", "experience_source"):
                _strip_text_source(inputs.get(key))
            inputs["conversation_context"] = None
    return data


def _strip_text_source(source: object) -> None:
    if isinstance(source, dict) and source.get("kind") == "text":
        source["text"] = ""


def _resolve_db_path(db_path: Path | str | None) -> Path:
    if db_path is not None:
        return Path(db_path)
    configured = os.getenv(WEB_RUNS_DB_ENV)
    if configured:
        return Path(configured)
    return DEFAULT_WEB_RUNS_DB
