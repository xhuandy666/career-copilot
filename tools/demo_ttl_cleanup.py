"""Clean short-lived demo uploads, artifacts, run metadata, and local secrets."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for package_root in (ROOT / "api", ROOT / "src"):
    package_root_text = str(package_root)
    if package_root_text not in sys.path:
        sys.path.insert(0, package_root_text)

from career_copilot_api.services.file_service import FileService  # noqa: E402
from career_copilot_api.services.run_payload_store import RunPayloadStore  # noqa: E402

DEFAULT_UPLOAD_ROOT = Path(".career-agent/uploads")
DEFAULT_REPORTS_ROOT = Path("reports/web")
DEFAULT_SECRET_PATH = Path(".career-agent/web-secrets.json")
DEFAULT_WEB_RUNS_DB = Path(os.getenv("CAREER_COPILOT_WEB_RUNS_DB", ".career-agent/web-runs.sqlite3"))
DEFAULT_SESSION_ROOT = Path(os.getenv("CAREER_COPILOT_SESSION_ROOT", ".career-agent/sessions"))
DEFAULT_RUN_PAYLOAD_ROOT = Path(os.getenv("CAREER_COPILOT_RUN_PAYLOAD_ROOT", ".career-agent/run-payloads"))


def main(argv: list[str] | None = None) -> int:
    """Run the demo TTL cleanup once or forever."""
    args = _parser().parse_args(argv)
    if args.loop:
        while True:
            _run_and_print(args)
            time.sleep(args.interval_seconds)
    _run_and_print(args)
    return 0


def _run_and_print(args: argparse.Namespace) -> None:
    result = cleanup_demo_state(
        uploads_root=Path(args.uploads_root),
        reports_root=Path(args.reports_root),
        web_runs_db=Path(args.web_runs_db),
        secret_path=Path(args.secret_path),
        session_root=Path(args.session_root),
        run_payload_root=Path(args.run_payload_root),
        upload_ttl_hours=args.upload_ttl_hours,
        artifact_ttl_hours=args.artifact_ttl_hours,
        run_ttl_hours=args.run_ttl_hours,
        secret_ttl_hours=args.secret_ttl_hours,
        dry_run=args.dry_run,
    )
    sys.stdout.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
    sys.stdout.flush()


def cleanup_demo_state(
    *,
    uploads_root: Path,
    reports_root: Path,
    web_runs_db: Path,
    secret_path: Path,
    upload_ttl_hours: float,
    artifact_ttl_hours: float,
    run_ttl_hours: float,
    secret_ttl_hours: float,
    run_payload_root: Path | None = None,
    session_root: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Clean demo state and return a JSON-serializable summary."""
    now = datetime.now(UTC)
    if dry_run:
        upload_cleanup = _preview_old_uploads(uploads_root, upload_ttl_hours, now)
    else:
        upload_cleanup = FileService(uploads_root).cleanup_old_uploads(older_than_hours=upload_ttl_hours)

    deleted_artifact_dirs = _cleanup_artifacts(
        reports_root=reports_root,
        ttl_hours=artifact_ttl_hours,
        now=now,
        dry_run=dry_run,
    )
    deleted_run_ids = _cleanup_run_metadata(
        web_runs_db=web_runs_db,
        ttl_hours=run_ttl_hours,
        now=now,
        dry_run=dry_run,
    )
    deleted_secrets = _cleanup_secrets(
        secret_path=secret_path,
        ttl_hours=secret_ttl_hours,
        now=now,
        dry_run=dry_run,
    )
    deleted_payloads = _cleanup_run_payloads(
        run_payload_root=run_payload_root,
        ttl_hours=run_ttl_hours,
        now=now,
        dry_run=dry_run,
    )
    session_cleanup = _cleanup_session_state(
        session_root=session_root,
        reports_root=reports_root,
        upload_ttl_hours=upload_ttl_hours,
        artifact_ttl_hours=artifact_ttl_hours,
        run_ttl_hours=run_ttl_hours,
        secret_ttl_hours=secret_ttl_hours,
        now=now,
        dry_run=dry_run,
    )
    return {
        "cleaned_at": now.isoformat(),
        "dry_run": dry_run,
        "uploads": {
            "deleted_count": upload_cleanup.deleted_count,
            "deleted_file_ids": upload_cleanup.deleted_file_ids,
            "ttl_hours": upload_ttl_hours,
        },
        "artifacts": {
            "deleted_count": len(deleted_artifact_dirs),
            "deleted_dirs": deleted_artifact_dirs,
            "ttl_hours": artifact_ttl_hours,
        },
        "runs": {
            "deleted_count": len(deleted_run_ids),
            "deleted_run_ids": deleted_run_ids,
            "ttl_hours": run_ttl_hours,
        },
        "secrets": {
            "deleted_count": len(deleted_secrets),
            "deleted_providers": deleted_secrets,
            "ttl_hours": secret_ttl_hours,
        },
        "run_payloads": {
            "deleted_count": len(deleted_payloads),
            "deleted_run_ids": deleted_payloads,
            "ttl_hours": run_ttl_hours,
        },
        "sessions": session_cleanup,
    }


