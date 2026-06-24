from __future__ import annotations

import json
import os
import sqlite3
from datetime import UTC, datetime, timedelta

from tools.demo_ttl_cleanup import cleanup_demo_state


def test_demo_ttl_cleanup_deletes_expired_demo_state(tmp_path):
    now = datetime.now(UTC)
    old_timestamp = (now - timedelta(hours=48)).timestamp()

    uploads_root = tmp_path / "career-agent" / "uploads"
    old_upload = uploads_root / "file_1234567890abcdef"
    old_upload.mkdir(parents=True)
    (old_upload / "resume.md").write_text("resume", encoding="utf-8")
    os.utime(old_upload, (old_timestamp, old_timestamp))

    reports_root = tmp_path / "reports" / "web"
    old_artifact = reports_root / "run_old"
    old_artifact.mkdir(parents=True)
    (old_artifact / "report.md").write_text("report", encoding="utf-8")
    os.utime(old_artifact, (old_timestamp, old_timestamp))

    db_path = tmp_path / "career-agent" / "web-runs.sqlite3"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE web_runs (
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
            "INSERT INTO web_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "run_old",
                "succeeded",
                "project",
                None,
                (now - timedelta(hours=48)).isoformat(),
                (now - timedelta(hours=48)).isoformat(),
                None,
                "{}",
            ),
        )
        conn.execute(
            "INSERT INTO web_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "run_active",
                "running",
                "project",
                None,
                (now - timedelta(hours=48)).isoformat(),
                (now - timedelta(hours=48)).isoformat(),
                None,
                "{}",
            ),
        )

    secret_path = tmp_path / "career-agent" / "web-secrets.json"
    secret_path.write_text(
        json.dumps(
            {
                "qwen": {"value": "sk-old", "updated_at": (now - timedelta(hours=48)).isoformat()},
                "openai": {"value": "sk-new", "updated_at": now.isoformat()},
            }
        ),
        encoding="utf-8",
    )

    result = cleanup_demo_state(
        uploads_root=uploads_root,
        reports_root=reports_root,
        web_runs_db=db_path,
        secret_path=secret_path,
        session_root=tmp_path / "career-agent" / "sessions",
        upload_ttl_hours=24,
        artifact_ttl_hours=24,
        run_ttl_hours=24,
        secret_ttl_hours=6,
    )

    assert result["uploads"]["deleted_file_ids"] == ["file_1234567890abcdef"]
    assert result["artifacts"]["deleted_dirs"] == ["run_old"]
    assert result["runs"]["deleted_run_ids"] == ["run_old"]
    assert result["secrets"]["deleted_providers"] == ["qwen"]
    assert not old_upload.exists()
    assert not old_artifact.exists()
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("SELECT run_id FROM web_runs ORDER BY run_id").fetchall()
    assert [row[0] for row in rows] == ["run_active"]
    secrets = json.loads(secret_path.read_text(encoding="utf-8"))
    assert sorted(secrets) == ["openai"]


def test_demo_ttl_cleanup_deletes_expired_session_scoped_state(tmp_path):
    now = datetime.now(UTC)
    old_timestamp = (now - timedelta(hours=48)).timestamp()
    session_id = "ccs_AAAAAAAAAAAAAAAAAAAAAAAA"
    session_root = tmp_path / "career-agent" / "sessions"
    session_dir = session_root / session_id

    old_upload = session_dir / "uploads" / "file_1234567890abcdef"
    old_upload.mkdir(parents=True)
    (old_upload / "resume.md").write_text("resume", encoding="utf-8")
    os.utime(old_upload, (old_timestamp, old_timestamp))

    old_artifact = tmp_path / "reports" / "web" / "sessions" / session_id / "run_old"
    old_artifact.mkdir(parents=True)
    (old_artifact / "report.md").write_text("report", encoding="utf-8")
    os.utime(old_artifact, (old_timestamp, old_timestamp))

    db_path = session_dir / "web-runs.sqlite3"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE web_runs (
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
            "INSERT INTO web_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "run_old",
                "succeeded",
                "profile",
                "rewrite",
                (now - timedelta(hours=48)).isoformat(),
                (now - timedelta(hours=48)).isoformat(),
                None,
                "{}",
            ),
        )

    secret_path = session_dir / "web-secrets.json"
    secret_path.write_text(
        json.dumps({"qwen": {"value": "sk-old", "updated_at": (now - timedelta(hours=48)).isoformat()}}),
        encoding="utf-8",
    )

    result = cleanup_demo_state(
        uploads_root=tmp_path / "career-agent" / "uploads",
        reports_root=tmp_path / "reports" / "web",
        web_runs_db=tmp_path / "career-agent" / "web-runs.sqlite3",
        secret_path=tmp_path / "career-agent" / "web-secrets.json",
        session_root=session_root,
        upload_ttl_hours=24,
        artifact_ttl_hours=24,
        run_ttl_hours=24,
        secret_ttl_hours=6,
    )

    session_result = result["sessions"]["items"][session_id]
    assert session_result["deleted_file_ids"] == ["file_1234567890abcdef"]
    assert session_result["deleted_artifact_dirs"] == ["run_old"]
    assert session_result["deleted_run_ids"] == ["run_old"]
    assert session_result["deleted_secret_providers"] == ["qwen"]
    assert result["sessions"]["uploads_deleted_count"] == 1
    assert result["sessions"]["artifacts_deleted_count"] == 1
    assert result["sessions"]["runs_deleted_count"] == 1
    assert result["sessions"]["secrets_deleted_count"] == 1
    assert not old_upload.exists()
    assert not old_artifact.exists()
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute("SELECT run_id FROM web_runs").fetchall()
    assert rows == []
