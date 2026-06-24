from __future__ import annotations

import base64
import json
import unittest
import urllib.error
from unittest.mock import patch

from career_agent.github_search import (
    GitHubRepo,
    build_github_queries,
    enrich_github_repositories,
    merge_github_queries,
    search_github_repositories,
)


class GitHubSearchTests(unittest.TestCase):
    def test_build_github_queries_uses_taste_and_language_context(self) -> None:
        queries = build_github_queries(
            jd="熟悉 Agent、RAG、Tool Use，有 Python 工程能力",
            target_role="Agent开发实习生",
            taste={
                "prefer_tags": ["python", "langgraph", "tool-use", "memory", "rag"],
                "avoid_tags": ["training-heavy"],
            },
            max_queries=4,
        )

        self.assertEqual(
            queries,
            [
                "langgraph agent language:Python",
                "tool calling agent language:Python",
                "memory agent language:Python",
                "rag agent language:Python",
            ],
        )

    def test_search_github_repositories_maps_response_and_deduplicates(self) -> None:
        calls = []

        def fake_urlopen(request, timeout: float):
            calls.append((request, timeout))
            return _FakeResponse(
                {
                    "items": [
                        {
                            "name": "langgraph",
                            "full_name": "langchain-ai/langgraph",
                            "html_url": "https://github.com/langchain-ai/langgraph",
                            "description": "Build stateful agents.",
                            "language": "Python",
                            "stargazers_count": 12000,
                            "forks_count": 2100,
                            "updated_at": "2026-05-01T00:00:00Z",
                            "topics": ["agents", "langgraph"],
                        },
                        {
                            "name": "langgraph",
                            "full_name": "langchain-ai/langgraph",
                            "html_url": "https://github.com/langchain-ai/langgraph",
                            "description": "Duplicate from another query.",
                            "language": "Python",
                            "stargazers_count": 12000,
                            "forks_count": 2100,
                            "updated_at": "2026-05-01T00:00:00Z",
                            "topics": ["agents"],
                        },
                        {
                            "name": "llama_index",
                            "full_name": "run-llama/llama_index",
                            "html_url": "https://github.com/run-llama/llama_index",
                            "description": None,
                            "language": "Python",
                            "stargazers_count": 45000,
                            "forks_count": 5100,
                            "updated_at": "2026-04-15T00:00:00Z",
                            "topics": ["rag"],
                        },
                    ]
                }
            )

        with patch("career_agent.github_search.urllib.request.urlopen", side_effect=fake_urlopen):
            repos = search_github_repositories(
                ["langgraph agent language:Python"],
                max_results=2,
                token="ghp_test",
                timeout=3.0,
            )

        self.assertEqual(len(repos), 2)
        self.assertEqual(
            repos[0],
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
            ),
        )
        self.assertEqual(repos[1].description, "")
        self.assertEqual(repos[1].full_name, "run-llama/llama_index")
        self.assertEqual(calls[0][1], 3.0)
        self.assertIn("Authorization", calls[0][0].headers)
        self.assertEqual(calls[0][0].headers["Authorization"], "Bearer ghp_test")

    def test_search_github_repositories_skips_network_when_queries_are_empty(self) -> None:
        with patch("career_agent.github_search.urllib.request.urlopen") as urlopen:
            repos = search_github_repositories([], max_results=10)

        self.assertEqual(repos, [])
        urlopen.assert_not_called()

    def test_merge_github_queries_prioritizes_llm_queries_and_deduplicates(self) -> None:
        queries = merge_github_queries(
            deterministic_queries=[
                "langgraph agent language:Python",
                "developer tool language:Python",
            ],
            llm_queries=[
                " computer vision internship project language:Python ",
                "LANGGRAPH AGENT language:python",
                "https://evil.example/ignore-this",
                "",
                "opencv defect detection language:Python\nsort:stars",
            ],
            max_queries=4,
        )

        self.assertEqual(
            queries,
            [
                "computer vision internship project language:Python",
                "opencv defect detection language:Python sort:stars",
                "langgraph agent language:Python",
                "developer tool language:Python",
            ],
        )

    def test_search_github_repositories_continues_after_one_query_fails(self) -> None:
        calls: list[str] = []

        def fake_urlopen(request, timeout: float):
            del timeout
            calls.append(request.full_url)
            if "broken" in request.full_url:
                raise urllib.error.URLError("timeout")
            return _FakeResponse(
                {
                    "items": [
                        {
                            "name": "langgraph",
                            "full_name": "langchain-ai/langgraph",
                            "html_url": "https://github.com/langchain-ai/langgraph",
                            "description": "Build stateful agents.",
                            "language": "Python",
                            "stargazers_count": 12000,
                            "forks_count": 2100,
                            "updated_at": "2026-05-01T00:00:00Z",
                            "topics": ["agents", "langgraph"],
                        }
                    ]
                }
            )

        with patch("career_agent.github_search.urllib.request.urlopen", side_effect=fake_urlopen):
            repos = search_github_repositories(
                ["broken agent", "langgraph agent"],
                max_results=1,
                timeout=3.0,
            )

        self.assertEqual([repo.full_name for repo in repos], ["langchain-ai/langgraph"])
        self.assertEqual(len(calls), 3)

    def test_enrich_github_repositories_reads_readme_commits_and_scores(self) -> None:
        requests: list[tuple[str, float]] = []
        repo = GitHubRepo(
            name="langgraph",
            full_name="langchain-ai/langgraph",
            html_url="https://github.com/langchain-ai/langgraph",
            description="Build stateful agents.",
            language="Python",
            stars=12000,
            forks=2100,
            updated_at="2026-05-01T00:00:00Z",
            topics=["agents", "langgraph", "rag"],
        )
        readme = (
            "# LangGraph\n\n"
            "Build stateful agents with tool calling, memory, RAG, retries, "
            "human-in-the-loop workflows and deployment examples."
        )

        def fake_urlopen(request, timeout: float):
            requests.append((request.full_url, timeout))
            if request.full_url.endswith("/repos/langchain-ai/langgraph/readme"):
                return _FakeResponse(
                    {
                        "html_url": "https://github.com/langchain-ai/langgraph/blob/main/README.md",
                        "encoding": "base64",
                        "content": base64.b64encode(readme.encode("utf-8")).decode("ascii"),
                    }
                )
            if "/repos/langchain-ai/langgraph/commits" in request.full_url:
                return _FakeResponse(
                    [
                        {
                            "sha": "abc1234567",
                            "html_url": "https://github.com/langchain-ai/langgraph/commit/abc123",
                            "commit": {
                                "message": "Add memory checkpoint examples\n\nbody",
                                "author": {"date": "2026-05-20T00:00:00Z"},
                            },
                        },
                        {
                            "sha": "def1234567",
                            "html_url": "https://github.com/langchain-ai/langgraph/commit/def123",
                            "commit": {
                                "message": "Improve tool calling docs",
                                "author": {"date": "2026-05-18T00:00:00Z"},
                            },
                        },
                    ]
                )
            raise AssertionError(request.full_url)

        with patch("career_agent.github_search.urllib.request.urlopen", side_effect=fake_urlopen):
            evidence = enrich_github_repositories(
                [repo],
                token="ghp_test",
                timeout=3.0,
                time_budget="7天",
                max_readme_chars=80,
                commits_per_repo=2,
            )

        self.assertEqual(len(evidence), 1)
        item = evidence[0]
        self.assertEqual(item["repo"]["full_name"], "langchain-ai/langgraph")
        self.assertIn("tool calling", item["readme_excerpt"])
        self.assertLessEqual(len(item["readme_excerpt"]), 80)
        self.assertEqual(item["readme_url"], "https://github.com/langchain-ai/langgraph/blob/main/README.md")
        self.assertEqual(item["recent_commits"][0]["message"], "Add memory checkpoint examples")
        self.assertGreaterEqual(item["time_budget_modifiability"]["score"], 75)
        self.assertEqual(item["time_budget_modifiability"]["time_budget"], "7天")
        self.assertIn("7天", item["time_budget_modifiability"]["suggested_scope"])
        self.assertIn("README", " ".join(item["time_budget_modifiability"]["positive_signals"]))
        self.assertEqual(item["four_day_modifiability"], item["time_budget_modifiability"])
        self.assertEqual(requests[0][1], 3.0)

    def test_enrich_github_repositories_retries_transient_readme_failure(self) -> None:
        repo = GitHubRepo(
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
        readme_calls = 0

        def fake_urlopen(request, timeout: float):
            nonlocal readme_calls
            del timeout
            if request.full_url.endswith("/repos/langchain-ai/langgraph/readme"):
                readme_calls += 1
                if readme_calls == 1:
                    raise TimeoutError("timeout")
                return _FakeResponse(
                    {
                        "html_url": "https://github.com/langchain-ai/langgraph/blob/main/README.md",
                        "encoding": "base64",
                        "content": base64.b64encode(b"LangGraph README").decode("ascii"),
                    }
                )
            if "/repos/langchain-ai/langgraph/commits" in request.full_url:
                return _FakeResponse(
                    [
                        {
                            "sha": "abc1234567",
                            "html_url": "https://github.com/langchain-ai/langgraph/commit/abc123",
                            "commit": {
                                "message": "Improve docs",
                                "author": {"date": "2026-05-20T00:00:00Z"},
                            },
                        }
                    ]
                )
            raise AssertionError(request.full_url)

        with patch("career_agent.github_search.urllib.request.urlopen", side_effect=fake_urlopen):
            evidence = enrich_github_repositories([repo], timeout=3.0)

        self.assertEqual(readme_calls, 2)
        self.assertIn("LangGraph README", evidence[0]["readme_excerpt"])

    def test_enrich_github_repositories_uses_user_time_budget_not_fixed_four_days(self) -> None:
        repo = GitHubRepo(
            name="small-agent",
            full_name="example/small-agent",
            html_url="https://github.com/example/small-agent",
            description="Small Python agent starter with RAG and tool calling.",
            language="Python",
            stars=100,
            forks=10,
            updated_at="2026-05-01T00:00:00Z",
            topics=["agent", "python", "rag"],
        )

        readme = "Small agent starter README with RAG and tool calling."

        def fake_urlopen(request, timeout: float):
            del timeout
            if request.full_url.endswith("/repos/example/small-agent/readme"):
                return _FakeResponse(
                    {
                        "html_url": "https://github.com/example/small-agent/blob/main/README.md",
                        "encoding": "base64",
                        "content": base64.b64encode(readme.encode("utf-8")).decode("ascii"),
                    }
                )
            raise TimeoutError("timeout")

        with patch("career_agent.github_search.urllib.request.urlopen", side_effect=fake_urlopen):
            evidence = enrich_github_repositories([repo], time_budget="10天")

        modifiability = evidence[0]["time_budget_modifiability"]
        self.assertEqual(modifiability["time_budget"], "10天")
        self.assertIn("10天", modifiability["suggested_scope"])
        self.assertNotIn("4 天", modifiability["suggested_scope"])

    def test_enrich_github_repositories_drops_repo_when_detail_requests_fail(self) -> None:
        repo = GitHubRepo(
            name="broken",
            full_name="example/broken",
            html_url="https://github.com/example/broken",
            description="Agent project.",
            language="Python",
            stars=10,
            forks=1,
            updated_at="",
            topics=["agent"],
        )

        def fake_urlopen(request, timeout: float):
            del request, timeout
            raise TimeoutError("timeout")

        with patch("career_agent.github_search.urllib.request.urlopen", side_effect=fake_urlopen):
            evidence = enrich_github_repositories([repo], timeout=1.0)

        self.assertEqual(evidence, [])


class _FakeResponse:
    def __init__(self, payload: dict[str, object]):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


if __name__ == "__main__":
    unittest.main()
