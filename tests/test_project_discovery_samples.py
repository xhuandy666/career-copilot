from __future__ import annotations

import copy
import json
import unittest
from typing import Any
from unittest.mock import patch

from career_agent.engine import CareerAgentLLMError, CareerInputs, build_project_outputs
from career_agent.llm import LLMConfig
from tests.fixtures import (
    _agent_project_query_plan_response,
    _github_project_evidence,
    _github_repos,
)

REPO_URL = "https://github.com/langchain-ai/langgraph"
BACKUP_REPO_URL = "https://github.com/run-llama/llama_index"


class ProjectDiscoverySampleTests(unittest.TestCase):
    def test_keyword_stuffed_but_mismatched_project_stays_backup_and_low_fit(self) -> None:
        fit = _fit_payload(
            [
                _repo_case(
                    repo_url=REPO_URL,
                    project_purpose="README 出现 Agent/RAG/Python，但项目主体是静态文档模板。",
                    domain="documentation_template",
                    evidence_strength="medium",
                    role_fit_score=28,
                    resume_gap_coverage_score=25,
                    interview_story_score=22,
                    time_feasibility_score=70,
                    overall_fit_score=31,
                    decision="backup",
                    rationale="关键词堆砌不能证明它适合 Agent 开发 JD，只能作为备选素材。",
                    risk_flags=["semantic_mismatch", "keyword_stuffing"],
                )
            ]
        )
        ranking = _ranking_payload(
            repo_url=REPO_URL,
            score=31,
            rationale="关键词堆砌不能证明它适合 Agent 开发 JD，只能作为备选素材。",
            risk="semantic_mismatch",
        )

        outputs = _run_project(fit, ranking)

        evaluation = outputs["project_fit_evaluations.json"][0]
        self.assertEqual(evaluation["decision"], "backup")
        self.assertLessEqual(evaluation["overall_fit_score"], 40)
        self.assertIn("关键词堆砌", outputs["ranking.json"]["candidates"][0]["rationale"])

    def test_weak_evidence_drops_strength_and_overall_fit(self) -> None:
        fit = _fit_payload(
            [
                _repo_case(
                    repo_url=REPO_URL,
                    project_purpose="仓库描述很短，README/commit 只能证明存在 Python 项目。",
                    domain="agent_rag",
                    evidence_strength="weak",
                    role_fit_score=45,
                    resume_gap_coverage_score=42,
                    interview_story_score=30,
                    time_feasibility_score=65,
                    overall_fit_score=38,
                    decision="backup",
                    rationale="证据弱，不能把模型常识补成真实能力。",
                    evidence_gaps=["README 没有清楚说明 Agent workflow", "近期 commit 与核心能力无关"],
                    risk_flags=["weak_evidence"],
                )
            ]
        )
        ranking = _ranking_payload(
            repo_url=REPO_URL,
            score=38,
            rationale="证据弱，不能把模型常识补成真实能力。",
            risk="weak_evidence",
        )

        outputs = _run_project(fit, ranking)

        profile = outputs["repository_profiles.json"][0]
        evaluation = outputs["project_fit_evaluations.json"][0]
        self.assertEqual(profile["evidence_strength"], "weak")
        self.assertTrue(profile["evidence_gaps"])
        self.assertLess(evaluation["overall_fit_score"], 50)

    def test_oversized_project_remains_backup_while_feasible_project_is_main(self) -> None:
        fit = _fit_payload(
            [
                _repo_case(
                    repo_url=REPO_URL,
                    project_purpose="小型 Agent workflow 框架，可在 7 天内做 smoke-test。",
                    domain="agent_rag",
                    evidence_strength="strong",
                    role_fit_score=88,
                    resume_gap_coverage_score=82,
                    interview_story_score=86,
                    time_feasibility_score=84,
                    overall_fit_score=86,
                    decision="recommend",
                    rationale="证据和 7 天时间预算匹配，适合作为主项目。",
                ),
                _repo_case(
                    repo_url=BACKUP_REPO_URL,
                    project_purpose="大型 LLM 数据框架，适合学习 RAG，但改造范围偏大。",
                    domain="rag_framework",
                    evidence_strength="strong",
                    role_fit_score=82,
                    resume_gap_coverage_score=78,
                    interview_story_score=74,
                    time_feasibility_score=35,
                    overall_fit_score=61,
                    decision="backup",
                    rationale="语义匹配但超出 7 天时间预算，只能作为备选。",
                    risk_flags=["overscope", "time_budget_risk"],
                ),
            ]
        )
        ranking = _ranking_payload(
            repo_url=REPO_URL,
            score=86,
            rationale="证据和 7 天时间预算匹配，适合作为主项目。",
            risk="需要控制 scope",
            candidates=[
                _ranking_candidate(
                    repo_url=REPO_URL,
                    name="langgraph",
                    score=86,
                    rationale="证据和 7 天时间预算匹配，适合作为主项目。",
                    risk="需要控制 scope",
                ),
                _ranking_candidate(
                    repo_url=BACKUP_REPO_URL,
                    name="llama_index",
                    score=61,
                    rationale="语义匹配但超出 7 天时间预算，只能作为备选。",
                    risk="time_budget_risk",
                ),
            ],
        )

        outputs = _run_project(fit, ranking, evidence=_two_repo_evidence())

        evaluations = {
            item["repo_url"]: item for item in outputs["project_fit_evaluations.json"]
        }
        self.assertEqual(outputs["ranking.json"]["main_project"], "langgraph")
        self.assertEqual(evaluations[BACKUP_REPO_URL]["decision"], "backup")
        self.assertLess(evaluations[BACKUP_REPO_URL]["time_feasibility_score"], 50)

    def test_resume_value_and_interview_story_scores_stay_separate_for_frontend(self) -> None:
        fit = _fit_payload(
            [
                _repo_case(
                    repo_url=REPO_URL,
                    project_purpose="能补简历中的工程闭环，但面试故事需要额外业务场景。",
                    domain="agent_rag",
                    evidence_strength="strong",
                    role_fit_score=76,
                    resume_gap_coverage_score=90,
                    interview_story_score=42,
                    time_feasibility_score=78,
                    overall_fit_score=66,
                    decision="backup",
                    rationale="简历补强价值高，但面试表达价值偏弱，需要额外补业务场景。",
                    risk_flags=["interview_story_weak"],
                )
            ]
        )
        ranking = _ranking_payload(
            repo_url=REPO_URL,
            score=66,
            rationale="简历补强价值高，但面试表达价值偏弱，需要额外补业务场景。",
            risk="interview_story_weak",
        )

        outputs = _run_project(fit, ranking)

        evaluation = outputs["project_fit_evaluations.json"][0]
        self.assertGreaterEqual(evaluation["resume_gap_coverage_score"], 85)
        self.assertLessEqual(evaluation["interview_story_score"], 45)
        self.assertIn("面试表达价值偏弱", outputs["ranking.json"]["candidates"][0]["rationale"])

    def test_ranking_rejects_candidate_marked_reject_by_fit_evaluator(self) -> None:
        fit = _fit_payload(
            [
                _repo_case(
                    repo_url=REPO_URL,
                    project_purpose="项目用途与 JD 不匹配。",
                    domain="unrelated",
                    evidence_strength="weak",
                    role_fit_score=12,
                    resume_gap_coverage_score=10,
                    interview_story_score=8,
                    time_feasibility_score=60,
                    overall_fit_score=18,
                    decision="reject",
                    rationale="Fit Evaluator 已判定不适合作为该岗位项目。",
                    risk_flags=["reject"],
                )
            ]
        )
        ranking = _ranking_payload(
            repo_url=REPO_URL,
            score=18,
            rationale="Fit Evaluator 已判定不适合作为该岗位项目。",
            risk="reject",
        )

        with self.assertRaises(CareerAgentLLMError) as ctx:
            _run_project(fit, ranking)

        self.assertIn("reject", str(ctx.exception))

    def test_ranking_filters_reject_candidate_when_valid_candidate_remains(self) -> None:
        fit = _fit_payload(
            [
                _repo_case(
                    repo_url=REPO_URL,
                    project_purpose="小型 Agent workflow 框架，可在 7 天内做 smoke-test。",
                    domain="agent_rag",
                    evidence_strength="strong",
                    role_fit_score=88,
                    resume_gap_coverage_score=82,
                    interview_story_score=86,
                    time_feasibility_score=84,
                    overall_fit_score=86,
                    decision="recommend",
                    rationale="证据和 7 天时间预算匹配，适合作为主项目。",
                ),
                _repo_case(
                    repo_url=BACKUP_REPO_URL,
                    project_purpose="项目用途与 JD 不匹配。",
                    domain="unrelated",
                    evidence_strength="weak",
                    role_fit_score=12,
                    resume_gap_coverage_score=10,
                    interview_story_score=8,
                    time_feasibility_score=60,
                    overall_fit_score=18,
                    decision="reject",
                    rationale="Fit Evaluator 已判定不适合作为该岗位项目。",
                    risk_flags=["reject"],
                ),
            ]
        )
        ranking = _ranking_payload(
            repo_url=BACKUP_REPO_URL,
            score=18,
            rationale="Fit Evaluator 已判定不适合作为该岗位项目。",
            risk="reject",
            candidates=[
                _ranking_candidate(
                    repo_url=BACKUP_REPO_URL,
                    name="llama_index",
                    score=18,
                    rationale="Fit Evaluator 已判定不适合作为该岗位项目。",
                    risk="reject",
                ),
                _ranking_candidate(
                    repo_url=REPO_URL,
                    name="langgraph",
                    score=86,
                    rationale="证据和 7 天时间预算匹配，适合作为主项目。",
                    risk="需要控制 scope",
                ),
            ],
        )

        outputs = _run_project(fit, ranking, evidence=_two_repo_evidence())

        ranking_output = outputs["ranking.json"]
        self.assertEqual(ranking_output["main_project"], "langgraph")
        self.assertEqual(len(ranking_output["candidates"]), 1)
        self.assertEqual(ranking_output["candidates"][0]["repo_url"], REPO_URL)


