from __future__ import annotations

import json
import os
import sys
import unittest
from unittest.mock import patch

import career_agent.github_search as github_search
import career_agent.llm_tasks as llm_tasks
from career_agent.engine import (
    CareerAgentLLMError,
    CareerInputs,
    build_interview_outputs,
    build_profile_outputs,
    build_project_outputs,
    evaluate_project_repository_fit,
)
from career_agent.llm import LLMConfig, LLMUnavailable
from tests.fixtures import (
    _agent_project_query_plan_response,
    _github_project_evidence,
    _github_repos,
    _interview_response,
    _interview_response_with_concept_sections,
    _malformed_project_response,
    _profile_response,
    _project_query_plan_response,
    _project_repository_fit_response,
    _project_repository_fit_response_with_evidence_ref,
    _project_repository_fit_response_with_repo_url,
    _project_response,
    _project_response_with_repo_url,
    _project_response_with_repos,
)


class _FakeRedisClient:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.keys: list[str] = []

    def ping(self) -> bool:
        return True

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def setex(self, key: str, ttl: int, value: str) -> None:
        del ttl
        self.keys.append(key)
        self.values[key] = value


class _FakeRedisModule:
    class Redis:
        client = _FakeRedisClient()

        @classmethod
        def from_url(cls, url: str, decode_responses: bool = True) -> _FakeRedisClient:
            del url, decode_responses
            return cls.client


def _project_workflow_response(
    prompt: str,
    system: str | None = None,
    *,
    final_response: str | None = None,
    fit_response: str | None = None,
) -> str:
    del system
    payload = json.loads(prompt)
    task = payload["task"]
    if task == "project_query_planner":
        return _agent_project_query_plan_response()
    if task == "project_repository_fit_evaluator":
        return fit_response or _project_repository_fit_response()
    return final_response or _project_response()


