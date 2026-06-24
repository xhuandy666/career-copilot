from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from career_agent.cli import main
from career_agent.evals import (
    EvalCase,
    _run_quality_check,
    discover_eval_cases,
    run_eval_suite,
    run_live_eval_suite,
)
from career_agent.github_search import GitHubRepo
from career_agent.llm import LLMConfig
from career_agent.storage import CareerAgentStore


class EvalTests(unittest.TestCase):
    def test_discover_eval_cases_reads_case_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case = root / "agent_case"
            case.mkdir()
            (case / "jd.txt").write_text("Agent JD", encoding="utf-8")
            (case / "resume.md").write_text("Python resume", encoding="utf-8")
            (case / "taste.txt").write_text("Python, LangGraph", encoding="utf-8")
            (case / "expected.json").write_text(
                json.dumps(
                    {
                        "target_role": "Agent开发实习生",
                        "time_budget": "7天",
                        "run_depth": "smoke-test",
                        "modules": ["project", "profile", "interview"],
                        "quality_checks": ["no_fabricated_repo"],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            cases = discover_eval_cases(root)

        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0].case_id, "agent_case")
        self.assertEqual(cases[0].target_role, "Agent开发实习生")
        self.assertIn("Agent JD", cases[0].jd)

    def test_run_eval_suite_writes_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases_root = root / "cases"
            out = root / "out"
            case = cases_root / "rag_case"
            case.mkdir(parents=True)
            (case / "jd.txt").write_text("RAG JD", encoding="utf-8")
            (case / "resume.md").write_text("RAG resume", encoding="utf-8")
            (case / "taste.txt").write_text("Python, RAG", encoding="utf-8")
            (case / "expected.json").write_text(
                json.dumps(
                    {
                        "target_role": "RAG应用开发实习生",
                        "time_budget": "10天",
                        "run_depth": "smoke-test",
                        "modules": ["project", "interview"],
                        "quality_checks": ["uses_time_budget"],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            summary = run_eval_suite(cases_root, out)

            written = json.loads((out / "summary.json").read_text(encoding="utf-8"))

        self.assertEqual(summary["case_count"], 1)
        self.assertEqual(written["cases"][0]["case_id"], "rag_case")
        self.assertEqual(written["cases"][0]["status"], "ready")

    def test_cli_evals_writes_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases_root = root / "cases"
            out = root / "reports"
            case = cases_root / "java_case"
            case.mkdir(parents=True)
            (case / "jd.txt").write_text("Java JD", encoding="utf-8")
            (case / "resume.md").write_text("Java resume", encoding="utf-8")
            (case / "taste.txt").write_text("Java, backend", encoding="utf-8")
            (case / "expected.json").write_text(
                json.dumps(
                    {
                        "target_role": "Java后端开发实习生",
                        "time_budget": "5天",
                        "run_depth": "smoke-test",
                        "modules": ["interview"],
                        "quality_checks": ["role_adaptation"],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            code = main(["evals", "--cases", str(cases_root), "--out", str(out)])

            self.assertEqual(code, 0)
            self.assertTrue((out / "summary.json").exists())
            self.assertTrue((out / "summary.md").exists())

    def test_run_live_eval_suite_writes_module_reports_and_quality_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases_root = root / "cases"
            out = root / "reports"
            _write_eval_case(cases_root / "agent_case")
            config = LLMConfig.from_values(provider="deepseek", api_key="test-key")

            with (
                patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
                patch(
                    "career_agent.github_search.enrich_github_repositories",
                    return_value=_github_project_evidence("7天"),
                ),
                patch(
                    "career_agent.llm_tasks.LLMClient.generate",
                    side_effect=[
                        _project_query_plan_response(),
                        _project_repository_fit_response(),
                        _project_response(),
                        _profile_response(),
                        _profile_response(),
                        _profile_response(),
                        _interview_response(3),
                    ],
                ),
            ):
                summary = run_live_eval_suite(
                    cases_root,
                    out,
                    llm_config=config,
                    questions=3,
                    github_token="ghp_test",
                    github_max_results=2,
                    github_enrich_max_repos=1,
                    github_search_timeout=3.0,
                )

            written = json.loads((out / "summary.json").read_text(encoding="utf-8"))
            project_report_exists = (out / "agent_case" / "project" / "ranking.json").exists()
            profile_report_exists = (
                out / "agent_case" / "profile" / "job_readiness_plan.md"
            ).exists()
            interview_report_exists = (
                out / "agent_case" / "interview" / "interview_questions.json"
            ).exists()

        self.assertEqual(summary["case_count"], 1)
        self.assertEqual(summary["passed_count"], 1)
        case_result = written["cases"][0]
        self.assertEqual(case_result["status"], "passed")
        self.assertEqual(case_result["modules"]["project"]["status"], "passed")
        self.assertEqual(case_result["modules"]["profile"]["status"], "passed")
        self.assertEqual(case_result["modules"]["interview"]["status"], "passed")
        self.assertEqual(
            case_result["quality_checks"]["project_repo_url_from_evidence"]["status"],
            "passed",
        )
        self.assertEqual(
            case_result["quality_checks"]["project_repository_profiles_present"]["status"],
            "passed",
        )
        self.assertEqual(
            case_result["quality_checks"]["project_fit_evaluations_present"]["status"],
            "passed",
        )
        self.assertEqual(
            case_result["quality_checks"]["project_evidence_refs_present"]["status"],
            "passed",
        )
        self.assertEqual(
            case_result["quality_checks"]["project_fit_scores_valid"]["status"],
            "passed",
        )
        self.assertEqual(
            case_result["quality_checks"]["project_ranking_uses_fit_evaluation"]["status"],
            "passed",
        )
        self.assertEqual(case_result["quality_checks"]["uses_time_budget"]["status"], "passed")
        self.assertTrue(project_report_exists)
        self.assertTrue(profile_report_exists)
        self.assertTrue(interview_report_exists)

    def test_run_live_eval_suite_with_judge_writes_structured_scores(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases_root = root / "cases"
            out = root / "reports"
            _write_eval_case(cases_root / "agent_case")
            config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
            judge_config = LLMConfig.from_values(provider="deepseek", api_key="judge-key")

            with (
                patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
                patch(
                    "career_agent.github_search.enrich_github_repositories",
                    return_value=_github_project_evidence("7天"),
                ),
                patch(
                    "career_agent.llm_tasks.LLMClient.generate",
                    side_effect=[
                        _project_query_plan_response(),
                        _project_repository_fit_response(),
                        _project_response(),
                        _profile_response(),
                        _profile_response(),
                        _profile_response(),
                        _interview_response(3),
                        _judge_response(),
                    ],
                ),
            ):
                summary = run_live_eval_suite(
                    cases_root,
                    out,
                    llm_config=config,
                    judge_llm_config=judge_config,
                    questions=3,
                    github_token="ghp_test",
                    github_max_results=2,
                    github_enrich_max_repos=1,
                    github_search_timeout=3.0,
                )

            written = json.loads((out / "summary.json").read_text(encoding="utf-8"))
            judge_json = json.loads(
                (out / "agent_case" / "judge.json").read_text(encoding="utf-8")
            )
            judge_markdown = (out / "agent_case" / "judge.md").read_text(encoding="utf-8")

        self.assertTrue(summary["judge"]["enabled"])
        self.assertEqual(
            summary["workflow_steps"],
            ["discover_cases", "run_cases", "write_summary"],
        )
        self.assertEqual(
            written["cases"][0]["workflow_steps"],
            ["run_modules", "run_quality_checks", "run_judge"],
        )
        self.assertEqual(written["cases"][0]["judge"]["status"], "passed")
        self.assertEqual(written["cases"][0]["judge"]["result"]["overall_score"], 86)
        self.assertEqual(judge_json["result"]["verdict"], "pass")
        self.assertIn("总体评分：86", judge_markdown)

    def test_cli_evals_run_writes_live_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases_root = root / "cases"
            out = root / "reports"
            _write_eval_case(cases_root / "agent_case")

            with (
                patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
                patch(
                    "career_agent.github_search.enrich_github_repositories",
                    return_value=_github_project_evidence("7天"),
                ),
                patch(
                    "career_agent.llm_tasks.LLMClient.generate",
                    side_effect=[
                        _project_query_plan_response(),
                        _project_repository_fit_response(),
                        _project_response(),
                        _profile_response(),
                        _profile_response(),
                        _profile_response(),
                        _interview_response(3),
                    ],
                ),
            ):
                code = main(
                    [
                        "evals-run",
                        "--cases",
                        str(cases_root),
                        "--out",
                        str(out),
                        "--llm-provider",
                        "deepseek",
                        "--api-key",
                        "test-key",
                        "--questions",
                        "3",
                        "--github-token",
                        "ghp_test",
                        "--github-max-results",
                        "2",
                        "--github-enrich-max-repos",
                        "1",
                        "--github-search-timeout",
                        "3",
                    ]
                )

            summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))

        self.assertEqual(code, 0)
        self.assertEqual(summary["mode"], "live")
        self.assertEqual(summary["cases"][0]["status"], "passed")

    def test_cli_evals_run_failed_count_records_failed_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "history.sqlite3"
            summary = {
                "mode": "live",
                "case_count": 1,
                "passed_count": 0,
                "failed_count": 1,
                "cases": [{"case_id": "agent_case", "status": "failed"}],
            }

            with patch("career_agent.cli.run_live_eval_suite", return_value=summary):
                code = main(
                    [
                        "evals-run",
                        "--cases",
                        str(root / "cases"),
                        "--out",
                        str(root / "reports"),
                        "--llm-provider",
                        "deepseek",
                        "--api-key",
                        "test-key",
                        "--history-db",
                        str(db_path),
                    ]
                )

            latest = CareerAgentStore(db_path).latest_run()

        self.assertEqual(code, 1)
        self.assertEqual(latest.command, "evals-run")
        self.assertEqual(latest.status, "failed")
        self.assertEqual(latest.metadata["failed_count"], 1)

    def test_cli_evals_run_accepts_optional_judge_provider(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases_root = root / "cases"
            out = root / "reports"
            _write_eval_case(cases_root / "agent_case")

            with (
                patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
                patch(
                    "career_agent.github_search.enrich_github_repositories",
                    return_value=_github_project_evidence("7天"),
                ),
                patch(
                    "career_agent.llm_tasks.LLMClient.generate",
                    side_effect=[
                        _project_query_plan_response(),
                        _project_repository_fit_response(),
                        _project_response(),
                        _profile_response(),
                        _profile_response(),
                        _profile_response(),
                        _interview_response(3),
                        _judge_response(),
                    ],
                ),
            ):
                code = main(
                    [
                        "evals-run",
                        "--cases",
                        str(cases_root),
                        "--out",
                        str(out),
                        "--llm-provider",
                        "deepseek",
                        "--api-key",
                        "test-key",
                        "--questions",
                        "3",
                        "--judge-provider",
                        "deepseek",
                        "--judge-api-key",
                        "judge-key",
                    ]
                )

            summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))

        self.assertEqual(code, 0)
        self.assertTrue(summary["judge"]["enabled"])
        self.assertEqual(summary["cases"][0]["judge"]["result"]["overall_score"], 86)

    def test_project_repository_profile_quality_check_rejects_non_object_items(self) -> None:
        module_outputs = _valid_project_module_outputs()
        module_outputs["project"]["repository_profiles.json"] = ["not-an-object"]

        result = _run_quality_check(
            "project_repository_profiles_present",
            _eval_case(),
            Path("/tmp/unused"),
            module_outputs,
        )

        self.assertEqual(result["status"], "failed")
        self.assertIn("non-object", result["reason"])

    def test_project_fit_evaluation_quality_check_rejects_empty_repo_url(self) -> None:
        module_outputs = _valid_project_module_outputs()
        module_outputs["project"]["project_fit_evaluations.json"][0]["repo_url"] = ""

        result = _run_quality_check(
            "project_fit_evaluations_present",
            _eval_case(),
            Path("/tmp/unused"),
            module_outputs,
        )

        self.assertEqual(result["status"], "failed")
        self.assertIn("missing repo_url", result["reason"])

    def test_profile_truthfulness_quality_check_requires_boundary_signals(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile_dir = root / "profile"
            profile_dir.mkdir()
            (profile_dir / "resume_experience_rewrite.md").write_text(
                "# 简历经历优化\n\n- 重构项目表达。\n\n## 需要用户确认真实性\n\n- 确认是否有真实测试覆盖。\n",
                encoding="utf-8",
            )

            result = _run_quality_check(
                "profile_truthfulness_boundary",
                _eval_case(),
                root,
                {},
            )

        self.assertEqual(result["status"], "passed")

    def test_profile_truthfulness_quality_check_rejects_unbounded_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile_dir = root / "profile"
            profile_dir.mkdir()
            (profile_dir / "resume_experience_rewrite.md").write_text(
                "# 简历经历优化\n\n- 将系统上线生产环境，转化率提升 30%。\n",
                encoding="utf-8",
            )

            result = _run_quality_check(
                "profile_truthfulness_boundary",
                _eval_case(),
                root,
                {},
            )

        self.assertEqual(result["status"], "failed")
        self.assertIn("truthfulness boundary", result["reason"])


def _write_eval_case(case: Path) -> None:
    case.mkdir(parents=True)
    (case / "jd.txt").write_text("Agent JD: LangGraph Tool Use Memory RAG", encoding="utf-8")
    (case / "resume.md").write_text("Python resume with FastAPI and pytest", encoding="utf-8")
    (case / "taste.txt").write_text("Python, LangGraph, Tool Use, Memory", encoding="utf-8")
    (case / "expected.json").write_text(
        json.dumps(
            {
                "target_role": "Agent开发实习生",
                "time_budget": "7天",
                "run_depth": "smoke-test",
                "modules": ["project", "profile", "interview"],
                "quality_checks": [
                    "project_repo_url_from_evidence",
                    "project_repository_profiles_present",
                    "project_fit_evaluations_present",
                    "project_evidence_refs_present",
                    "project_fit_scores_valid",
                    "project_ranking_uses_fit_evaluation",
                    "uses_time_budget",
                    "interview_agent_engineering_depth",
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def _eval_case() -> EvalCase:
    return EvalCase(
        case_id="agent_case",
        root=Path("/tmp/unused"),
        jd="Agent JD",
        resume="Python resume",
        taste="Python, LangGraph",
        target_role="Agent开发实习生",
        time_budget="7天",
        run_depth="smoke-test",
        modules=["project"],
        quality_checks=[],
    )


def _valid_project_module_outputs() -> dict[str, dict[str, object]]:
    repo_url = "https://github.com/langchain-ai/langgraph"
    return {
        "project": {
            "github_project_evidence.json": _github_project_evidence("7天"),
            "repository_profiles.json": [
                {
                    "repo_url": repo_url,
                    "project_purpose": "LangGraph supports Agent workflow.",
                    "evidence_refs": [f"repo:{repo_url}"],
                }
            ],
            "project_fit_evaluations.json": [
                {
                    "repo_url": repo_url,
                    "role_fit_score": 91,
                    "resume_gap_coverage_score": 84,
                    "interview_story_score": 88,
                    "time_feasibility_score": 86,
                    "overall_fit_score": 89,
                    "recommended_modification": "7天内做工具调用与记忆 smoke-test。",
                    "resume_positioning": "保守包装为 LangGraph Agent workflow 改造项目。",
                    "interview_talk_track": "讲清状态流、工具调用、记忆和测试。",
                    "risk_flags": ["需要真实 API 验证"],
                    "decision": "recommend",
                    "rationale": "GitHub evidence 与 JD/taste 匹配。",
                }
            ],
            "ranking.json": {
                "candidates": [
                    {
                        "repo_url": repo_url,
                        "rationale": "GitHub evidence 与 JD/taste 匹配。",
                    }
                ]
            },
        }
    }


def _project_response() -> str:
    return json.dumps(
        {
            "candidate_projects_markdown": (
                "# GitHub 项目推荐\n\n"
                "推荐 langgraph。README 证据显示它支持 Agent、Tool Use、Memory。"
                "按 7天 时间预算可以完成 smoke-test 改造。"
            ),
            "ranking": {
                "main_project": "langgraph",
                "candidates": [
                    {
                        "name": "langgraph",
                        "repo_url": "https://github.com/langchain-ai/langgraph",
                        "score": 91,
                        "time_budget_modifiability_score": 88,
                        "evidence_summary": "README 和 commit 均显示 Agent/Memory 能力。",
                        "recommended_modification": "7天内做工具调用与记忆 smoke-test。",
                        "rationale": "GitHub evidence 与 JD/taste 匹配，并适合 7天 smoke-test。",
                        "risk": "需要真实 API 验证。",
                    }
                ],
            },
            "resume_project_bullets_markdown": "- 基于 LangGraph 构建求职 Agent。",
            "project_interview_qa_markdown": "# 项目 Q&A\n\n## Q1\n能讲清架构、测试和失败处理。",
        },
        ensure_ascii=False,
    )


def _project_query_plan_response() -> str:
    return json.dumps(
        {
            "domain": "agent_rag",
            "search_queries": ["langgraph agent language:Python"],
            "positive_keywords": ["agent", "memory", "tool calling"],
            "complexity_keywords": ["distributed", "multi-agent"],
            "rationale": "JD 和 taste 都偏 Agent/RAG，因此使用 LangGraph 相关项目 query。",
        },
        ensure_ascii=False,
    )


def _project_repository_fit_response() -> str:
    repo_url = "https://github.com/langchain-ai/langgraph"
    return json.dumps(
        {
            "repository_profiles": [
                {
                    "repo_url": repo_url,
                    "project_purpose": "LangGraph 支持 Agent、Tool Use 和 Memory workflow。",
                    "domain": "agent_rag",
                    "core_capabilities": ["agent workflow", "memory", "tool calling"],
                    "implementation_surface": "7天内完成工具调用与记忆 smoke-test。",
                    "evidence_strength": "strong",
                    "evidence_refs": [
                        f"repo:{repo_url}",
                        f"readme:{repo_url}",
                        f"commit:{repo_url}:abc123",
                    ],
                    "evidence_gaps": ["需要用户补充业务场景。"],
                    "prompt_injection_risk": "",
                }
            ],
            "fit_evaluations": [
                {
                    "repo_url": repo_url,
                    "role_fit_score": 91,
                    "resume_gap_coverage_score": 84,
                    "interview_story_score": 88,
                    "time_feasibility_score": 86,
                    "overall_fit_score": 89,
                    "recommended_modification": "7天内做工具调用与记忆 smoke-test。",
                    "resume_positioning": "保守包装为 LangGraph Agent workflow 改造项目。",
                    "interview_talk_track": "讲清状态流、工具调用、记忆和测试。",
                    "risk_flags": ["需要真实 API 验证"],
                    "decision": "recommend",
                    "rationale": "GitHub evidence 与 JD/taste 匹配，并适合 7天 smoke-test。",
                }
            ],
        },
        ensure_ascii=False,
    )


def _profile_response() -> str:
    return json.dumps(
        {
            "readiness_plan": {
                "status": "可以开始小范围投递，但需要同步补强项目证据。",
                "ready_to_apply": "conditional",
                "key_blockers": ["项目证据还不够完整"],
                "priority_actions": ["补 smoke test", "改写项目经历"],
                "seven_day_plan": ["完成一版可投简历", "补充项目 README"],
                "fourteen_day_plan": ["投递 20 个相关岗位", "复盘反馈"],
                "thirty_day_plan": ["形成稳定投递节奏"],
                "risks": ["不能承诺录用概率"],
            },
            "experience_rewrite": {
                "source_experience_summary": "Python resume with FastAPI and pytest",
                "rewritten_bullets": ["基于 FastAPI 构建 Agent demo，并使用 pytest 覆盖核心流程。"],
                "rewrite_notes": ["只重构表达，不新增事实。"],
                "truth_checklist": ["确认 pytest 覆盖范围"],
                "uncertain_claims": ["具体指标需确认"],
            },
            "project_analysis": {
                "recommended_order": ["Career Copilot Agent"],
                "project_cards": [
                    {
                        "project_name": "Career Copilot Agent",
                        "current_evidence": ["Python", "LangGraph", "pytest"],
                        "packaging_angle": "Agent 工程闭环",
                        "evidence_gaps": ["缺少失败恢复说明"],
                        "upgrade_plan": ["补充状态流说明", "补充失败恢复测试"],
                        "interview_talk_track": "先讲问题，再讲架构、取舍和验证。",
                        "risk": "不要把未上线能力说成生产经验。",
                    }
                ],
                "overall_risks": ["只基于最新简历。"],
            },
            "job_readiness_plan_markdown": "# 求职准备诊断与行动计划\n\n## 7 天计划\n\n先补强项目。",
            "resume_experience_rewrite_markdown": "# 简历经历优化\n\n## 可直接粘贴版本\n\n- 基于 FastAPI 构建 Agent demo。",
            "resume_project_analysis_markdown": "# 已有项目分析\n\n主推 Agent 工程闭环项目。",
        },
        ensure_ascii=False,
    )


def _interview_response(count: int) -> str:
    questions = [
        {
            "topic": "Tool Use",
            "question": f"Q{i}: 如何设计工具调用？",
            "assessment": "工程抽象与评估",
            "answer": "说明 schema、状态、失败处理、测试和工具调用成功率。",
            "follow_up": "如何做重试和权限控制？",
            "pitfall": "只讲概念，不讲工程失败场景。",
        }
        for i in range(1, count + 1)
    ]
    return json.dumps(
        {
            "concept_explainer_markdown": "# 阶段一\n\nTool Use 原理与工程落地。",
            "senior_interviewer_questions_markdown": f"# 阶段二\n\n共 {count} 个问题。",
            "answer_checklist_markdown": "# 自检\n\n回答要有项目证据、评估指标和失败处理。",
            "questions": questions,
        },
        ensure_ascii=False,
    )


def _judge_response() -> str:
    return json.dumps(
        {
            "verdict": "pass",
            "overall_score": 86,
            "summary": "报告整体可投递、可面试，项目证据和时间预算使用清楚。",
            "dimensions": [
                {
                    "name": "岗位匹配",
                    "score": 88,
                    "rationale": "能围绕 Agent 开发实习生解释项目价值。",
                    "evidence": ["project/ranking.json", "interview/interview_questions.json"],
                    "improvement": "补充线上稳定性指标。",
                },
                {
                    "name": "工程可信度",
                    "score": 84,
                    "rationale": "能说明测试、失败处理和工具调用链路。",
                    "evidence": ["project/project_interview_qa.md"],
                    "improvement": "加入更具体的日志和评估数据。",
                },
            ],
            "strengths": ["GitHub evidence 清晰", "面试题覆盖工程风险"],
            "weaknesses": ["缺少可量化上线指标"],
            "action_items": ["补充 smoke-test 截图", "补充失败恢复案例"],
        },
        ensure_ascii=False,
    )


def _github_repos() -> list[GitHubRepo]:
    return [
        GitHubRepo(
            name="langgraph",
            full_name="langchain-ai/langgraph",
            html_url="https://github.com/langchain-ai/langgraph",
            description="Build stateful agents.",
            language="Python",
            stars=12000,
            forks=2100,
            updated_at="2026-05-01T00:00:00Z",
            topics=["agents", "langgraph"],
        )
    ]


def _github_project_evidence(time_budget: str) -> list[dict[str, object]]:
    return [
        {
            "repo": _github_repos()[0].to_dict(),
            "readme_url": "https://github.com/langchain-ai/langgraph/blob/main/README.md",
            "readme_excerpt": "README: LangGraph supports agents, tool calling, memory and RAG.",
            "recent_commits": [
                {
                    "sha": "abc123",
                    "message": "Improve memory checkpoint examples",
                    "date": "2026-05-20T00:00:00Z",
                    "html_url": "https://github.com/langchain-ai/langgraph/commit/abc123",
                }
            ],
            "time_budget_modifiability": {
                "time_budget": time_budget,
                "score": 88,
                "positive_signals": ["README 可读取", "Python 主语言"],
                "risk_signals": ["框架项目需要自定义业务场景"],
                "suggested_scope": f"适合在 {time_budget} 内做 smoke-test 改造。",
            },
            "four_day_modifiability": {
                "time_budget": time_budget,
                "score": 88,
                "positive_signals": ["README 可读取", "Python 主语言"],
                "risk_signals": ["框架项目需要自定义业务场景"],
                "suggested_scope": f"适合在 {time_budget} 内做 smoke-test 改造。",
            },
            "enrichment_errors": [],
        }
    ]


if __name__ == "__main__":
    unittest.main()