def _run_project(
    fit_payload: dict[str, Any],
    ranking_payload: dict[str, Any],
    *,
    evidence: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    config = LLMConfig.from_values(provider="qwen", api_key="test-key")
    project_evidence = evidence or _github_project_evidence()

    def fake_generate(prompt: str, system: str | None = None) -> str:
        del system
        payload = json.loads(prompt)
        if payload["task"] == "project_query_planner":
            return _agent_project_query_plan_response()
        if payload["task"] == "project_repository_fit_evaluator":
            return json.dumps(fit_payload, ensure_ascii=False)
        return json.dumps(ranking_payload, ensure_ascii=False)

    with (
        patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
        patch("career_agent.github_search.enrich_github_repositories", return_value=project_evidence),
        patch("career_agent.llm_tasks.LLMClient.generate", side_effect=fake_generate),
    ):
        return build_project_outputs(
            CareerInputs(
                jd="需要能围绕 Agent/RAG 项目讲清工程实现、测试和风险。",
                resume_text="Python FastAPI 项目，缺少完整 Agent/RAG 项目证据。",
                target_role="Agent开发实习生",
                time_budget="7天",
                run_depth="smoke-test",
                taste="Python, LangGraph, RAG, 工程闭环",
                llm_config=config,
            )
        )


def _repo_case(
    *,
    repo_url: str,
    project_purpose: str,
    domain: str,
    evidence_strength: str,
    role_fit_score: int,
    resume_gap_coverage_score: int,
    interview_story_score: int,
    time_feasibility_score: int,
    overall_fit_score: int,
    decision: str,
    rationale: str,
    evidence_gaps: list[str] | None = None,
    risk_flags: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "profile": {
            "repo_url": repo_url,
            "project_purpose": project_purpose,
            "domain": domain,
            "core_capabilities": ["Python", "workflow"],
            "implementation_surface": "裁剪为 7 天 smoke-test。",
            "evidence_strength": evidence_strength,
            "evidence_refs": _evidence_refs(repo_url),
            "evidence_gaps": evidence_gaps or [],
            "prompt_injection_risk": "",
        },
        "evaluation": {
            "repo_url": repo_url,
            "role_fit_score": role_fit_score,
            "resume_gap_coverage_score": resume_gap_coverage_score,
            "interview_story_score": interview_story_score,
            "time_feasibility_score": time_feasibility_score,
            "overall_fit_score": overall_fit_score,
            "recommended_modification": "按 7 天预算裁剪一个可运行 demo。",
            "resume_positioning": "保守包装为基于真实 evidence 的项目改造。",
            "interview_talk_track": "讲清架构、取舍、测试和风险。",
            "risk_flags": risk_flags or [],
            "decision": decision,
            "rationale": rationale,
        },
    }


def _fit_payload(cases: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "repository_profiles": [case["profile"] for case in cases],
        "fit_evaluations": [case["evaluation"] for case in cases],
    }


def _ranking_payload(
    *,
    repo_url: str,
    score: int,
    rationale: str,
    risk: str,
    candidates: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "candidate_projects_markdown": "# GitHub 项目推荐\n\n基于 Repository Fit Evaluator 输出排序。",
        "ranking": {
            "main_project": "langgraph",
            "candidates": candidates
            or [
                _ranking_candidate(
                    repo_url=repo_url,
                    name="langgraph",
                    score=score,
                    rationale=rationale,
                    risk=risk,
                )
            ],
        },
        "resume_project_bullets_markdown": "- 基于真实 GitHub evidence 做项目改造。",
        "project_interview_qa_markdown": "# 项目 Q&A\n\n## Q1\n讲清证据、取舍和风险。",
    }


def _ranking_candidate(
    *,
    repo_url: str,
    name: str,
    score: int,
    rationale: str,
    risk: str,
) -> dict[str, Any]:
    return {
        "name": name,
        "repo_url": repo_url,
        "score": score,
        "time_budget_modifiability_score": score,
        "evidence_summary": "来自 GitHub evidence pool。",
        "recommended_modification": "按 7 天预算裁剪一个可运行 demo。",
        "rationale": rationale,
        "risk": risk,
    }


def _evidence_refs(repo_url: str) -> list[str]:
    refs = [f"repo:{repo_url}", f"readme:{repo_url}"]
    if repo_url == REPO_URL:
        refs.extend([f"commit:{repo_url}:abc123", f"topic:{repo_url}:agents"])
    if repo_url == BACKUP_REPO_URL:
        refs.extend([f"commit:{repo_url}:def456", f"topic:{repo_url}:rag"])
    return refs


def _two_repo_evidence() -> list[dict[str, Any]]:
    evidence = copy.deepcopy(_github_project_evidence())
    second = copy.deepcopy(evidence[0])
    second["repo"] = _github_repos()[1].to_dict()
    second["readme_url"] = "https://github.com/run-llama/llama_index/blob/main/README.md"
    second["readme_excerpt"] = "README: LlamaIndex is a data framework for RAG applications."
    second["recent_commits"] = [
        {
            "sha": "def456",
            "message": "Improve RAG query engine examples",
            "date": "2026-05-21T00:00:00Z",
            "html_url": "https://github.com/run-llama/llama_index/commit/def456",
        }
    ]
    return [evidence[0], second]


if __name__ == "__main__":
    unittest.main()
