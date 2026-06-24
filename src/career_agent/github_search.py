"""GitHub repository discovery helpers for Career Copilot."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from typing import Any

GITHUB_SEARCH_URL = "https://api.github.com/search/repositories"
GITHUB_REPOS_URL = "https://api.github.com/repos"
USER_AGENT = "career-copilot-agent"

TAG_QUERY_PHRASES = {
    "langgraph": "langgraph agent",
    "langchain": "langchain agent",
    "tool-use": "tool calling agent",
    "memory": "memory agent",
    "rag": "rag agent",
    "llm": "llm agent",
    "agent": "agent framework",
    "qwen": "qwen agent",
}

LANGUAGE_MARKERS = (
    ("python", "Python"),
    ("java", "Java"),
    ("typescript", "TypeScript"),
    ("javascript", "JavaScript"),
    ("go", "Go"),
)

PROJECT_POSITIVE_KEYWORDS = (
    "agent",
    "langgraph",
    "langchain",
    "tool",
    "function calling",
    "memory",
    "rag",
    "retrieval",
    "workflow",
    "example",
    "template",
    "starter",
    "python",
    "fastapi",
    "evaluation",
)

PROJECT_COMPLEXITY_KEYWORDS = (
    "multi-agent",
    "sandbox",
    "kubernetes",
    "distributed",
    "enterprise",
    "browser extension",
    "chrome-extension",
    "nodejs",
    "typescript",
    "full-stack",
)

MAX_GITHUB_QUERY_CHARS = 180
GITHUB_CACHE_ENV = "CAREER_COPILOT_ENABLE_GITHUB_CACHE"
GITHUB_CACHE_TTL_ENV = "CAREER_COPILOT_REDIS_CACHE_TTL_SECONDS"
REDIS_URL_ENV = "CAREER_COPILOT_REDIS_URL"
REDIS_KEY_PREFIX_ENV = "CAREER_COPILOT_REDIS_KEY_PREFIX"
DEFAULT_GITHUB_CACHE_TTL_SECONDS = 6 * 3600


@dataclass(frozen=True)
class GitHubRepo:
    """Repository metadata returned by GitHub discovery."""

    name: str
    full_name: str
    html_url: str
    description: str
    language: str | None
    stars: int
    forks: int
    updated_at: str
    topics: list[str]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""
        return asdict(self)


class GitHubSearchError(RuntimeError):
    """Raised when GitHub repository search fails."""


def build_github_queries(
    *,
    jd: str,
    target_role: str,
    taste: dict[str, Any],
    max_queries: int = 4,
) -> list[str]:
    """Build deterministic GitHub repository search queries."""
    if max_queries <= 0:
        return []
    prefer_tags = [str(tag).strip().lower() for tag in taste.get("prefer_tags", [])]
    phrases = [TAG_QUERY_PHRASES[tag] for tag in prefer_tags if tag in TAG_QUERY_PHRASES]
    if not phrases:
        phrases = _fallback_phrases(jd, target_role)

    language = _detect_language(jd, target_role, prefer_tags)
    suffix = f" language:{language}" if language else ""
    queries: list[str] = []
    seen: set[str] = set()
    for phrase in phrases:
        query = f"{phrase}{suffix}".strip()
        normalized = query.casefold()
        if normalized in seen:
            continue
        seen.add(normalized)
        queries.append(query)
        if len(queries) >= max_queries:
            break
    return queries


def merge_github_queries(
    *,
    deterministic_queries: list[str],
    llm_queries: list[str],
    max_queries: int = 6,
) -> list[str]:
    """Merge validated LLM queries with deterministic fallback queries."""
    if max_queries <= 0:
        return []
    cleaned_deterministic = [
        query for query in (_clean_github_query(raw_query) for raw_query in deterministic_queries) if query
    ]
    deterministic_seen = {query.casefold() for query in cleaned_deterministic}
    queries: list[str] = []
    seen: set[str] = set()
    for raw_query in llm_queries:
        query = _clean_github_query(raw_query)
        if not query:
            continue
        normalized = query.casefold()
        if normalized in deterministic_seen:
            continue
        if normalized in seen:
            continue
        seen.add(normalized)
        queries.append(query)
        if len(queries) >= max_queries:
            return queries
    for query in cleaned_deterministic:
        normalized = query.casefold()
        if normalized in seen:
            continue
        seen.add(normalized)
        queries.append(query)
        if len(queries) >= max_queries:
            break
    return queries


def search_github_repositories(
    queries: list[str],
    *,
    max_results: int = 10,
    token: str | None = None,
    timeout: float = 20.0,
) -> list[GitHubRepo]:
    """Search GitHub repositories and return deduplicated metadata."""
    if max_results <= 0 or not queries:
        return []
    cache_key = _cache_key("github-search", {"queries": queries, "max_results": max_results})
    cached = _cache_get(cache_key)
    if isinstance(cached, list):
        cached_repos: list[GitHubRepo] = []
        for item in cached:
            if not isinstance(item, dict):
                continue
            cached_repo = _repo_from_cached(item)
            if cached_repo is not None:
                cached_repos.append(cached_repo)
        return cached_repos

    repos: list[GitHubRepo] = []
    seen: set[str] = set()
    errors: list[str] = []
    for query in queries:
        if len(repos) >= max_results:
            break
        try:
            data = _request_search(query, max_results - len(repos), token, timeout)
        except GitHubSearchError as exc:
            errors.append(str(exc))
            continue
        for item in data.get("items", []):
            if not isinstance(item, dict):
                continue
            repo = _repo_from_item(item)
            if repo is None:
                continue
            normalized = repo.full_name.casefold()
            if normalized in seen:
                continue
            seen.add(normalized)
            repos.append(repo)
            if len(repos) >= max_results:
                break
    if not repos and errors:
        raise GitHubSearchError("All GitHub repository searches failed: " + " | ".join(errors))
    _cache_set(cache_key, [repo.to_dict() for repo in repos])
    return repos


def enrich_github_repositories(
    repos: list[GitHubRepo],
    *,
    token: str | None = None,
    timeout: float = 20.0,
    time_budget: str = "4 天",
    max_readme_chars: int = 2400,
    commits_per_repo: int = 3,
) -> list[dict[str, Any]]:
    """Fetch README and recent commits, then build a project evidence pack."""
    cache_key = _cache_key(
        "github-evidence",
        {
            "repos": [repo.full_name for repo in repos],
            "time_budget": time_budget,
            "max_readme_chars": max_readme_chars,
            "commits_per_repo": commits_per_repo,
        },
    )
    cached = _cache_get(cache_key)
    if isinstance(cached, list):
        return [item for item in cached if isinstance(item, dict)]

    evidence: list[dict[str, Any]] = []
    for repo in repos:
        errors: list[str] = []
        readme_url = ""
        readme_excerpt = ""
        recent_commits: list[dict[str, str]] = []
        try:
            readme_data = _request_repo_json(
                f"{GITHUB_REPOS_URL}/{repo.full_name}/readme",
                token,
                timeout,
            )
            if isinstance(readme_data, dict):
                readme_url = _string_value(readme_data.get("html_url"))
            readme_excerpt = _clip_text(_decode_readme(readme_data), max_readme_chars)
        except GitHubSearchError as exc:
            errors.append(str(exc))

        try:
            params = urllib.parse.urlencode({"per_page": max(1, commits_per_repo)})
            commits_data = _request_repo_json(
                f"{GITHUB_REPOS_URL}/{repo.full_name}/commits?{params}",
                token,
                timeout,
            )
            recent_commits = _commits_from_data(commits_data)
        except GitHubSearchError as exc:
            errors.append(str(exc))

        if not readme_excerpt and not recent_commits:
            continue

        modifiability = _score_time_budget_modifiability(
            repo,
            readme_excerpt,
            recent_commits,
            errors,
            time_budget,
        )
        evidence.append(
            {
                "repo": repo.to_dict(),
                "readme_url": readme_url,
                "readme_excerpt": readme_excerpt,
                "recent_commits": recent_commits,
                "time_budget_modifiability": modifiability,
                "four_day_modifiability": modifiability,
                "enrichment_errors": errors,
            }
        )
    _cache_set(cache_key, evidence)
    return evidence


def _repo_from_cached(item: dict[str, Any]) -> GitHubRepo | None:
    try:
        return GitHubRepo(
            name=_string_value(item.get("name")),
            full_name=_string_value(item.get("full_name")),
            html_url=_string_value(item.get("html_url")),
            description=_string_value(item.get("description")),
            language=_string_value(item.get("language")) or None,
            stars=int(item.get("stars") or 0),
            forks=int(item.get("forks") or 0),
            updated_at=_string_value(item.get("updated_at")),
            topics=[str(topic) for topic in item.get("topics", []) if isinstance(topic, str)],
        )
    except (TypeError, ValueError):
        return None


def _cache_key(kind: str, payload: dict[str, Any]) -> str:
    rendered = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(rendered.encode("utf-8")).hexdigest()
    prefix = _cache_prefix()
    return f"{prefix}:cache:{kind}:{digest}"


def _cache_get(key: str) -> Any | None:
    client = _cache_client()
    if client is None:
        return None
    try:
        value = client.get(key)
    except Exception:
        return None
    if not value:
        return None
    try:
        return json.loads(str(value))
    except json.JSONDecodeError:
        return None


def _cache_set(key: str, value: Any) -> None:
    client = _cache_client()
    if client is None:
        return
    try:
        client.setex(key, _cache_ttl_seconds(), json.dumps(value, ensure_ascii=False))
    except Exception:
        return


def _cache_client() -> Any | None:
    if not _bool_env(GITHUB_CACHE_ENV, False):
        return None
    try:
        import redis  # type: ignore[import-not-found]
    except Exception:
        return None
    try:
        client = redis.Redis.from_url(os.getenv(REDIS_URL_ENV, "redis://redis:6379/0"), decode_responses=True)
        client.ping()
    except Exception:
        return None
    return client


def _cache_prefix() -> str:
    raw = os.getenv(REDIS_KEY_PREFIX_ENV, "career")
    return "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in raw.strip() or "career")


def _cache_ttl_seconds() -> int:
    raw = os.getenv(GITHUB_CACHE_TTL_ENV)
    if raw:
        try:
            parsed = int(raw)
        except ValueError:
            parsed = DEFAULT_GITHUB_CACHE_TTL_SECONDS
        return parsed if parsed > 0 else DEFAULT_GITHUB_CACHE_TTL_SECONDS
    return DEFAULT_GITHUB_CACHE_TTL_SECONDS


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _fallback_phrases(jd: str, target_role: str) -> list[str]:
    text = f"{jd} {target_role}".lower()
    if "rag" in text:
        return ["rag agent", "llm rag agent", "langchain rag"]
    if "agent" in text or "llm" in text or "大模型" in text:
        return ["agent framework", "llm agent", "workflow agent"]
    return ["internship project", "developer tool"]


def _detect_language(jd: str, target_role: str, prefer_tags: list[str]) -> str | None:
    text = " ".join([jd, target_role, *prefer_tags]).lower()
    for marker, language in LANGUAGE_MARKERS:
        if marker in text:
            return language
    return None


def _clean_github_query(query: Any) -> str:
    text = " ".join(_string_value(query).split())
    if not text:
        return ""
    lowered = text.casefold()
    if "http://" in lowered or "https://" in lowered or "www." in lowered:
        return ""
    return text[:MAX_GITHUB_QUERY_CHARS].strip()


def _request_repo_json(url: str, token: str | None, timeout: float) -> dict[str, Any] | list[Any]:
    request = urllib.request.Request(
        url,
        headers=_headers(token),
        method="GET",
    )
    try:
        return _urlopen_json(request, timeout)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise GitHubSearchError(f"GitHub repository detail request failed for '{url}': {exc}") from exc


def _request_search(
    query: str,
    max_results: int,
    token: str | None,
    timeout: float,
) -> dict[str, Any]:
    params = urllib.parse.urlencode(
        {
            "q": query,
            "sort": "stars",
            "order": "desc",
            "per_page": min(max_results, 100),
        }
    )
    request = urllib.request.Request(
        f"{GITHUB_SEARCH_URL}?{params}",
        headers=_headers(token),
        method="GET",
    )
    try:
        data = _urlopen_json(request, timeout)
        if not isinstance(data, dict):
            raise json.JSONDecodeError("GitHub search response is not a JSON object", "", 0)
        return data
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise GitHubSearchError(f"GitHub repository search failed for query '{query}': {exc}") from exc


def _urlopen_json(request: urllib.request.Request, timeout: float) -> dict[str, Any] | list[Any]:
    last_error: Exception | None = None
    for _attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
            continue
    if last_error is not None:
        raise last_error
    raise TimeoutError("request failed without response")


def _decode_readme(data: dict[str, Any] | list[Any]) -> str:
    if not isinstance(data, dict):
        return ""
    content = _string_value(data.get("content"))
    if not content:
        return ""
    encoding = _string_value(data.get("encoding")).lower()
    if encoding != "base64":
        return content
    try:
        decoded = base64.b64decode(content.encode("ascii"), validate=False)
    except (binascii.Error, UnicodeEncodeError):
        return ""
    return decoded.decode("utf-8", errors="replace").strip()


def _commits_from_data(data: dict[str, Any] | list[Any]) -> list[dict[str, str]]:
    if not isinstance(data, list):
        return []
    commits: list[dict[str, str]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        commit_data = item.get("commit")
        commit = commit_data if isinstance(commit_data, dict) else {}
        author_data = commit.get("author")
        author = author_data if isinstance(author_data, dict) else {}
        message = _string_value(commit.get("message")).splitlines()[0].strip()
        commits.append(
            {
                "sha": _string_value(item.get("sha"))[:12],
                "message": message,
                "date": _string_value(author.get("date")),
                "html_url": _string_value(item.get("html_url")),
            }
        )
    return commits


def _score_time_budget_modifiability(
    repo: GitHubRepo,
    readme_excerpt: str,
    recent_commits: list[dict[str, str]],
    errors: list[str],
    time_budget: str,
) -> dict[str, Any]:
    score = 45
    positive_signals: list[str] = []
    risk_signals: list[str] = []
    budget_label = _time_budget_label(time_budget)
    budget_days = _parse_time_budget_days(time_budget)
    searchable_text = " ".join(
        [
            repo.description,
            repo.language or "",
            " ".join(repo.topics),
            readme_excerpt,
        ]
    ).lower()

    if (repo.language or "").casefold() == "python":
        score += 12
        positive_signals.append("Python 主语言，适合当前用户技术栈。")
    if readme_excerpt:
        score += 12
        positive_signals.append("README 可读取，便于快速理解和二次改造。")
    else:
        risk_signals.append("README 未能读取，项目前期理解成本更高。")
    if recent_commits:
        score += 8
        positive_signals.append("存在近期 commit 证据，仓库维护活跃度更可判断。")
    else:
        risk_signals.append("近期 commit 未能读取，维护活跃度证据不足。")
    if repo.stars >= 1000:
        score += 5
        positive_signals.append("社区关注度较高，遇到问题更容易找到资料。")
    if repo.stars >= 50000:
        score -= 4
        risk_signals.append(f"仓库规模很大，{budget_label}内不适合做大范围源码级改造。")

    positive_hits = [keyword for keyword in PROJECT_POSITIVE_KEYWORDS if keyword in searchable_text]
    if positive_hits:
        score += min(20, len(positive_hits) * 3)
        positive_signals.append("命中可改造方向关键词：" + ", ".join(positive_hits[:8]))

    complexity_hits = [
        keyword for keyword in PROJECT_COMPLEXITY_KEYWORDS if keyword in searchable_text
    ]
    if complexity_hits:
        score -= min(18, len(complexity_hits) * 5)
        risk_signals.append("存在复杂度风险关键词：" + ", ".join(complexity_hits[:6]))
    if errors:
        score -= min(12, len(errors) * 6)
        risk_signals.append("GitHub 详情接口存在失败，证据不完整。")
    if budget_days is not None:
        if budget_days <= 2:
            score -= 10
            risk_signals.append(f"时间预算只有{budget_label}，需要选择极小范围改造。")
        elif budget_days >= 10:
            score += 8
            positive_signals.append(f"时间预算为{budget_label}，允许加入更完整的实现、测试和复盘材料。")
        elif budget_days >= 6:
            score += 5
            positive_signals.append(f"时间预算为{budget_label}，可以在 smoke-test 外补充少量工程验证。")

    score = max(0, min(100, score))
    return {
        "time_budget": budget_label,
        "score": score,
        "positive_signals": positive_signals,
        "risk_signals": risk_signals,
        "suggested_scope": _suggested_scope(score, budget_label, budget_days),
    }


def _suggested_scope(score: int, budget_label: str, budget_days: float | None) -> str:
    minimum_scope = f"建议按{budget_label}裁剪：优先复用项目骨架，只做一个小而完整的业务闭环。"
    if budget_days is not None and budget_days <= 2:
        return f"{budget_label}非常紧，暂不建议做源码级改造；更适合跑通示例、补一处小功能并写清验证。"
    if score >= 80:
        return f"适合在{budget_label}内做 smoke-test 改造：优先复用项目骨架，补一个小而完整的业务闭环。"
    if score >= 65:
        return f"可以作为备选：需要按{budget_label}严格裁剪范围，只做一个可演示核心能力。"
    return f"暂不建议作为主项目：理解成本、复杂度或证据完整度可能超过{budget_label}。{minimum_scope}"


def _time_budget_label(time_budget: str) -> str:
    text = _string_value(time_budget)
    return text or "用户给定时间预算"


def _parse_time_budget_days(time_budget: str) -> float | None:
    text = _time_budget_label(time_budget).lower()
    match = re.search(r"(\d+(?:\.\d+)?)\s*(天|日|days?|d)", text)
    if match:
        return float(match.group(1))
    week_match = re.search(r"(\d+(?:\.\d+)?)\s*(周|星期|weeks?|w)", text)
    if week_match:
        return float(week_match.group(1)) * 7
    return None


def _clip_text(text: str, max_chars: int) -> str:
    cleaned = " ".join(text.split())
    if max_chars <= 0:
        return ""
    return cleaned[:max_chars]


def _headers(token: str | None) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _repo_from_item(item: dict[str, Any]) -> GitHubRepo | None:
    full_name = _string_value(item.get("full_name"))
    html_url = _string_value(item.get("html_url"))
    if not full_name or not html_url:
        return None
    return GitHubRepo(
        name=_string_value(item.get("name")) or full_name.rsplit("/", 1)[-1],
        full_name=full_name,
        html_url=html_url,
        description=_string_value(item.get("description")),
        language=_optional_string(item.get("language")),
        stars=_int_value(item.get("stargazers_count")),
        forks=_int_value(item.get("forks_count")),
        updated_at=_string_value(item.get("updated_at")),
        topics=_string_list(item.get("topics")),
    )


def _string_value(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _optional_string(value: Any) -> str | None:
    text = _string_value(value)
    return text or None


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    items = [_string_value(item) for item in value]
    return [item for item in items if item]


def _int_value(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0