def _cleanup_run_payloads(
    *,
    run_payload_root: Path | None,
    ttl_hours: float,
    now: datetime,
    dry_run: bool,
) -> list[str]:
    if run_payload_root is None or not run_payload_root.exists():
        return []
    if dry_run:
        cutoff = now - timedelta(hours=ttl_hours)
        return sorted(
            path.stem
            for path in run_payload_root.glob("*/*.json")
            if path.is_file() and datetime.fromtimestamp(path.stat().st_mtime, tz=UTC) < cutoff
        )
    return RunPayloadStore(run_payload_root).cleanup_old(older_than_hours=ttl_hours)


def _cleanup_artifacts(
    *,
    reports_root: Path,
    ttl_hours: float,
    now: datetime,
    dry_run: bool,
) -> list[str]:
    if ttl_hours <= 0:
        raise ValueError("Artifact TTL must be greater than 0 hours.")
    if not reports_root.exists():
        return []
    cutoff = now - timedelta(hours=ttl_hours)
    deleted: list[str] = []
    for run_dir in sorted(reports_root.iterdir()):
        if not run_dir.is_dir() or not run_dir.name.startswith("run_"):
            continue
        modified_at = datetime.fromtimestamp(run_dir.stat().st_mtime, tz=UTC)
        if modified_at >= cutoff:
            continue
        deleted.append(run_dir.name)
        if not dry_run:
            shutil.rmtree(run_dir)
    return deleted


def _cleanup_run_metadata(
    *,
    web_runs_db: Path,
    ttl_hours: float,
    now: datetime,
    dry_run: bool,
) -> list[str]:
    if ttl_hours <= 0:
        raise ValueError("Run metadata TTL must be greater than 0 hours.")
    if not web_runs_db.exists():
        return []
    cutoff = (now - timedelta(hours=ttl_hours)).isoformat()
    with sqlite3.connect(web_runs_db) as conn:
        rows = conn.execute(
            """
            SELECT run_id FROM web_runs
            WHERE updated_at < ?
              AND status NOT IN ('queued', 'running', 'cancelling')
            ORDER BY updated_at ASC
            """,
            (cutoff,),
        ).fetchall()
        run_ids = [str(row[0]) for row in rows]
        if run_ids and not dry_run:
            conn.executemany("DELETE FROM web_runs WHERE run_id = ?", [(run_id,) for run_id in run_ids])
    return run_ids


def _cleanup_session_state(
    *,
    session_root: Path | None,
    reports_root: Path,
    upload_ttl_hours: float,
    artifact_ttl_hours: float,
    run_ttl_hours: float,
    secret_ttl_hours: float,
    now: datetime,
    dry_run: bool,
) -> dict[str, Any]:
    if session_root is None or not session_root.exists():
        return {
            "count": 0,
            "uploads_deleted_count": 0,
            "artifacts_deleted_count": 0,
            "runs_deleted_count": 0,
            "secrets_deleted_count": 0,
            "removed_empty_sessions": [],
        }
    summaries: dict[str, dict[str, Any]] = {}
    removed_empty_sessions: list[str] = []
    for session_dir in sorted(path for path in session_root.iterdir() if path.is_dir()):
        session_id = session_dir.name
        if dry_run:
            upload_cleanup = _preview_old_uploads(session_dir / "uploads", upload_ttl_hours, now)
        else:
            upload_cleanup = FileService(session_dir / "uploads").cleanup_old_uploads(
                older_than_hours=upload_ttl_hours
            )
        artifact_dirs = _cleanup_artifacts(
            reports_root=reports_root / "sessions" / session_id,
            ttl_hours=artifact_ttl_hours,
            now=now,
            dry_run=dry_run,
        )
        run_ids = _cleanup_run_metadata(
            web_runs_db=session_dir / "web-runs.sqlite3",
            ttl_hours=run_ttl_hours,
            now=now,
            dry_run=dry_run,
        )
        secrets = _cleanup_secrets(
            secret_path=session_dir / "web-secrets.json",
            ttl_hours=secret_ttl_hours,
            now=now,
            dry_run=dry_run,
        )
        summaries[session_id] = {
            "uploads_deleted_count": upload_cleanup.deleted_count,
            "deleted_file_ids": upload_cleanup.deleted_file_ids,
            "artifacts_deleted_count": len(artifact_dirs),
            "deleted_artifact_dirs": artifact_dirs,
            "runs_deleted_count": len(run_ids),
            "deleted_run_ids": run_ids,
            "secrets_deleted_count": len(secrets),
            "deleted_secret_providers": secrets,
        }
        if not dry_run and _is_empty_session_dir(session_dir):
            shutil.rmtree(session_dir)
            removed_empty_sessions.append(session_id)
    return {
        "count": len(summaries),
        "uploads_deleted_count": sum(item["uploads_deleted_count"] for item in summaries.values()),
        "artifacts_deleted_count": sum(item["artifacts_deleted_count"] for item in summaries.values()),
        "runs_deleted_count": sum(item["runs_deleted_count"] for item in summaries.values()),
        "secrets_deleted_count": sum(item["secrets_deleted_count"] for item in summaries.values()),
        "removed_empty_sessions": removed_empty_sessions,
        "items": summaries,
    }


