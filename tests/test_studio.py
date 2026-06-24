from __future__ import annotations

import json
import os
import unittest
from unittest.mock import patch

from career_agent.github_search import GitHubRepo
from career_agent.studio import (
    interview_prep_graph,
    profile_targeting_graph,
    project_node,
    project_research_graph,
)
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


class StudioTests(unittest.TestCase):
    def test_studio_project_passes_github_search_options(self) -> None:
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
            patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-key"}, clear=False),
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
            result = project_node(
                {"jd": "Python Agent LangGraph Tool Use Memory"},
                {
                    "configurable": {
                        "llm_provider": "deepseek",
                        "target_role": "Agent开发实习生",
                        "time_budget": "10天",
                        "taste": "Python, LangGraph, Tool Use, Memory",
                        "github_token": "ghp_test",
                        "github_max_results": 2,
                        "github_enrich_max_repos": 1,
                        "github_search_timeout": 3.0,
                    }
                },
            )

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["data"]["main_project"], "langgraph")

    def test_project_research_graph_exposes_project_workflow_steps(self) -> None:
        def fake_generate(prompt: str, system: str | None = None) -> str:
            del system
            payload = json.loads(prompt)
            if payload["task"] == "project_query_planner":
                return _project_query_plan_response()
            if payload["task"] == "project_repository_fit_evaluator":
                return _project_repository_fit_response()
            return _project_response()

        with (
            patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-key"}, clear=False),
            patch(
                "career_agent.github_search.search_github_repositories",
                return_value=_github_repos(),
            ),
            patch(
                "career_agent.github_search.enrich_github_repositories",
                return_value=_github_project_evidence(),
            ),
            patch("career_agent.llm_tasks.LLMClient.generate", side_effect=fake_generate),
        ):
            result = project_research_graph.invoke(
                {"jd": "需要熟悉 Python、OpenCV、视觉检测与模型推理部署"},
                context={
                    "llm_provider": "deepseek",
                    "target_role": "计算机视觉算法实习生",
                    "taste": "Python, LangGraph, Tool Use",
                    "github_max_results": 2,
                    "github_enrich_max_repos": 1,
                },
            )

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["data"]["main_project"], "langgraph")
        self.assertEqual(
            result["data"]["workflow_steps"],
            [
                "plan_search",
                "search_github",
                "enrich_evidence",
                "profile_repositories",
                "evaluate_fit",
                "rank_projects",
            ],
        )
        self.assertEqual(result["data"]["repository_profile_count"], 1)
        self.assertEqual(result["data"]["project_fit_evaluation_count"], 1)
        self.assertEqual(
            result["data"]["github_search_queries"][:2],
            [
                "computer vision internship project language:Python",
                "opencv defect detection language:Python",
            ],
        )

    def test_profile_targeting_graph_exposes_profile_workflow_steps(self) -> None:
        with (
            patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-key"}, clear=False),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                side_effect=[_profile_response(), _profile_response(), _profile_response()],
            ),
        ):
            result = profile_targeting_graph.invoke(
                {"resume_text": "Python FastAPI LangGraph Agent demo pytest"},
                context={
                    "llm_provider": "deepseek",
                    "target_role": "Agent开发实习生",
                    "company_scope": "中国互联网/AI",
                },
            )

        self.assertEqual(result["status"], "success")
        self.assertEqual(
            result["data"]["workflow_steps"],
            [
                "job_readiness_plan",
                "resume_experience_rewrite",
                "resume_project_analysis",
            ],
        )
        self.assertEqual(
            result["data"]["job_readiness_plan"]["ready_to_apply"],
            "conditional",
        )
        self.assertIn("resume_experience_rewrite", result["data"])
        self.assertIn("resume_project_analysis", result["data"])

    def test_interview_prep_graph_exposes_interview_workflow_steps(self) -> None:
        with (
            patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-key"}, clear=False),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                return_value=_interview_response(3),
            ),
        ):
            result = interview_prep_graph.invoke(
                {"topic": "Memory 与 Tool Use"},
                context={
                    "llm_provider": "deepseek",
                    "target_role": "Agent开发实习生",
                    "question_count": 3,
                },
            )

        self.assertEqual(result["status"], "success")
        self.assertEqual(
            result["data"]["workflow_steps"],
            ["generate_interview", "validate_interview", "render_interview"],
        )
        self.assertEqual(result["data"]["question_count"], 3)
        self.assertEqual(len(result["data"]["questions"]), 3)

    def test_studio_graph_reports_missing_llm(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            project = project_research_graph.invoke({"jd": "Python Agent LangGraph"})
        self.assertEqual(project["status"], "failed")
        self.assertIn("report", project)
        self.assertIn("DASHSCOPE_API_KEY", project["report"])
        self.assertIn("error", project)
        self.assertIn("error", project["data"])


if __name__ == "__main__":
    unittest.main()
