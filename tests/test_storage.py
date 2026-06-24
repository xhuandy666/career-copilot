from __future__ import annotations

import json
import sqlite3
import stat
import tempfile
import unittest
from pathlib import Path

from career_agent.storage import CareerAgentStore, RunRecord, artifact_paths


class StorageTests(unittest.TestCase):
    def test_records_run_and_artifacts_in_sqlite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "history.sqlite3"
            report_dir = Path(tmp) / "reports" / "interview"
            (report_dir / "concept_explainer.md").parent.mkdir(parents=True)
            (report_dir / "concept_explainer.md").write_text("# Concept", encoding="utf-8")
            (report_dir / "interview_questions.json").write_text("[]", encoding="utf-8")
            store = CareerAgentStore(db_path)

            run_id = store.record_run(
                command="interview",
                status="success",
                out_dir=report_dir,
                target_role="Agent开发实习生",
                time_budget="7天",
                run_depth="smoke-test",
                taste="Python, Memory",
                provider="qwen",
                model="qwen-plus",
                artifacts=artifact_paths(report_dir),
                metadata={"questions": 3},
            )
            latest = store.latest_run()
            runs = store.list_runs(limit=10)
            shown = store.get_run(run_id)

        self.assertEqual(latest.run_id, run_id)
        self.assertEqual(len(runs), 1)
        self.assertEqual(shown.command, "interview")
        self.assertEqual(shown.status, "success")
        self.assertEqual(shown.target_role, "Agent开发实习生")
        self.assertEqual(shown.metadata["questions"], 3)
        self.assertEqual(
            [artifact.name for artifact in shown.artifacts],
            ["concept_explainer.md", "interview_questions.json"],
        )

    def test_history_db_file_is_owner_read_write_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "history.sqlite3"
            CareerAgentStore(db_path)

            mode = stat.S_IMODE(db_path.stat().st_mode)

        self.assertEqual(mode, 0o600)

    def test_schema_creates_history_query_indexes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "history.sqlite3"
            CareerAgentStore(db_path)
            with sqlite3.connect(db_path) as conn:
                rows = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'index'"
                ).fetchall()

        index_names = {row[0] for row in rows}
        self.assertIn("idx_runs_finished_at", index_names)
        self.assertIn("idx_artifacts_run_id_path", index_names)

    def test_records_failed_run_without_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = CareerAgentStore(Path(tmp) / "history.sqlite3")

            run_id = store.record_run(
                command="project",
                status="failed",
                out_dir=Path(tmp) / "reports" / "project",
                target_role="Agent开发实习生",
                time_budget="7天",
                run_depth="smoke-test",
                error="llm_not_configured",
            )
            shown = store.get_run(run_id)

        self.assertEqual(shown.status, "failed")
        self.assertEqual(shown.error, "llm_not_configured")
        self.assertEqual(shown.artifacts, [])

    def test_user_preferences_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = CareerAgentStore(Path(tmp) / "history.sqlite3")

            store.set_preference("target_role", "Agent开发实习生")
            store.set_preference("llm_provider", "qwen")

            preferences = store.list_preferences()

        self.assertEqual(preferences["target_role"], "Agent开发实习生")
        self.assertEqual(preferences["llm_provider"], "qwen")

    def test_set_preferences_ignores_empty_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = CareerAgentStore(Path(tmp) / "history.sqlite3")

            store.set_preferences(
                {
                    "target_role": "Agent开发实习生",
                    "resume_path": "",
                    "taste": None,
                }
            )

            preferences = store.list_preferences()

        self.assertEqual(preferences, {"target_role": "Agent开发实习生"})

    def test_unset_and_clear_preferences(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = CareerAgentStore(Path(tmp) / "history.sqlite3")
            store.set_preferences({"target_role": "Agent开发实习生", "taste": "Python"})

            removed = store.unset_preference("taste")
            missing_removed = store.unset_preference("missing")
            after_unset = store.list_preferences()
            store.clear_preferences()
            after_clear = store.list_preferences()

        self.assertTrue(removed)
        self.assertFalse(missing_removed)
        self.assertEqual(after_unset, {"target_role": "Agent开发实习生"})
        self.assertEqual(after_clear, {})

    def test_delete_run_and_clear_history_remove_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = CareerAgentStore(root / "history.sqlite3")
            report_dir = root / "reports"
            report_dir.mkdir()
            (report_dir / "report.md").write_text("# Report", encoding="utf-8")
            first = store.record_run(
                command="interview",
                status="success",
                out_dir=report_dir,
                artifacts=artifact_paths(report_dir),
            )
            second = store.record_run(command="profile", status="success", out_dir=root / "p")

            deleted = store.delete_run(first)
            missing_deleted = store.delete_run("missing")
            remaining_after_delete = [run.run_id for run in store.list_runs()]
            store.clear_history()
            remaining_after_clear = store.list_runs()

        self.assertTrue(deleted)
        self.assertFalse(missing_deleted)
        self.assertEqual(remaining_after_delete, [second])
        self.assertEqual(remaining_after_clear, [])

    def test_export_history_returns_json_ready_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = CareerAgentStore(root / "history.sqlite3")
            report_dir = root / "reports"
            report_dir.mkdir()
            (report_dir / "report.md").write_text("# Report", encoding="utf-8")
            run_id = store.record_run(
                command="interview",
                status="success",
                out_dir=report_dir,
                artifacts=artifact_paths(report_dir),
            )
            store.set_preference("target_role", "Agent开发实习生")

            exported = store.export_history()
            rendered = json.dumps(exported, ensure_ascii=False)

        self.assertIn(run_id, rendered)
        self.assertEqual(exported["preferences"]["target_role"], "Agent开发实习生")
        self.assertEqual(exported["runs"][0]["artifacts"][0]["name"], "report.md")

    def test_history_redacts_secret_like_values_from_errors_and_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            secret = "sk-test-secret-1234567890"
            github_token = "ghp_testsecret1234567890"
            store = CareerAgentStore(Path(tmp) / "history.sqlite3")

            run_id = store.record_run(
                command="interview",
                status="failed",
                out_dir=Path(tmp) / "reports",
                error=f"request failed Authorization: Bearer {secret}",
                metadata={
                    "safe_inputs": {
                        "base_url": f"https://user:{secret}@example.com/v1",
                        "note": f"github={github_token}",
                    }
                },
            )

            shown = store.get_run(run_id)
            rendered = json.dumps(store.export_history(), ensure_ascii=False)

        self.assertIn("[REDACTED_SECRET]", shown.error)
        self.assertNotIn(secret, rendered)
        self.assertNotIn(github_token, rendered)
        self.assertNotIn("user:", rendered)

    def test_get_missing_run_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = CareerAgentStore(Path(tmp) / "history.sqlite3")

            run = store.get_run("missing")

        self.assertIsNone(run)

    def test_run_record_formats_for_cli(self) -> None:
        record = RunRecord(
            run_id="abc",
            command="profile",
            status="success",
            out_dir="/tmp/reports/profile",
            started_at="2026-06-06T12:00:00Z",
            finished_at="2026-06-06T12:00:01Z",
            target_role="Agent开发实习生",
            time_budget="7天",
            run_depth="smoke-test",
            taste="Python",
            provider="qwen",
            model="qwen-plus",
            judge_provider=None,
            judge_model=None,
            error=None,
            metadata={},
            artifacts=[],
        )

        self.assertIn("abc", record.summary_line())
        self.assertIn("profile", record.summary_line())
        self.assertIn("success", record.summary_line())


if __name__ == "__main__":
    unittest.main()