def _is_empty_session_dir(session_dir: Path) -> bool:
    if not session_dir.exists():
        return True
    for path in session_dir.rglob("*"):
        if path.is_file():
            return False
        if path.is_dir() and any(path.iterdir()):
            return False
    return True


def _cleanup_secrets(
    *,
    secret_path: Path,
    ttl_hours: float,
    now: datetime,
    dry_run: bool,
) -> list[str]:
    if ttl_hours <= 0:
        raise ValueError("Secret TTL must be greater than 0 hours.")
    if not secret_path.exists():
        return []
    payload = _read_secret_payload(secret_path)
    cutoff = now - timedelta(hours=ttl_hours)
    deleted: list[str] = []
    kept: dict[str, object] = {}
    for provider, record in payload.items():
        if not isinstance(record, dict):
            continue
        updated_at = _parse_datetime(record.get("updated_at"))
        if updated_at is None or updated_at < cutoff:
            deleted.append(str(provider))
        else:
            kept[str(provider)] = record
    if deleted and not dry_run:
        secret_path.parent.mkdir(parents=True, exist_ok=True)
        secret_path.write_text(json.dumps(kept, ensure_ascii=False, indent=2), encoding="utf-8")
        os.chmod(secret_path, 0o600)
    return sorted(deleted)


def _preview_old_uploads(uploads_root: Path, ttl_hours: float, now: datetime):
    if ttl_hours <= 0:
        raise ValueError("Upload TTL must be greater than 0 hours.")
    from career_copilot_api.schemas.files import UploadCleanupResult

    if not uploads_root.exists():
        return UploadCleanupResult(deleted_file_ids=[], deleted_count=0, older_than_hours=ttl_hours)
    cutoff = now - timedelta(hours=ttl_hours)
    deleted = [
        path.name
        for path in uploads_root.iterdir()
        if path.is_dir()
        and path.name.startswith("file_")
        and datetime.fromtimestamp(path.stat().st_mtime, tz=UTC) < cutoff
    ]
    return UploadCleanupResult(deleted_file_ids=deleted, deleted_count=len(deleted), older_than_hours=ttl_hours)


def _read_secret_payload(secret_path: Path) -> dict[str, object]:
    try:
        payload = json.loads(secret_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _parse_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _env_float(name: str, default: float) -> float:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return float(value)


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return int(value)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uploads-root", default=str(DEFAULT_UPLOAD_ROOT))
    parser.add_argument("--reports-root", default=str(DEFAULT_REPORTS_ROOT))
    parser.add_argument("--web-runs-db", default=str(DEFAULT_WEB_RUNS_DB))
    parser.add_argument("--secret-path", default=str(DEFAULT_SECRET_PATH))
    parser.add_argument("--session-root", default=str(DEFAULT_SESSION_ROOT))
    parser.add_argument("--run-payload-root", default=str(DEFAULT_RUN_PAYLOAD_ROOT))
    parser.add_argument("--upload-ttl-hours", type=float, default=_env_float("DEMO_UPLOAD_TTL_HOURS", 24.0))
    parser.add_argument("--artifact-ttl-hours", type=float, default=_env_float("DEMO_ARTIFACT_TTL_HOURS", 24.0))
    parser.add_argument("--run-ttl-hours", type=float, default=_env_float("DEMO_RUN_TTL_HOURS", 24.0))
    parser.add_argument("--secret-ttl-hours", type=float, default=_env_float("DEMO_SECRET_TTL_HOURS", 6.0))
    parser.add_argument("--interval-seconds", type=int, default=_env_int("DEMO_CLEANUP_INTERVAL_SECONDS", 3600))
    parser.add_argument("--loop", action="store_true", help="Run cleanup forever, sleeping between passes.")
    parser.add_argument("--dry-run", action="store_true", help="Report what would be deleted without deleting it.")
    return parser


if __name__ == "__main__":
    raise SystemExit(main())
