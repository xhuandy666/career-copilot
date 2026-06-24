"""SQLite-backed local history storage for Career Copilot."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_HISTORY_DB = Path(".career-agent/history.sqlite3")
HISTORY_DB_ENV = "CAREER_AGENT_HISTORY_DB"
ARTIFACT_SUFFIXES = {".md", ".json", ".txt"}


@dataclass(frozen=True)
class ArtifactRecord:
    """One report artifact produced by a run."""

    path: str
    name: str
    kind: str
    created_at: str


@dataclass(frozen=True)
class RunRecord:
    """One Career Copilot command run."""

    run_id: str
    command: str
    status: str
    out_dir: str
    started_at: str
    finished_at: str
    target_role: str | None = None
    time_budget: str | None = None
    run_depth: str | None = None
    taste: str | None = None
    provider: str | None = None
    model: str | None = None
    judge_provider: str | None = None
    judge_model: str | None = None
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    artifacts: list[ArtifactRecord] = field(default_factory=list)

    def summary_line(self) -> str:
        """Return a compact one-line representation for CLI history lists."""
        parts = [
            self.finished_at,
            self.run_id,
            self.command,
            self.status,
            self.target_role or "-",
            self.out_dir,
        ]
        return " | ".join(parts)


class CareerAgentStore:
    """Small repository around a local SQLite database."""

    def __init__(self, db_path: Path | str | None = None):
        """Create a store and ensure the schema exists."""
        self.db_path = resolve_history_db_path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()
        self._ensure_private_permissions()

    def record_run(
        self,
        *,
        command: str,
        status: str,
        out_dir: Path | str,
        target_role: str | None = None,
        time_budget: str | None = None,
        run_depth: str | None = None,
        taste: object | None = None,
        provider: str | None = None,
        model: str | None = None,
        judge_provider: str | None = None,
        judge_model: str | None = None,
        error: str | None = None,
        artifacts: list[Path] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """Record one command run and its report artifacts."""
        run_id = uuid.uuid4().hex[:12]
        now = _now_utc()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO runs (
                  run_id, command, status, out_dir, started_at, finished_at,
                  target_role, time_budget, run_depth, taste, provider, model,
                  judge_provider, judge_model, error, metadata_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    command,
                    status,
                    str(out_dir),
                    now,
                    now,
                    target_role,
                    time_budget,
                    run_depth,
                    _stringify_taste(taste),
                    provider,
                    model,
                    judge_provider,
                    judge_model,
                    _redact_secrets(error),
                    json.dumps(_redact_object(metadata or {}), ensure_ascii=False),
                ),
            )
            for artifact in artifacts or []:
                conn.execute(
                    """
                    INSERT INTO artifacts (run_id, path, name, kind, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        str(artifact),
                        artifact.name,
                        artifact.suffix.lstrip(".") or "file",
                        now,
                    ),
                )
        return run_id

    def list_runs(self, *, limit: int = 20) -> list[RunRecord]:
        """Return recent runs in reverse chronological order."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM runs
                ORDER BY finished_at DESC, rowid DESC
                LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()
        return [self._run_from_row(row) for row in rows]

    def latest_run(self) -> RunRecord | None:
        """Return the latest run, if any."""
        runs = self.list_runs(limit=1)
        return runs[0] if runs else None

    def get_run(self, run_id: str) -> RunRecord | None:
        """Return one run with artifacts."""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        return self._run_from_row(row, include_artifacts=True)

    def set_preference(self, key: str, value: str) -> None:
        """Store one local user preference."""
        now = _now_utc()
        value = _redact_secrets(value) or ""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO user_preferences (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, value, now),
            )

    def set_preferences(self, values: dict[str, object | None]) -> None:
        """Store multiple non-empty local user preferences."""
        for key, value in values.items():
            if value is None:
                continue
            rendered = str(value).strip()
            if not rendered:
                continue
            self.set_preference(key, _redact_secrets(rendered) or "")

    def list_preferences(self) -> dict[str, str]:
        """Return all local user preferences."""
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM user_preferences ORDER BY key").fetchall()
        return {str(row["key"]): str(row["value"]) for row in rows}

    def unset_preference(self, key: str) -> bool:
        """Remove one local user preference."""
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM user_preferences WHERE key = ?", (key,))
        return cursor.rowcount > 0

    def clear_preferences(self) -> int:
        """Remove all local user preferences and return the deleted count."""
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM user_preferences").fetchone()[0]
            conn.execute("DELETE FROM user_preferences")
        return int(count)

    def delete_run(self, run_id: str) -> bool:
        """Delete one run and its artifact records."""
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM runs WHERE run_id = ?", (run_id,))
        return cursor.rowcount > 0

    def clear_history(self) -> int:
        """Remove all run history and artifact records, returning deleted run count."""
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
            conn.execute("DELETE FROM runs")
        return int(count)

    def export_history(self) -> dict[str, Any]:
        """Return a JSON-ready snapshot of runs, artifacts, and preferences."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM runs
                ORDER BY finished_at DESC, rowid DESC
                """
            ).fetchall()
        artifacts_by_run = self._artifacts_for_runs([str(row["run_id"]) for row in rows])
        return {
            "version": 1,
            "exported_at": _now_utc(),
            "runs": [
                {
                    **asdict(
                        self._run_from_row(
                            row,
                            artifacts=artifacts_by_run.get(str(row["run_id"]), []),
                        )
                    ),
                }
                for row in rows
            ],
            "preferences": self.list_preferences(),
        }

    def _ensure_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS runs (
                  run_id TEXT PRIMARY KEY,
                  command TEXT NOT NULL,
                  status TEXT NOT NULL,
                  out_dir TEXT NOT NULL,
                  started_at TEXT NOT NULL,
                  finished_at TEXT NOT NULL,
                  target_role TEXT,
                  time_budget TEXT,
                  run_depth TEXT,
                  taste TEXT,
                  provider TEXT,
                  model TEXT,
                  judge_provider TEXT,
                  judge_model TEXT,
                  error TEXT,
                  metadata_json TEXT NOT NULL DEFAULT '{}'
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS artifacts (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  run_id TEXT NOT NULL,
                  path TEXT NOT NULL,
                  name TEXT NOT NULL,
                  kind TEXT NOT NULL,
                  created_at TEXT NOT NULL,
                  FOREIGN KEY(run_id) REFERENCES runs(run_id) ON DELETE CASCADE
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_preferences (
                  key TEXT PRIMARY KEY,
                  value TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_runs_finished_at ON runs(finished_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_artifacts_run_id_path ON artifacts(run_id, path)"
            )

    def _ensure_private_permissions(self) -> None:
        if self.db_path.exists():
            self.db_path.chmod(0o600)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _run_from_row(
        self,
        row: sqlite3.Row,
        *,
        include_artifacts: bool = False,
        artifacts: list[ArtifactRecord] | None = None,
    ) -> RunRecord:
        if artifacts is None:
            artifacts = self._artifacts_for_run(row["run_id"]) if include_artifacts else []
        return RunRecord(
            run_id=row["run_id"],
            command=row["command"],
            status=row["status"],
            out_dir=row["out_dir"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            target_role=row["target_role"],
            time_budget=row["time_budget"],
            run_depth=row["run_depth"],
            taste=row["taste"],
            provider=row["provider"],
            model=row["model"],
            judge_provider=row["judge_provider"],
            judge_model=row["judge_model"],
            error=row["error"],
            metadata=json.loads(row["metadata_json"] or "{}"),
            artifacts=artifacts,
        )

    def _artifacts_for_run(self, run_id: str) -> list[ArtifactRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT path, name, kind, created_at
                FROM artifacts
                WHERE run_id = ?
                ORDER BY path
                """,
                (run_id,),
            ).fetchall()
        return [
            ArtifactRecord(
                path=row["path"],
                name=row["name"],
                kind=row["kind"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def _artifacts_for_runs(self, run_ids: list[str]) -> dict[str, list[ArtifactRecord]]:
        if not run_ids:
            return {}
        placeholders = ", ".join("?" for _ in run_ids)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT run_id, path, name, kind, created_at
                FROM artifacts
                WHERE run_id IN ({placeholders})
                ORDER BY run_id, path
                """,
                run_ids,
            ).fetchall()
        artifacts_by_run: dict[str, list[ArtifactRecord]] = {run_id: [] for run_id in run_ids}
        for row in rows:
            artifacts_by_run[str(row["run_id"])].append(
                ArtifactRecord(
                    path=row["path"],
                    name=row["name"],
                    kind=row["kind"],
                    created_at=row["created_at"],
                )
            )
        return artifacts_by_run


def resolve_history_db_path(db_path: Path | str | None = None) -> Path:
    """Resolve the configured local history database path."""
    if db_path:
        return Path(db_path)
    env_path = os.getenv(HISTORY_DB_ENV)
    if env_path:
        return Path(env_path)
    return DEFAULT_HISTORY_DB


def artifact_paths(out_dir: Path | str) -> list[Path]:
    """Return report artifact paths under an output directory."""
    root = Path(out_dir)
    if not root.exists():
        return []
    if root.is_file():
        return [root] if root.suffix in ARTIFACT_SUFFIXES else []
    return sorted(
        path
        for path in root.rglob("*")
        if path.is_file() and path.suffix in ARTIFACT_SUFFIXES
    )


def _redact_object(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _redact_object(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact_object(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_object(item) for item in value)
    if isinstance(value, str):
        return _redact_secrets(value)
    return value


def _redact_secrets(value: str | None) -> str | None:
    if value is None:
        return None
    redacted = re.sub(r"://[^/\s:@]+:[^@\s/]+@", "://[REDACTED_SECRET]@", value)
    redacted = re.sub(r"://[^/\s:@]+@", "://[REDACTED_SECRET]@", redacted)
    redacted = re.sub(
        r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}",
        "Bearer [REDACTED_SECRET]",
        redacted,
    )
    redacted = re.sub(
        r"\bsk-[A-Za-z0-9][A-Za-z0-9_-]{8,}\b",
        "[REDACTED_SECRET]",
        redacted,
    )
    redacted = re.sub(
        r"\bgh[pousr]_[A-Za-z0-9_]{8,}\b",
        "[REDACTED_SECRET]",
        redacted,
    )
    redacted = re.sub(
        r"\bgithub_pat_[A-Za-z0-9_]{8,}\b",
        "[REDACTED_SECRET]",
        redacted,
    )
    redacted = re.sub(
        r"(?i)\b(api[_-]?key|token|secret)=([^&\s]+)",
        r"\1=[REDACTED_SECRET]",
        redacted,
    )
    return redacted


def _now_utc() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _stringify_taste(taste: object | None) -> str | None:
    if taste is None:
        return None
    if isinstance(taste, str):
        return taste
    return json.dumps(taste, ensure_ascii=False)