class EngineTests(unittest.TestCase):

    def test_github_search_uses_redis_cache_without_raw_query_key(self) -> None:
        fake_module = _FakeRedisModule()
        fake_module.Redis.client = _FakeRedisClient()
        calls = 0

        def fake_request_search(
            query: str,
            max_results: int,
            token: str | None,
            timeout: float,
        ) -> dict[str, object]:
            nonlocal calls
            del query, max_results, token, timeout
            calls += 1
            return {
                "items": [
                    {
                        "name": "demo",
                        "full_name": "example/demo",
                        "html_url": "https://github.com/example/demo",
                        "description": "demo",
                        "language": "Python",
                        "stargazers_count": 1,
                        "forks_count": 0,
                        "updated_at": "2026-01-01T00:00:00Z",
                        "topics": ["agent"],
                    }
                ]
            }

        with patch.dict(os.environ, {"CAREER_COPILOT_ENABLE_GITHUB_CACHE": "true"}), patch.dict(
            sys.modules,
            {"redis": fake_module},
        ), patch.object(github_search, "_request_search", side_effect=fake_request_search):
            first = github_search.search_github_repositories(["敏感 query sentinel-cache"], max_results=1)
            second = github_search.search_github_repositories(["敏感 query sentinel-cache"], max_results=1)

        self.assertEqual(calls, 1)
        self.assertEqual(first, second)
        self.assertTrue(fake_module.Redis.client.keys)
        self.assertNotIn("sentinel-cache", " ".join(fake_module.Redis.client.keys))

    def test_github_evidence_uses_redis_cache(self) -> None:
        fake_module = _FakeRedisModule()
        fake_module.Redis.client = _FakeRedisClient()
        calls = 0

        def fake_repo_json(url: str, token: str | None, timeout: float):
            nonlocal calls
            del token, timeout
            calls += 1
            if url.endswith("/readme"):
                return {
                    "html_url": "https://github.com/example/demo/readme",
                    "content": "README",
                    "encoding": "utf-8",
                }
            return [
                {
                    "sha": "abc123",
                    "commit": {
                        "message": "Initial",
                        "author": {"date": "2026-01-01T00:00:00Z"},
                    },
                    "html_url": "https://github.com/example/demo/commit/abc123",
                }
            ]

        repo = github_search.GitHubRepo(
            name="demo",
            full_name="example/demo",
            html_url="https://github.com/example/demo",
            description="demo",
            language="Python",
            stars=1,
            forks=0,
            updated_at="2026-01-01T00:00:00Z",
            topics=["agent"],
        )
        with patch.dict(os.environ, {"CAREER_COPILOT_ENABLE_GITHUB_CACHE": "true"}), patch.dict(
            sys.modules,
            {"redis": fake_module},
        ), patch.object(github_search, "_request_repo_json", side_effect=fake_repo_json):
            first = github_search.enrich_github_repositories([repo], time_budget="4 天")
            second = github_search.enrich_github_repositories([repo], time_budget="4 天")

        self.assertEqual(calls, 2)
        self.assertEqual(first, second)

    def test_project_requires_llm_configuration(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            config = LLMConfig.from_values(provider="openai")
            with self.assertRaises(CareerAgentLLMError) as ctx:
                build_project_outputs(
                    CareerInputs(
                        jd="熟练 Python LangGraph Agent Tool Use Memory",
                        llm_config=config,
                    )
                )
        message = str(ctx.exception)
        self.assertIn("OPENAI_API_KEY", message)
        self.assertIn("离线规则评分", message)

    def test_project_outputs_use_llm_response(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        with (
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=_github_project_evidence()),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                side_effect=_project_workflow_response,
            ),
        ):
            outputs = build_project_outputs(
                CareerInputs(
                    jd="熟练 Python LangGraph Agent Tool Use Memory",
                    target_role="Agent平台开发实习生",
                    time_budget="7天",
                    run_depth="local-full-run",
                    taste="Python, LangGraph, Memory, 不想多卡训练",
                    llm_config=config,
                )
            )
        self.assertIn("LLM 项目推荐", outputs["candidate_projects.md"])
        self.assertEqual(outputs["ranking.json"]["main_project"], "langgraph")
        self.assertIn("LangGraph", outputs["resume_project_bullets.md"])

    def test_project_discovers_github_repos_before_llm_ranking(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        repos = _github_repos()
        captured_payloads: dict[str, dict[str, object]] = {}

        def fake_generate(prompt: str, system: str | None = None) -> str:
            del system
            payload = json.loads(prompt)
            captured_payloads[payload["task"]] = payload
            return _project_workflow_response(
                prompt,
                final_response=_project_response_with_repos(repos),
            )

        with (
            patch("career_agent.github_search.search_github_repositories", return_value=repos) as search,
            patch("career_agent.github_search.enrich_github_repositories", return_value=_github_project_evidence()),
            patch("career_agent.llm_tasks.LLMClient.generate", side_effect=fake_generate),
        ):
            outputs = build_project_outputs(
                CareerInputs(
                    jd="熟练 Python LangGraph Agent Tool Use Memory",
                    target_role="Agent开发实习生",
                    taste="Python, LangGraph, Tool Use, Memory",
                    llm_config=config,
                )
            )

        search.assert_called_once()
        self.assertEqual(outputs["github_search_queries"][0], "langgraph agent language:Python")
        self.assertEqual(
            [repo["html_url"] for repo in outputs["github_search_results.json"]],
            [repo.html_url for repo in repos],
        )
        self.assertEqual(
            captured_payloads["project_research"]["github_search_results"][0]["html_url"],
            "https://github.com/langchain-ai/langgraph",
        )
        self.assertEqual(
            outputs["ranking.json"]["candidates"][0]["repo_url"],
            "https://github.com/langchain-ai/langgraph",
        )

    def test_project_merges_llm_planned_queries_with_static_queries_before_search(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        repos = _github_repos()
        planner_payload: dict[str, object] = {}

        def fake_generate(prompt: str, system: str | None = None) -> str:
            del system
            payload = json.loads(prompt)
            if payload["task"] == "project_query_planner":
                planner_payload.update(payload)
                return _project_query_plan_response()
            return _project_workflow_response(
                prompt,
                final_response=_project_response_with_repos(repos),
            )

        with (
            patch("career_agent.github_search.search_github_repositories", return_value=repos) as search,
            patch("career_agent.github_search.enrich_github_repositories", return_value=_github_project_evidence()),
            patch("career_agent.llm_tasks.LLMClient.generate", side_effect=fake_generate),
        ):
            outputs = build_project_outputs(
                CareerInputs(
                    jd="需要熟悉 Python、OpenCV、视觉检测与模型推理部署",
                    target_role="计算机视觉算法实习生",
                    taste="Python, LangGraph, Tool Use",
                    llm_config=config,
                )
            )

        search_queries = search.call_args.args[0]
        self.assertEqual(
            search_queries,
            [
                "computer vision internship project language:Python",
                "opencv defect detection language:Python",
                "langgraph agent language:Python",
                "tool calling agent language:Python",
            ],
        )
        self.assertEqual(outputs["github_search_queries"], search_queries)
        self.assertEqual(planner_payload["target_role"], "计算机视觉算法实习生")
        self.assertIn("search_queries", planner_payload["required_schema"])
        self.assertEqual(outputs["github_query_plan"]["domain"], "computer_vision")

    def test_project_enriches_github_repos_before_llm_ranking(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        repos = _github_repos()
        evidence = _github_project_evidence()
        captured_payloads: dict[str, dict[str, object]] = {}

        def fake_generate(prompt: str, system: str | None = None) -> str:
            del system
            payload = json.loads(prompt)
            captured_payloads[payload["task"]] = payload
            return _project_workflow_response(prompt)

        with (
            patch("career_agent.github_search.search_github_repositories", return_value=repos),
            patch("career_agent.github_search.enrich_github_repositories", return_value=evidence) as enrich,
            patch("career_agent.llm_tasks.LLMClient.generate", side_effect=fake_generate),
        ):
            outputs = build_project_outputs(
                CareerInputs(
                    jd="熟练 Python LangGraph Agent Tool Use Memory",
                    target_role="Agent开发实习生",
                    time_budget="10天",
                    taste="Python, LangGraph, Tool Use, Memory",
                    github_enrich_max_repos=1,
                    llm_config=config,
                )
            )

        enrich.assert_called_once_with(
            [repos[0]],
            token=None,
            timeout=20.0,
            time_budget="10天",
        )
        self.assertEqual(
            outputs["github_project_evidence.json"][0]["repo"]["html_url"],
            "https://github.com/langchain-ai/langgraph",
        )
        fit_payload = captured_payloads["project_repository_fit_evaluator"]
        self.assertIn("time_budget_modifiability", fit_payload["github_project_evidence"][0])
        self.assertIn("README", fit_payload["github_project_evidence"][0]["readme_excerpt"])
        self.assertTrue(
            any(
                "所有面向用户展示的自然语言字段必须使用中文" in str(requirement)
                for requirement in fit_payload["hard_requirements"]
            )
        )
        self.assertEqual(
            fit_payload["required_schema"]["repository_profiles"][0]["project_purpose"],
            "中文说明仓库真实用途，必须基于 README/description/commit 证据",
        )
        self.assertEqual(
            fit_payload["required_schema"]["fit_evaluations"][0]["rationale"],
            "中文理由，必须同时引用仓库证据和用户输入",
        )
        self.assertEqual(outputs["repository_profiles.json"][0]["evidence_strength"], "strong")
        self.assertEqual(outputs["project_fit_evaluations.json"][0]["decision"], "recommend")

    def test_project_fit_evaluation_repairs_missing_rationale(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        response = json.loads(_project_repository_fit_response())
        del response["fit_evaluations"][0]["rationale"]

        with patch(
            "career_agent.llm_tasks.LLMClient.generate",
            return_value=json.dumps(response, ensure_ascii=False),
        ):
            result = evaluate_project_repository_fit(
                CareerInputs(
                    jd="熟练 Python LangGraph Agent Tool Use Memory",
                    target_role="Agent开发实习生",
                    time_budget="10天",
                    taste="Python, LangGraph, Tool Use, Memory",
                    llm_config=config,
                ),
                taste={"taste_text": "Python, LangGraph, Tool Use, Memory"},
                github_query_plan={},
                github_search_queries=["langgraph agent language:Python"],
                github_project_evidence=_github_project_evidence(),
            )

        evaluation = result["project_fit_evaluations.json"][0]
        self.assertIn("Agent开发实习生", evaluation["rationale"])
        self.assertIn("https://github.com/langchain-ai/langgraph", evaluation["rationale"])

    def test_interview_mock_mode_payload_uses_resume_context_not_topic(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        captured_payload: dict[str, object] = {}

        def fake_generate(prompt: str, system: str | None = None) -> str:
            del system
            payload = json.loads(prompt)
            captured_payload.update(payload)
            return _interview_response_with_concept_sections(1)

        with patch("career_agent.llm_tasks.LLMClient.generate", side_effect=fake_generate):
            build_interview_outputs(
                CareerInputs(
                    jd=(
                        "目标岗位：Agent开发实习生\n\n"
                        "候选人简历：\n候选人做过 FastAPI + LangGraph 项目"
                    ),
                    topic="__career_copilot_mock_interview__",
                    target_role="Agent开发实习生",
                    questions=1,
                    llm_config=config,
                )
            )

        self.assertEqual(captured_payload["mode"], "mock_interview")
        self.assertIsNone(captured_payload["topic"])
        self.assertEqual(captured_payload["knowledge_points"], [])
        self.assertIn("候选人做过 FastAPI + LangGraph 项目", captured_payload["jd"])
        self.assertTrue(
            any(
                "当前模式是模拟面试，不是知识点问答" in str(requirement)
                for requirement in captured_payload["stage_one_requirements"]
            )
        )

    def test_project_rejects_repos_not_returned_by_github_search(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        with (
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=_github_project_evidence()),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                side_effect=lambda prompt, system=None: _project_workflow_response(
                    prompt,
                    system,
                    final_response=_project_response_with_repo_url(
                        "https://github.com/example/fabricated"
                    ),
                ),
            ),
        ):
            with self.assertRaises(CareerAgentLLMError) as ctx:
                build_project_outputs(
                    CareerInputs(
                        jd="熟练 Python LangGraph Agent Tool Use Memory",
                        target_role="Agent开发实习生",
                        taste="Python, LangGraph, Tool Use, Memory",
                        llm_config=config,
                    )
                )

        self.assertIn("不在 GitHub 搜索结果/证据池中", str(ctx.exception))

    def test_project_rejects_repository_fit_urls_outside_evidence(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        with (
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=_github_project_evidence()),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                side_effect=lambda prompt, system=None: _project_workflow_response(
                    prompt,
                    system,
                    fit_response=_project_repository_fit_response_with_repo_url(
                        "https://github.com/example/fabricated"
                    ),
                ),
            ),
        ):
            with self.assertRaises(CareerAgentLLMError) as ctx:
                build_project_outputs(
                    CareerInputs(
                        jd="熟练 Python LangGraph Agent Tool Use Memory",
                        target_role="Agent开发实习生",
                        taste="Python, LangGraph, Tool Use, Memory",
                        llm_config=config,
                    )
                )

        self.assertIn("project repository fit 输出 schema 校验失败", str(ctx.exception))

    def test_project_rejects_repository_profile_unknown_evidence_refs(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        with (
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=_github_project_evidence()),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                side_effect=lambda prompt, system=None: _project_workflow_response(
                    prompt,
                    system,
                    fit_response=_project_repository_fit_response_with_evidence_ref(
                        "commit:https://github.com/langchain-ai/langgraph:missing"
                    ),
                ),
            ),
        ):
            with self.assertRaises(CareerAgentLLMError) as ctx:
                build_project_outputs(
                    CareerInputs(
                        jd="熟练 Python LangGraph Agent Tool Use Memory",
                        target_role="Agent开发实习生",
                        taste="Python, LangGraph, Tool Use, Memory",
                        llm_config=config,
                    )
                )

        self.assertIn("引用了不存在的 GitHub evidence", str(ctx.exception))

    def test_project_normalizes_repository_profile_readme_url_evidence_refs(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        response = json.loads(_project_repository_fit_response())
        response["repository_profiles"][0]["evidence_refs"] = [
            "readme:https://github.com/langchain-ai/langgraph/blob/main/README.md"
        ]

        with (
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=_github_project_evidence()),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                side_effect=lambda prompt, system=None: _project_workflow_response(
                    prompt,
                    system,
                    fit_response=json.dumps(response, ensure_ascii=False),
                ),
            ),
        ):
            outputs = build_project_outputs(
                CareerInputs(
                    jd="熟练 Python LangGraph Agent Tool Use Memory",
                    target_role="Agent开发实习生",
                    taste="Python, LangGraph, Tool Use, Memory",
                    llm_config=config,
                )
            )

        self.assertEqual(
            outputs["repository_profiles.json"][0]["evidence_refs"],
            ["readme:https://github.com/langchain-ai/langgraph"],
        )

    def test_project_normalizes_repository_profile_commit_sha_evidence_refs(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        response = json.loads(_project_repository_fit_response())
        response["repository_profiles"][0]["evidence_refs"] = [
            "commit:https://github.com/langchain-ai/langgraph:abc1230000000000000000000000000000000000"
        ]

        with (
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=_github_project_evidence()),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                side_effect=lambda prompt, system=None: _project_workflow_response(
                    prompt,
                    system,
                    fit_response=json.dumps(response, ensure_ascii=False),
                ),
            ),
        ):
            outputs = build_project_outputs(
                CareerInputs(
                    jd="熟练 Python LangGraph Agent Tool Use Memory",
                    target_role="Agent开发实习生",
                    taste="Python, LangGraph, Tool Use, Memory",
                    llm_config=config,
                )
            )

        self.assertEqual(
            outputs["repository_profiles.json"][0]["evidence_refs"],
            ["commit:https://github.com/langchain-ai/langgraph:abc123"],
        )

    def test_project_normalizes_repository_profile_commit_url_evidence_refs(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        response = json.loads(_project_repository_fit_response())
        response["repository_profiles"][0]["evidence_refs"] = [
            "commit:https://github.com/langchain-ai/langgraph/commit/abc1230000000000000000000000000000000000"
        ]

        with (
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=_github_project_evidence()),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                side_effect=lambda prompt, system=None: _project_workflow_response(
                    prompt,
                    system,
                    fit_response=json.dumps(response, ensure_ascii=False),
                ),
            ),
        ):
            outputs = build_project_outputs(
                CareerInputs(
                    jd="熟练 Python LangGraph Agent Tool Use Memory",
                    target_role="Agent开发实习生",
                    taste="Python, LangGraph, Tool Use, Memory",
                    llm_config=config,
                )
            )

        self.assertEqual(
            outputs["repository_profiles.json"][0]["evidence_refs"],
            ["commit:https://github.com/langchain-ai/langgraph:abc123"],
        )

    def test_project_normalizes_repository_profile_topic_case_evidence_refs(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        response = json.loads(_project_repository_fit_response())
        response["repository_profiles"][0]["evidence_refs"] = [
            "topic:https://github.com/langchain-ai/langgraph:reAct"
        ]
        evidence = _github_project_evidence()
        evidence[0]["repo"]["topics"] = ["react", "langgraph"]

        with (
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=evidence),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                side_effect=lambda prompt, system=None: _project_workflow_response(
                    prompt,
                    system,
                    fit_response=json.dumps(response, ensure_ascii=False),
                ),
            ),
        ):
            outputs = build_project_outputs(
                CareerInputs(
                    jd="熟练 Python LangGraph Agent Tool Use Memory",
                    target_role="Agent开发实习生",
                    taste="Python, LangGraph, Tool Use, Memory",
                    llm_config=config,
                )
            )

        self.assertEqual(
            outputs["repository_profiles.json"][0]["evidence_refs"],
            ["topic:https://github.com/langchain-ai/langgraph:react"],
        )

    def test_project_normalizes_repository_profile_topic_unique_prefix_refs(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        response = json.loads(_project_repository_fit_response())
        response["repository_profiles"][0]["evidence_refs"] = [
            "topic:https://github.com/langchain-ai/langgraph:reac"
        ]
        evidence = _github_project_evidence()
        evidence[0]["repo"]["topics"] = ["react", "langgraph"]

        with (
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=evidence),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                side_effect=lambda prompt, system=None: _project_workflow_response(
                    prompt,
                    system,
                    fit_response=json.dumps(response, ensure_ascii=False),
                ),
            ),
        ):
            outputs = build_project_outputs(
                CareerInputs(
                    jd="熟练 Python LangGraph Agent Tool Use Memory",
                    target_role="Agent开发实习生",
                    taste="Python, LangGraph, Tool Use, Memory",
                    llm_config=config,
                )
            )

        self.assertEqual(
            outputs["repository_profiles.json"][0]["evidence_refs"],
            ["topic:https://github.com/langchain-ai/langgraph:react"],
        )

    def test_project_normalizes_repository_profile_topic_text_ref_to_readme(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        response = json.loads(_project_repository_fit_response())
        response["repository_profiles"][0]["evidence_refs"] = [
            "topic:https://github.com/langchain-ai/langgraph:ReAct"
        ]
        evidence = _github_project_evidence()
        evidence[0]["repo"]["topics"] = ["agents", "langgraph"]
        evidence[0]["readme_excerpt"] = (
            "README: LangGraph supports ReAct agents and tool calling."
        )

        with (
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=evidence),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                side_effect=lambda prompt, system=None: _project_workflow_response(
                    prompt,
                    system,
                    fit_response=json.dumps(response, ensure_ascii=False),
                ),
            ),
        ):
            outputs = build_project_outputs(
                CareerInputs(
                    jd="熟练 Python LangGraph Agent Tool Use Memory",
                    target_role="Agent开发实习生",
                    taste="Python, LangGraph, Tool Use, Memory",
                    llm_config=config,
                )
            )

        self.assertEqual(
            outputs["repository_profiles.json"][0]["evidence_refs"],
            ["readme:https://github.com/langchain-ai/langgraph"],
        )

    def test_project_rejects_repository_profile_topic_not_in_text_or_topics(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        response = json.loads(_project_repository_fit_response())
        response["repository_profiles"][0]["evidence_refs"] = [
            "topic:https://github.com/langchain-ai/langgraph:ReAct"
        ]
        evidence = _github_project_evidence()
        evidence[0]["repo"]["topics"] = ["agents", "langgraph"]
        evidence[0]["readme_excerpt"] = "README: LangGraph supports stateful workflows."
        evidence[0]["recent_commits"] = [
            {
                "sha": "abc123",
                "message": "Improve memory checkpoint examples",
                "date": "2026-05-20T00:00:00Z",
                "html_url": "https://github.com/langchain-ai/langgraph/commit/abc123",
            }
        ]

        with (
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=evidence),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                side_effect=lambda prompt, system=None: _project_workflow_response(
                    prompt,
                    system,
                    fit_response=json.dumps(response, ensure_ascii=False),
                ),
            ),
        ):
            with self.assertRaises(CareerAgentLLMError) as ctx:
                build_project_outputs(
                    CareerInputs(
                        jd="熟练 Python LangGraph Agent Tool Use Memory",
                        target_role="Agent开发实习生",
                        taste="Python, LangGraph, Tool Use, Memory",
                        llm_config=config,
                    )
                )

        self.assertIn("引用了不存在的 GitHub evidence", str(ctx.exception))

    def test_project_ranking_repairs_candidate_risk_list(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        response = json.loads(_project_response())
        response["ranking"]["candidates"][0]["risk"] = [
            "multi-agent complexity",
            "requires integration implementation",
        ]

        with (
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=_github_project_evidence()),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                side_effect=lambda prompt, system=None: _project_workflow_response(
                    prompt,
                    system,
                    final_response=json.dumps(response, ensure_ascii=False),
                ),
            ),
        ):
            outputs = build_project_outputs(
                CareerInputs(
                    jd="熟练 Python LangGraph Agent Tool Use Memory",
                    target_role="Agent开发实习生",
                    taste="Python, LangGraph, Tool Use, Memory",
                    llm_config=config,
                )
            )

        self.assertEqual(
            outputs["ranking.json"]["candidates"][0]["risk"],
            "multi-agent complexity；requires integration implementation",
        )

    def test_project_rejects_repository_profile_unknown_topic_evidence_refs(self) -> None:
        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        with (
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=_github_project_evidence()),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                side_effect=lambda prompt, system=None: _project_workflow_response(
                    prompt,
                    system,
                    fit_response=_project_repository_fit_response_with_evidence_ref(
                        "topic:https://github.com/langchain-ai/langgraph:not-present"
                    ),
                ),
            ),
        ):
            with self.assertRaises(CareerAgentLLMError) as ctx:
                build_project_outputs(
                    CareerInputs(
                        jd="熟练 Python LangGraph Agent Tool Use Memory",
                        target_role="Agent开发实习生",
                        taste="Python, LangGraph, Tool Use, Memory",
                        llm_config=config,
                    )
                )

        self.assertIn("引用了不存在的 GitHub evidence", str(ctx.exception))

    def test_project_prompt_includes_json_format_rules_for_markdown_fields(self) -> None:
        config = LLMConfig.from_values(provider="qwen", api_key="test-key")
        captured_payloads: dict[str, dict[str, object]] = {}

        def fake_generate(prompt: str, system: str | None = None) -> str:
            del system
            payload = json.loads(prompt)
            captured_payloads[payload["task"]] = payload
            return _project_workflow_response(prompt)

        with (
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=_github_project_evidence()),
            patch("career_agent.llm_tasks.LLMClient.generate", side_effect=fake_generate),
        ):
            build_project_outputs(
                CareerInputs(
                    jd="Python Agent LangGraph",
                    resume_text="Python FastAPI 项目",
                    llm_config=config,
                )
            )

        captured_payload = captured_payloads["project_research"]
        rules = "\n".join(captured_payload["json_format_rules"])
        self.assertIn("Markdown 字段必须是 JSON string", rules)
        self.assertIn("\\n", rules)
        self.assertIn("不要输出尾逗号", rules)
        untrusted_policy = "\n".join(captured_payload["untrusted_data_policy"])
        self.assertIn("JD", untrusted_policy)
        self.assertIn("简历", untrusted_policy)
        self.assertIn("README", untrusted_policy)
        self.assertEqual(
            captured_payload["github_search_results"][0]["html_url"],
            "https://github.com/langchain-ai/langgraph",
        )
        self.assertEqual(
            captured_payload["github_project_evidence"][0]["repo"]["html_url"],
            "https://github.com/langchain-ai/langgraph",
        )
        self.assertEqual(
            captured_payload["project_fit_evaluations"][0]["repo_url"],
            "https://github.com/langchain-ai/langgraph",
        )

    def test_project_markdown_outputs_remove_links_outside_evidence_allowlist(self) -> None:
        config = LLMConfig.from_values(provider="qwen", api_key="test-key")
        response = json.loads(_project_response())
        response["candidate_projects_markdown"] = (
            "# LLM 项目推荐\n\n"
            "允许链接 [langgraph](https://github.com/langchain-ai/langgraph)，"
            "拒绝链接 [attack](https://evil.example/phish)。"
        )

        with (
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=_github_project_evidence()),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                side_effect=lambda prompt, system=None: _project_workflow_response(
                    prompt,
                    system,
                    final_response=json.dumps(response, ensure_ascii=False),
                ),
            ),
        ):
            outputs = build_project_outputs(
                CareerInputs(
                    jd="Python Agent LangGraph",
                    resume_text="Python FastAPI 项目",
                    llm_config=config,
            )
        )

        self.assertIn("https://github.com/langchain-ai/langgraph", outputs["candidate_projects.md"])
        self.assertNotIn("https://evil.example/phish", outputs["candidate_projects.md"])

    def test_project_retries_once_when_llm_returns_invalid_json(self) -> None:
        config = LLMConfig.from_values(provider="qwen", api_key="test-key")
        calls: list[str] = []

        def fake_generate(prompt: str, system: str | None = None) -> str:
            del system
            calls.append(prompt)
            if len(calls) == 1:
                return _project_query_plan_response()
            if len(calls) == 2:
                return _project_repository_fit_response()
            if len(calls) == 3:
                return _malformed_project_response()
            return _project_response()

        with (
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=_github_project_evidence()),
            patch("career_agent.llm_tasks.LLMClient.generate", side_effect=fake_generate),
        ):
            outputs = build_project_outputs(
                CareerInputs(
                    jd="Python Agent LangGraph",
                    resume_text="Python FastAPI 项目",
                    llm_config=config,
                )
            )

        self.assertEqual(len(calls), 4)
        self.assertIn("JSON 修复任务", calls[3])
        self.assertTrue(outputs["llm_meta"]["repair_attempted"])
        self.assertEqual(outputs["ranking.json"]["main_project"], "langgraph")

    def test_project_uses_fallback_provider_when_primary_llm_fails(self) -> None:
        config = LLMConfig.from_values(
            provider="deepseek",
            api_key="primary-key",
            fallback_provider="qwen",
        )
        with (
            patch.dict(os.environ, {"DASHSCOPE_API_KEY": "fallback-key"}, clear=False),
            patch("career_agent.github_search.search_github_repositories", return_value=_github_repos()),
            patch("career_agent.github_search.enrich_github_repositories", return_value=_github_project_evidence()),
            patch(
                "career_agent.llm_tasks.LLMClient.generate",
                side_effect=[
                    _project_query_plan_response(),
                    LLMUnavailable("LLM request failed for deepseek: timeout"),
                    _project_repository_fit_response(),
                    _project_response(),
                ],
            ),
        ):
            outputs = build_project_outputs(
                CareerInputs(
                    jd="Python Agent LangGraph",
                    resume_text="Python FastAPI 项目",
                    llm_config=config,
                )
            )

        self.assertEqual(outputs["repository_fit_llm_meta"]["provider"], "qwen")
        self.assertEqual(outputs["repository_fit_llm_meta"]["fallback_from"], "deepseek")

    def test_profile_outputs_are_split_into_readiness_rewrite_and_project_analysis(self) -> None:
        config = LLMConfig.from_values(provider="qwen", api_key="test-key")
        with patch(
            "career_agent.llm_tasks.LLMClient.generate",
            return_value=_profile_response(),
        ):
            outputs = build_profile_outputs(
                CareerInputs(
                    resume_text="Python FastAPI LangGraph Agent demo pytest",
                    target_role="Agent开发实习生",
                    llm_config=config,
                )
            )

        self.assertIn("job_readiness_plan.md", outputs)
        self.assertIn("resume_experience_rewrite.md", outputs)
        self.assertIn("resume_project_analysis.md", outputs)
        self.assertIn("job_readiness_plan.json", outputs)
        self.assertIn("resume_experience_rewrite.json", outputs)
        self.assertIn("resume_project_analysis.json", outputs)
        self.assertNotIn("resume_level_analysis.md", outputs)
        self.assertNotIn("resume_project_packaging.md", outputs)
        self.assertNotIn("profile_level.md", outputs)
        self.assertNotIn("target_companies.md", outputs)
        self.assertNotIn("application_strategy.md", outputs)
        self.assertIn("求职准备诊断", outputs["job_readiness_plan.md"])
        self.assertIn("7 天计划", outputs["job_readiness_plan.md"])
        self.assertIn("可直接粘贴版本", outputs["resume_experience_rewrite.md"])
        self.assertIn("需要用户确认真实性", outputs["resume_experience_rewrite.md"])
        self.assertIn("已有项目分析", outputs["resume_project_analysis.md"])
        self.assertEqual(outputs["job_readiness_plan.json"]["ready_to_apply"], "conditional")

    def test_profile_prompt_uses_workbench_tasks_and_truth_boundaries(self) -> None:
        config = LLMConfig.from_values(provider="qwen", api_key="test-key")
        captured_payloads: list[dict[str, object]] = []

        def fake_generate(prompt: str, system: str | None = None) -> str:
            del system
            captured_payloads.append(json.loads(prompt))
            return _profile_response()

        with patch("career_agent.llm_tasks.LLMClient.generate", side_effect=fake_generate):
            build_profile_outputs(
                CareerInputs(
                    resume_text="Python FastAPI LangGraph Agent demo pytest",
                    experience_text="负责 LangGraph 求职 Agent 项目，写了 pytest。",
                    target_role="Agent开发实习生",
                    llm_config=config,
                )
            )

        tasks = [payload["task"] for payload in captured_payloads]
        self.assertEqual(
            tasks,
            [
                "job_readiness_plan",
                "resume_experience_rewrite",
                "resume_project_analysis",
            ],
        )
        self.assertIn("readiness_plan", captured_payloads[0]["required_schema"])
        self.assertIn("experience_rewrite", captured_payloads[1]["required_schema"])
        self.assertIn("project_analysis", captured_payloads[2]["required_schema"])
        requirements = "\n".join(
            requirement
            for payload in captured_payloads
            for requirement in payload["profile_module_requirements"]
        )
        self.assertIn("求职准备诊断与行动计划", requirements)
        self.assertIn("简历经历优化", requirements)
        self.assertIn("已有项目分析", requirements)
        self.assertIn("不能编造经历", requirements)
        self.assertIn("experience_text 是本次改写的唯一权威来源", requirements)
        self.assertIn("项目背景、技术栈、个人职责、关键工作、项目成果", requirements)
        self.assertNotIn("如果 experience_text 为空，可以从最新简历中选择", requirements)
        self.assertIn("不要声称岗位开放", requirements)
        self.assertEqual(
            captured_payloads[1]["experience_text"],
            "负责 LangGraph 求职 Agent 项目，写了 pytest。",
        )

    def test_interview_question_count_is_exact_from_llm(self) -> None:
        config = LLMConfig.from_values(provider="qwen", api_key="test-key")
        with patch(
            "career_agent.llm_tasks.LLMClient.generate",
            return_value=_interview_response(15),
        ):
            outputs = build_interview_outputs(
                CareerInputs(
                    jd="Agent Tool Use Planning Memory RAG Transformer",
                    target_role="Agent开发实习生",
                    questions=15,
                    llm_config=config,
            )
        )
        self.assertEqual(len(outputs["questions"]), 15)
        self.assertIn("阶段一：原理与工程精讲", outputs["concept_explainer.md"])
        self.assertIn("题目：", outputs["concept_explainer.md"])
        self.assertIn("答案：", outputs["concept_explainer.md"])
        self.assertIn("15 个问题", outputs["senior_interviewer_questions.md"])
        self.assertIn("题目：", outputs["senior_interviewer_questions.md"])
        self.assertIn("答案：", outputs["senior_interviewer_questions.md"])
        self.assertIn("追问方向：", outputs["senior_interviewer_questions.md"])

    def test_interview_builds_checklist_fallback_when_llm_omits_markdown(self) -> None:
        config = LLMConfig.from_values(provider="qwen", api_key="test-key")
        response = json.loads(_interview_response(2))
        response.pop("answer_checklist_markdown")
        with patch(
            "career_agent.llm_tasks.LLMClient.generate",
            return_value=json.dumps(response, ensure_ascii=False),
        ):
            outputs = build_interview_outputs(
                CareerInputs(
                    jd="目标岗位：Agent开发实习生\n\n候选人简历：做过 LangGraph 项目",
                    topic="__career_copilot_mock_interview__",
                    target_role="Agent开发实习生",
                    questions=2,
                    llm_config=config,
                )
            )

        self.assertIn("模拟面试回答自检", outputs["answer_checklist.md"])
        self.assertIn("未在简历、JD 或项目证据中出现的指标", outputs["answer_checklist.md"])
        self.assertEqual(len(outputs["questions"]), 2)

    def test_interview_topic_splits_user_supplied_knowledge_points(self) -> None:
        self.assertEqual(
            llm_tasks.split_knowledge_points("Memory 与 vector database"),
            ["Memory", "vector database"],
        )
        self.assertEqual(
            llm_tasks.split_knowledge_points("Tool Calling、RAG 和 Planning"),
            ["Tool Calling", "RAG", "Planning"],
        )

    def test_interview_concept_explainer_is_course_notes_per_knowledge_point(self) -> None:
        config = LLMConfig.from_values(provider="qwen", api_key="test-key")
        with patch(
            "career_agent.llm_tasks.LLMClient.generate",
            return_value=_interview_response_with_concept_sections(4),
        ):
            outputs = build_interview_outputs(
                CareerInputs(
                    topic="Memory 与 vector database",
                    target_role="Agent开发实习生",
                    questions=4,
                    llm_config=config,
                )
            )

        markdown = outputs["concept_explainer.md"]
        self.assertIn("## 1. Memory", markdown)
        self.assertIn("## 2. vector database", markdown)
        self.assertIn("### 1.1 这个知识点是什么，要解决什么问题", markdown)
        self.assertIn("### 1.5 工程实现：输入输出、模块拆分、数据流、调用链路", markdown)
        self.assertIn("### 2.11 面试表达话术", markdown)
        self.assertIn("短期记忆保存当前任务状态", markdown)
        self.assertIn("查询时召回 top-k", markdown)
        self.assertIn("向量数据库负责相似度检索", markdown)

    def test_interview_prompt_includes_split_topics_and_role_adaptation(self) -> None:
        config = LLMConfig.from_values(provider="qwen", api_key="test-key")
        captured_payload: dict[str, object] = {}

        def fake_generate(prompt: str, system: str | None = None) -> str:
            del system
            captured_payload.update(json.loads(prompt))
            return _interview_response_with_concept_sections(2)

        with patch("career_agent.llm_tasks.LLMClient.generate", side_effect=fake_generate):
            build_interview_outputs(
                CareerInputs(
                    topic="Memory 与 vector database",
                    target_role="Java后端开发实习生",
                    questions=2,
                    llm_config=config,
                )
            )

        self.assertEqual(captured_payload["knowledge_points"], ["Memory", "vector database"])
        self.assertIn("concept_sections", captured_payload["required_schema"])
        role_requirements = "\n".join(captured_payload["role_adaptation_requirements"])
        self.assertIn("target_role", role_requirements)
        self.assertIn("不要把 Agent 开发方向的细节硬套到非 Agent 岗位", role_requirements)
        stage_two = "\n".join(captured_payload["stage_two_requirements"])
        self.assertIn("总数必须严格等于 2", stage_two)

    def test_interview_rejects_wrong_llm_question_count(self) -> None:
        config = LLMConfig.from_values(provider="kimi", api_key="test-key")
        with patch(
            "career_agent.llm_tasks.LLMClient.generate",
            return_value=_interview_response(3),
        ):
            with self.assertRaises(CareerAgentLLMError) as ctx:
                build_interview_outputs(CareerInputs(questions=5, llm_config=config))
        self.assertIn("期望 5，实际 3", str(ctx.exception))

    def test_llm_failure_message_distinguishes_timeout_from_missing_key(self) -> None:
        config = LLMConfig.from_values(provider="qwen", api_key="test-key")
        with patch(
            "career_agent.llm_tasks.LLMClient.generate",
            side_effect=LLMUnavailable("LLM request failed for qwen: The read operation timed out"),
        ):
            with self.assertRaises(CareerAgentLLMError) as ctx:
                build_interview_outputs(CareerInputs(llm_config=config))
        message = str(ctx.exception)
        self.assertIn("LLM 请求已发出但失败", message)
        self.assertIn("--timeout", message)
        self.assertNotIn("请设置环境变量 DASHSCOPE_API_KEY", message)


if __name__ == "__main__":
    unittest.main()
