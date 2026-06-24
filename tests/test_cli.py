from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from career_agent.cli import main
from career_agent.github_search import GitHubRepo
from career_agent.storage import CareerAgentStore
from tests.fixtures import (
    _agent_project_query_plan_response,
    _github_project_evidence,
    _github_repos,
    _interview_response,
    _profile_response,
    _project_query_plan_response,
    _project_repository_fit_response,
    _project_response,
)


class CliTests(unittest.TestCase):
    def test_cli_prompts_when_api_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stderr = io.StringIO()
            with (
                patch.dict(os.environ, {}, clear=True),
                patch("career_agent.cli._load_dotenv_if_available", return_value=None),
                patch("sys.stderr", stderr),
            ):
                code = main(["interview", "--jd", "Python Agent", "--out", str(Path(tmp) / "out")])
            self.assertEqual(code, 2)
            self.assertIn("API Key", stderr.getvalue())
            self.assertFalse((Path(tmp) / "out" / "senior_interviewer_questions.md").exists())

    def test_cli_records_failed_run_in_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "history.sqlite3"
            stderr = io.StringIO()
            with (
                patch.dict(os.environ, {}, clear=True),
                patch("career_agent.cli._load_dotenv_if_available", return_value=None),
                patch("sys.stderr", stderr),
            ):
                code = main(
                    [
                        "interview",
                        "--jd",
                        "Python Agent",
                        "--out",
                        str(root / "out"),
                        "--history-db",
                        str(db_path),
                    ]
                )

            latest = CareerAgentStore(db_path).latest_run()

        self.assertEqual(code, 2)
        self.assertEqual(latest.command, "interview")
        self.assertEqual(latest.status, "failed")
        self.assertIn("llm_not_configured", latest.error)

    def test_cli_interview_does_not_prompt_for_resume(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stderr = io.StringIO()
            with (
                patch.dict(os.environ, {}, clear=True),
                patch("career_agent.cli._load_dotenv_if_available", return_value=None),
                patch("sys.stderr", stderr),
                patch("sys.stdin.isatty", return_value=True),
                patch("builtins.input", side_effect=AssertionError("unexpected prompt")),
            ):
                code = main(["interview", "--jd", "Python Agent", "--out", str(Path(tmp) / "out")])
            self.assertEqual(code, 2)
            self.assertIn("API Key", stderr.getvalue())

    def test_cli_writes_all_reports_with_mock_llm(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jd = root / "jd.txt"
            resume = root / "resume.md"
            out = root / "reports"
            jd.write_text("Python Agent LangGraph Tool Use Memory", encoding="utf-8")
            resume.write_text("Python FastAPI LangGraph Agent demo pytest", encoding="utf-8")
            with (
                patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
                patch("career_agent.github_search.enrich_github_repositories", return_value=_github_project_evidence()),
                patch(
                    "career_agent.llm_tasks.LLMClient.generate",
                    side_effect=[
                        _project_query_plan_response(),
                        _project_repository_fit_response(),
                        _project_response(),
                        _profile_response(),
                        _profile_response(),
                        _profile_response(),
                        _interview_response(12),
                    ],
                ),
            ):
                code = main(
                    [
                        "all",
                        "--jd",
                        str(jd),
                        "--resume",
                        str(resume),
                        "--questions",
                        "12",
                        "--target-role",
                        "Agent开发实习生",
                        "--llm-provider",
                        "deepseek",
                        "--model",
                        "deepseek-chat",
                        "--api-key",
                        "test-key",
                        "--out",
                        str(out),
                    ]
                )
            self.assertEqual(code, 0)
            self.assertTrue((out / "project" / "candidate_projects.md").exists())
            self.assertTrue((out / "project" / "github_search_results.json").exists())
            self.assertTrue((out / "project" / "github_project_evidence.json").exists())
            self.assertTrue((out / "project" / "repository_profiles.json").exists())
            self.assertTrue((out / "project" / "project_fit_evaluations.json").exists())
            self.assertTrue((out / "profile" / "job_readiness_plan.md").exists())
            self.assertTrue((out / "profile" / "resume_experience_rewrite.md").exists())
            self.assertTrue((out / "profile" / "resume_project_analysis.md").exists())
            self.assertTrue((out / "profile" / "job_readiness_plan.json").exists())
            self.assertTrue((out / "profile" / "resume_experience_rewrite.json").exists())
            self.assertTrue((out / "profile" / "resume_project_analysis.json").exists())
            self.assertFalse((out / "profile" / "resume_level_analysis.md").exists())
            self.assertFalse((out / "profile" / "resume_project_packaging.md").exists())
            self.assertFalse((out / "profile" / "profile_level.md").exists())
            self.assertFalse((out / "profile" / "target_companies.md").exists())
            self.assertFalse((out / "profile" / "application_strategy.md").exists())
            self.assertFalse((out / "profile" / "profile_scorecard.json").exists())
            self.assertTrue((out / "interview" / "senior_interviewer_questions.md").exists())
            data = json.loads((out / "interview" / "interview_questions.json").read_text())
            self.assertEqual(len(data), 12)

    def test_cli_records_successful_run_and_history_commands_show_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "history.sqlite3"
            out = root / "interview"
            stdout = io.StringIO()
            with (
                patch(
                    "career_agent.llm_tasks.LLMClient.generate",
                    return_value=_interview_response(3),
                ),
                patch("sys.stdout", stdout),
            ):
                code = main(
                    [
                        "interview",
                        "--jd",
                        "Python Agent Tool Use",
                        "--questions",
                        "3",
                        "--llm-provider",
                        "deepseek",
                        "--api-key",
                        "test-key",
                        "--out",
                        str(out),
                        "--history-db",
                        str(db_path),
                    ]
                )
            store = CareerAgentStore(db_path)
            latest = store.latest_run()
            self.assertEqual(code, 0)
            self.assertEqual(latest.command, "interview")
            self.assertEqual(latest.status, "success")
            self.assertEqual(latest.provider, "deepseek")
            self.assertEqual(len(store.get_run(latest.run_id).artifacts), 4)

            history_stdout = io.StringIO()
            with patch("sys.stdout", history_stdout):
                history_code = main(
                    ["history", "show", latest.run_id, "--history-db", str(db_path)]
                )

        self.assertEqual(history_code, 0)
        self.assertIn(latest.run_id, history_stdout.getvalue())
        self.assertIn("interview_questions.json", history_stdout.getvalue())

    def test_cli_loads_dotenv_before_resolving_default_provider_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text("DASHSCOPE_API_KEY=qwen-dotenv-key\n", encoding="utf-8")
            cwd = Path.cwd()
            os.chdir(root)
            try:
                with (
                    patch.dict(os.environ, {}, clear=True),
                    patch(
                        "career_agent.llm_tasks.LLMClient.generate",
                        return_value=_interview_response(1),
                    ),
                ):
                    code = main(
                        [
                            "interview",
                            "--jd",
                            "Python Agent",
                            "--questions",
                            "1",
                            "--out",
                            str(root / "out"),
                        ]
                    )
                report_exists = (root / "out" / "interview_questions.json").exists()
            finally:
                os.chdir(cwd)

            self.assertEqual(code, 0)
            self.assertTrue(report_exists)

    def test_cli_accepts_api_key_from_stdin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stdin = io.StringIO("stdin-key\n")
            captured_payload: dict[str, object] = {}

            def fake_generate(prompt: str, system: str | None = None) -> str:
                del system
                captured_payload.update(json.loads(prompt))
                return _interview_response(1)

            with (
                patch("sys.stdin", stdin),
                patch("career_agent.llm_tasks.LLMClient.generate", side_effect=fake_generate),
            ):
                code = main(
                    [
                        "interview",
                        "--jd",
                        "Python Agent",
                        "--questions",
                        "1",
                        "--llm-provider",
                        "deepseek",
                        "--api-key-stdin",
                        "--out",
                        str(root / "out"),
                    ]
                )

        self.assertEqual(code, 0)
        self.assertEqual(captured_payload["question_count"], 1)

    def test_cli_redacts_resume_contact_info_before_llm_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            resume = root / "resume.md"
            resume.write_text(
                "姓名 Andy\n邮箱 andy@example.com\n电话 138-0013-8000\n项目 LangGraph",
                encoding="utf-8",
            )
            captured_payload: dict[str, object] = {}

            def fake_generate(prompt: str, system: str | None = None) -> str:
                del system
                captured_payload.update(json.loads(prompt))
                return _profile_response()

            with patch("career_agent.llm_tasks.LLMClient.generate", side_effect=fake_generate):
                code = main(
                    [
                        "profile",
                        "--resume",
                        str(resume),
                        "--llm-provider",
                        "deepseek",
                        "--api-key",
                        "test-key",
                        "--out",
                        str(root / "profile"),
                    ]
                )

        self.assertEqual(code, 0)
        self.assertIn("[REDACTED_EMAIL]", captured_payload["resume_text"])
        self.assertIn("[REDACTED_PHONE]", captured_payload["resume_text"])
        self.assertNotIn("andy@example.com", captured_payload["resume_text"])
        self.assertNotIn("138-0013-8000", captured_payload["resume_text"])

    def test_cli_requires_resume_for_profile_unless_default_inputs_are_explicitly_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stderr = io.StringIO()
            with (
                patch("career_agent.llm_tasks.LLMClient.generate") as generate,
                patch("sys.stderr", stderr),
            ):
                code = main(
                    [
                        "profile",
                        "--llm-provider",
                        "deepseek",
                        "--api-key",
                        "test-key",
                        "--out",
                        str(root / "profile"),
                    ]
                )

        self.assertEqual(code, 2)
        self.assertIn("缺少 resume", stderr.getvalue())
        generate.assert_not_called()

    def test_cli_reuses_history_preferences_without_overriding_explicit_args(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "history.sqlite3"
            jd = root / "jd.txt"
            jd.write_text("Python Agent Tool Use Memory", encoding="utf-8")
            resume = root / "resume.md"
            resume.write_text("Python FastAPI LangGraph Agent demo pytest", encoding="utf-8")
            store = CareerAgentStore(db_path)
            store.set_preferences(
                {
                    "jd_path": str(jd),
                    "resume_path": str(resume),
                    "target_role": "Agent开发实习生",
                    "time_budget": "9天",
                    "run_depth": "local-full-run",
                    "taste": "Python, LangGraph, Memory",
                    "llm_provider": "deepseek",
                    "model": "deepseek-chat",
                    "questions": "3",
                }
            )

            captured_payload: dict[str, object] = {}

            def fake_generate(prompt: str, system: str | None = None) -> str:
                del system
                captured_payload.update(json.loads(prompt))
                return _interview_response(3)

            with patch("career_agent.llm_tasks.LLMClient.generate", side_effect=fake_generate):
                code = main(
                    [
                        "interview",
                        "--reuse-history",
                        "--target-role",
                        "RAG应用开发实习生",
                        "--api-key",
                        "test-key",
                        "--out",
                        str(root / "interview"),
                        "--history-db",
                        str(db_path),
                    ]
                )

            latest = CareerAgentStore(db_path).latest_run()

        self.assertEqual(code, 0)
        self.assertEqual(captured_payload["target_role"], "RAG应用开发实习生")
        self.assertEqual(captured_payload["question_count"], 3)
        self.assertIn("Python Agent Tool Use Memory", captured_payload["jd"])
        self.assertEqual(latest.target_role, "RAG应用开发实习生")
        self.assertEqual(latest.provider, "deepseek")

    def test_cli_successful_run_saves_safe_reuse_preferences(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "history.sqlite3"
            jd = root / "jd.txt"
            jd.write_text("Python Agent", encoding="utf-8")
            out = root / "interview"

            with patch(
                "career_agent.llm_tasks.LLMClient.generate",
                return_value=_interview_response(2),
            ):
                code = main(
                    [
                        "interview",
                        "--jd",
                        str(jd),
                        "--questions",
                        "2",
                        "--target-role",
                        "Agent开发实习生",
                        "--taste",
                        "Python, Memory",
                        "--llm-provider",
                        "deepseek",
                        "--model",
                        "deepseek-chat",
                        "--api-key",
                        "test-key",
                        "--out",
                        str(out),
                        "--history-db",
                        str(db_path),
                    ]
                )

            preferences = CareerAgentStore(db_path).list_preferences()

        self.assertEqual(code, 0)
        self.assertEqual(preferences["jd_path"], str(jd))
        self.assertEqual(preferences["target_role"], "Agent开发实习生")
        self.assertEqual(preferences["taste"], "Python, Memory")
        self.assertEqual(preferences["llm_provider"], "deepseek")
        self.assertEqual(preferences["model"], "deepseek-chat")
        self.assertNotIn("api_key", preferences)

    def test_cli_history_list_and_latest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "history.sqlite3"
            store = CareerAgentStore(db_path)
            store.record_run(
                command="profile",
                status="success",
                out_dir=Path(tmp) / "reports" / "profile",
                target_role="Agent开发实习生",
                provider="qwen",
                model="qwen-plus",
            )

            list_stdout = io.StringIO()
            with patch("sys.stdout", list_stdout):
                list_code = main(["history", "list", "--history-db", str(db_path)])

            latest_stdout = io.StringIO()
            with patch("sys.stdout", latest_stdout):
                latest_code = main(["history", "latest", "--history-db", str(db_path)])

        self.assertEqual(list_code, 0)
        self.assertIn("profile", list_stdout.getvalue())
        self.assertEqual(latest_code, 0)
        self.assertIn("Command: profile", latest_stdout.getvalue())

    def test_cli_prefs_set_list_unset_and_clear(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "history.sqlite3"

            set_code = main(
                [
                    "prefs",
                    "set",
                    "target_role",
                    "Agent开发实习生",
                    "--history-db",
                    str(db_path),
                ]
            )
            list_stdout = io.StringIO()
            with patch("sys.stdout", list_stdout):
                list_code = main(["prefs", "list", "--history-db", str(db_path)])
            unset_code = main(["prefs", "unset", "target_role", "--history-db", str(db_path)])
            clear_code = main(["prefs", "clear", "--yes", "--history-db", str(db_path)])

            preferences = CareerAgentStore(db_path).list_preferences()

        self.assertEqual(set_code, 0)
        self.assertEqual(list_code, 0)
        self.assertIn("target_role=Agent开发实习生", list_stdout.getvalue())
        self.assertEqual(unset_code, 0)
        self.assertEqual(clear_code, 0)
        self.assertEqual(preferences, {})

    def test_cli_history_delete_clear_and_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "history.sqlite3"
            export_path = root / "history.json"
            store = CareerAgentStore(db_path)
            first = store.record_run(command="profile", status="success", out_dir=root / "profile")
            second = store.record_run(command="interview", status="success", out_dir=root / "interview")

            delete_code = main(["history", "delete", first, "--history-db", str(db_path)])
            export_code = main(
                [
                    "history",
                    "export",
                    "--out",
                    str(export_path),
                    "--history-db",
                    str(db_path),
                ]
            )
            exported = json.loads(export_path.read_text(encoding="utf-8"))
            clear_code = main(["history", "clear", "--yes", "--history-db", str(db_path)])
            remaining = CareerAgentStore(db_path).list_runs()

        self.assertEqual(delete_code, 0)
        self.assertEqual(export_code, 0)
        self.assertEqual([run["run_id"] for run in exported["runs"]], [second])
        self.assertEqual(clear_code, 0)
        self.assertEqual(remaining, [])

    def test_cli_rerun_replays_core_command_from_safe_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "history.sqlite3"
            jd = root / "jd.txt"
            jd.write_text("Python Agent Tool Use", encoding="utf-8")
            captured_payloads: list[dict[str, object]] = []

            def fake_generate(prompt: str, system: str | None = None) -> str:
                del system
                captured_payloads.append(json.loads(prompt))
                return _interview_response(2)

            with patch("career_agent.llm_tasks.LLMClient.generate", side_effect=fake_generate):
                first_code = main(
                    [
                        "interview",
                        "--jd",
                        str(jd),
                        "--questions",
                        "2",
                        "--target-role",
                        "Agent开发实习生",
                        "--llm-provider",
                        "deepseek",
                        "--model",
                        "deepseek-chat",
                        "--api-key",
                        "test-key",
                        "--out",
                        str(root / "first"),
                        "--history-db",
                        str(db_path),
                    ]
                )
                first_run = CareerAgentStore(db_path).latest_run()
                rerun_code = main(
                    [
                        "rerun",
                        first_run.run_id,
                        "--api-key",
                        "test-key",
                        "--out",
                        str(root / "rerun"),
                        "--history-db",
                        str(db_path),
                    ]
                )

            latest = CareerAgentStore(db_path).latest_run()
            rerun_report_exists = (root / "rerun" / "interview_questions.json").exists()

        self.assertEqual(first_code, 0)
        self.assertEqual(rerun_code, 0)
        self.assertIn("Python Agent Tool Use", captured_payloads[1]["jd"])
        self.assertEqual(captured_payloads[1]["target_role"], "Agent开发实习生")
        self.assertTrue(rerun_report_exists)
        self.assertEqual(latest.command, "interview")

    def test_cli_project_passes_github_search_options(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jd = root / "jd.txt"
            resume = root / "resume.md"
            out = root / "project"
            jd.write_text("Python Agent LangGraph Tool Use Memory", encoding="utf-8")
            resume.write_text("Python FastAPI LangGraph Agent demo pytest", encoding="utf-8")

            def fake_search(
                queries: list[str],
                *,
                max_results: int,
                token: str | None,
                timeout: float,
            ) -> list[GitHubRepo]:
                self.assertEqual(queries[0], "langgraph agent language:Python")
                self.assertEqual(max_results, 2)
                self.assertEqual(token, "ghp_test")
                self.assertEqual(timeout, 3.0)
                return _github_repos()

            def fake_enrich(
                repos: list[GitHubRepo],
                *,
                token: str | None,
                timeout: float,
                time_budget: str,
            ) -> list[dict[str, object]]:
                self.assertEqual([repo.full_name for repo in repos], ["langchain-ai/langgraph"])
                self.assertEqual(token, "ghp_test")
                self.assertEqual(timeout, 3.0)
                self.assertEqual(time_budget, "10天")
                return _github_project_evidence()

            with (
                patch("career_agent.github_search.search_github_repositories", side_effect=fake_search),
                patch("career_agent.github_search.enrich_github_repositories", side_effect=fake_enrich),
                patch(
                    "career_agent.llm_tasks.LLMClient.generate",
                    side_effect=[
                        _agent_project_query_plan_response(),
                        _project_repository_fit_response(),
                        _project_response(),
                    ],
                ),
            ):
                code = main(
                    [
                        "project",
                        "--jd",
                        str(jd),
                        "--resume",
                        str(resume),
                        "--target-role",
                        "Agent开发实习生",
                        "--taste",
                        "Python, LangGraph, Tool Use, Memory",
                        "--llm-provider",
                        "deepseek",
                        "--api-key",
                        "test-key",
                        "--time-budget",
                        "10天",
                        "--github-token",
                        "ghp_test",
                        "--github-max-results",
                        "2",
                        "--github-enrich-max-repos",
                        "1",
                        "--github-search-timeout",
                        "3",
                        "--out",
                        str(out),
                    ]
                )

            self.assertEqual(code, 0)
            self.assertTrue((out / "github_search_results.json").exists())
            self.assertTrue((out / "github_project_evidence.json").exists())
            self.assertTrue((out / "repository_profiles.json").exists())
            self.assertTrue((out / "project_fit_evaluations.json").exists())

    def test_cli_profile_can_run_resume_experience_rewrite_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            resume = root / "resume.md"
            experience = root / "experience.md"
            out = root / "profile"
            resume.write_text("Python FastAPI 项目", encoding="utf-8")
            experience.write_text("负责 LangGraph 求职 Agent 项目，写了 pytest。", encoding="utf-8")
            captured_payload: dict[str, object] = {}

            def fake_generate(prompt: str, system: str | None = None) -> str:
                del system
                captured_payload.update(json.loads(prompt))
                return _profile_response()

            with patch("career_agent.llm_tasks.LLMClient.generate", side_effect=fake_generate):
                code = main(
                    [
                        "profile",
                        "--resume",
                        str(resume),
                        "--experience",
                        str(experience),
                        "--profile-mode",
                        "rewrite",
                        "--target-role",
                        "Agent开发实习生",
                        "--llm-provider",
                        "qwen",
                        "--api-key",
                        "test-key",
                        "--out",
                        str(out),
                    ]
                )

            self.assertEqual(code, 0)
            self.assertTrue((out / "resume_experience_rewrite.md").exists())
            self.assertTrue((out / "resume_experience_rewrite.json").exists())
            self.assertFalse((out / "job_readiness_plan.md").exists())
            self.assertFalse((out / "resume_project_analysis.md").exists())
            self.assertEqual(
                captured_payload["experience_text"],
                "负责 LangGraph 求职 Agent 项目，写了 pytest。",
            )


if __name__ == "__main__":
    unittest.main()
