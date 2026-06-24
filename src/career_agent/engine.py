"""LLM-backed Career Copilot report generation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from pydantic import ValidationError

import career_agent.github_search as github_search
from career_agent.defaults import (
    DEFAULT_COMPANY_SCOPE,
    DEFAULT_GITHUB_ENRICH_MAX_REPOS,
    DEFAULT_GITHUB_MAX_RESULTS,
    DEFAULT_GITHUB_SEARCH_TIMEOUT,
    DEFAULT_JD,
    DEFAULT_QUESTIONS,
    DEFAULT_RESUME,
    DEFAULT_RUN_DEPTH,
    DEFAULT_TARGET_ROLE,
    DEFAULT_TASTE,
    DEFAULT_TIME_BUDGET,
)
from career_agent.io import write_json, write_text
from career_agent.llm import API_KEY_ENV, SUPPORTED_PROVIDERS, LLMConfig
from career_agent.llm_tasks import (
    MOCK_INTERVIEW_TOPIC,
    interview_llm_analysis,
    job_readiness_plan_analysis,
    project_llm_analysis,
    project_query_plan,
    project_repository_fit_analysis,
    resume_experience_rewrite_analysis,
    resume_project_analysis,
    split_knowledge_points,
)
from career_agent.schemas import (
    JobReadinessPlan,
    ResumeExperienceRewrite,
    ResumeProjectAnalysis,
    validate_interview_questions,
    validate_project_outputs,
    validate_project_repository_fit_outputs,
)
from career_agent.taste import normalize_taste


class CareerAgentLLMError(RuntimeError):
    """Raised when a Career Copilot module cannot get a usable LLM result."""


PROJECT_QUERY_PLAN_MAX_QUERIES = 4
PROJECT_QUERY_PLAN_MAX_KEYWORDS = 12
PROJECT_QUERY_PLAN_TEXT_CHARS = 240
PROFILE_MODES = {"all", "readiness", "rewrite", "projects"}
ProjectProgressCallback = Callable[[str], None]


@dataclass
class CareerInputs:
    """Inputs shared by Career Copilot modules."""

    jd: str = DEFAULT_JD
    resume_text: str = DEFAULT_RESUME
    topic: str | None = None
    target_role: str = DEFAULT_TARGET_ROLE
    time_budget: str = DEFAULT_TIME_BUDGET
    run_depth: str = DEFAULT_RUN_DEPTH
    taste: object = DEFAULT_TASTE
    company_scope: str = DEFAULT_COMPANY_SCOPE
    questions: int = DEFAULT_QUESTIONS
    profile_mode: str = "all"
    experience_text: str = ""
    llm_config: LLMConfig = field(default_factory=LLMConfig.from_values)
    github_token: str | None = None
    github_max_results: int = DEFAULT_GITHUB_MAX_RESULTS
    github_enrich_max_repos: int = DEFAULT_GITHUB_ENRICH_MAX_REPOS
    github_search_timeout: float = DEFAULT_GITHUB_SEARCH_TIMEOUT
    assumptions: list[str] = field(default_factory=list)


def build_project_outputs(
    inputs: CareerInputs,
    progress_callback: ProjectProgressCallback | None = None,
) -> dict[str, Any]:
    """Build project research outputs with a configured LLM."""
    _notify_project_progress(progress_callback, "plan_search")
    plan = plan_project_search(inputs)
    _notify_project_progress(progress_callback, "search_github")
    search = search_project_repositories(inputs, plan["github_search_queries"])
    _notify_project_progress(progress_callback, "enrich_evidence")
    evidence = enrich_project_evidence(inputs, search["github_repos"])
    _notify_project_progress(progress_callback, "profile_repositories")
    evaluation = evaluate_project_repository_fit(
        inputs,
        taste=plan["taste"],
        github_query_plan=plan["github_query_plan"],
        github_search_queries=plan["github_search_queries"],
        github_project_evidence=evidence["github_project_evidence.json"],
    )
    _notify_project_progress(progress_callback, "evaluate_fit")
    _notify_project_progress(progress_callback, "rank_projects")
    ranking = rank_project_outputs(
        inputs,
        taste=plan["taste"],
        github_query_plan=plan["github_query_plan"],
        github_search_queries=plan["github_search_queries"],
        github_search_results=search["github_search_results.json"],
        github_project_evidence=evidence["github_project_evidence.json"],
        repository_profiles=evaluation["repository_profiles.json"],
        project_fit_evaluations=evaluation["project_fit_evaluations.json"],
    )
    return {
        **plan,
        "github_search_results.json": search["github_search_results.json"],
        "github_project_evidence.json": evidence["github_project_evidence.json"],
        **evaluation,
        **ranking,
    }


def _notify_project_progress(
    progress_callback: ProjectProgressCallback | None,
    step_id: str,
) -> None:
    if progress_callback is not None:
        progress_callback(step_id)


def plan_project_search(inputs: CareerInputs) -> dict[str, Any]:
    """Plan Project discovery queries with deterministic and LLM-backed signals."""
    _ensure_llm_configured(inputs.llm_config, "project research")
    taste = normalize_taste(inputs.taste)
    deterministic_queries = github_search.build_github_queries(
        jd=inputs.jd,
        target_role=inputs.target_role,
        taste=taste,
    )
    query_plan_analysis = project_query_plan(
        config=inputs.llm_config,
        jd=inputs.jd,
        target_role=inputs.target_role,
        taste=taste,
        assumptions=inputs.assumptions,
    )
    github_query_plan = _validated_project_query_plan(query_plan_analysis)
    search_queries = github_search.merge_github_queries(
        deterministic_queries=deterministic_queries,
        llm_queries=github_query_plan["search_queries"],
    )
    return {
        "taste": taste,
        "deterministic_github_queries": deterministic_queries,
        "github_query_plan": github_query_plan,
        "github_search_queries": search_queries,
    }


def search_project_repositories(
    inputs: CareerInputs,
    search_queries: list[str],
) -> dict[str, Any]:
    """Search real GitHub repositories for Project discovery."""
    try:
        repos = github_search.search_github_repositories(
            search_queries,
            max_results=inputs.github_max_results,
            token=inputs.github_token,
            timeout=inputs.github_search_timeout,
        )
    except github_search.GitHubSearchError as exc:
        raise CareerAgentLLMError(
            "GitHub 搜索失败，project 模块不会在没有真实候选仓库时让 LLM 编造项目。"
            f"\n失败原因：{exc}"
        ) from exc
    if not repos:
        raise CareerAgentLLMError(
            "GitHub 搜索没有返回候选项目；project 模块不会让 LLM 编造仓库。"
            "请调整 JD/taste、增大 --github-max-results，或设置 GITHUB_TOKEN 后重试。"
        )
    search_results = [repo.to_dict() for repo in repos]
    return {"github_repos": repos, "github_search_results.json": search_results}


def enrich_project_evidence(
    inputs: CareerInputs,
    repos: list[github_search.GitHubRepo],
) -> dict[str, Any]:
    """Fetch README/commit evidence for Project candidate repositories."""
    evidence_repos = repos[: _enrich_limit(inputs.github_enrich_max_repos, len(repos))]
    project_evidence = github_search.enrich_github_repositories(
        evidence_repos,
        token=inputs.github_token,
        timeout=inputs.github_search_timeout,
        time_budget=inputs.time_budget,
    )
    if not project_evidence:
        raise CareerAgentLLMError(
            "GitHub 项目证据池为空；project 模块不会让 LLM 在没有 README/commit 证据时编造推荐。"
        )
    return {"github_project_evidence.json": project_evidence}


def evaluate_project_repository_fit(
    inputs: CareerInputs,
    *,
    taste: dict[str, Any],
    github_query_plan: dict[str, Any],
    github_search_queries: list[str],
    github_project_evidence: list[dict[str, Any]],
) -> dict[str, Any]:
    """Profile Project evidence and evaluate user fit before final ranking."""
    analysis = project_repository_fit_analysis(
        config=inputs.llm_config,
        jd=inputs.jd,
        resume_text=inputs.resume_text,
        target_role=inputs.target_role,
        time_budget=inputs.time_budget,
        run_depth=inputs.run_depth,
        taste=taste,
        assumptions=inputs.assumptions,
        github_query_plan=github_query_plan,
        github_search_queries=github_search_queries,
        github_project_evidence=github_project_evidence,
    )
    _ensure_llm_used(analysis, inputs.llm_config, "project repository fit evaluation")
    repository_profiles = _json_field(analysis, "repository_profiles")
    repository_profiles = _repair_project_repository_profiles(
        repository_profiles,
        github_project_evidence=github_project_evidence,
    )
    project_fit_evaluations = _repair_project_fit_evaluations(
        _json_field(analysis, "fit_evaluations"),
        repository_profiles=repository_profiles,
        target_role=inputs.target_role,
        time_budget=inputs.time_budget,
    )
    try:
        validate_project_repository_fit_outputs(
            repository_profiles,
            project_fit_evaluations,
            github_project_evidence,
        )
    except ValidationError as exc:
        raise CareerAgentLLMError(f"project repository fit 输出 schema 校验失败：{exc}") from exc
    _validate_project_evidence_refs(repository_profiles, github_project_evidence)
    return {
        "repository_profiles.json": repository_profiles,
        "project_fit_evaluations.json": project_fit_evaluations,
        "repository_fit_llm_meta": analysis["_meta"],
    }


def _repair_project_repository_profiles(
    repository_profiles: Any,
    *,
    github_project_evidence: list[dict[str, Any]],
) -> Any:
    """Normalize evidence-ref aliases while preserving strict evidence validation."""
    if not isinstance(repository_profiles, list):
        return repository_profiles
    allowed_refs = _project_evidence_refs(github_project_evidence)
    evidence_ref_texts = _project_evidence_ref_texts(github_project_evidence)
    repaired: list[Any] = []
    for profile in repository_profiles:
        if not isinstance(profile, dict):
            repaired.append(profile)
            continue
        current = dict(profile)
        refs = current.get("evidence_refs")
        if isinstance(refs, list):
            current["evidence_refs"] = _dedupe_preserving_order(
                [
                    _canonical_project_evidence_ref(
                        str(ref or "").strip(),
                        allowed_refs,
                        evidence_ref_texts,
                    )
                    or ref
                    for ref in refs
                ]
            )
        repaired.append(current)
    return repaired


def _dedupe_preserving_order(items: list[Any]) -> list[Any]:
    seen: set[str] = set()
    deduped: list[Any] = []
    for item in items:
        key = str(item)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def _canonical_project_evidence_ref(
    ref: str,
    allowed_refs: set[str],
    evidence_ref_texts: dict[str, str],
) -> str | None:
    if ref in allowed_refs:
        return ref
    if ref.startswith("readme:"):
        readme_url = _normalize_url(ref.removeprefix("readme:"))
        for allowed_ref in allowed_refs:
            if not allowed_ref.startswith("readme:"):
                continue
            repo_url = allowed_ref.removeprefix("readme:")
            if _is_github_readme_url_for_repo(readme_url, repo_url):
                return allowed_ref
    if ref.startswith("commit:"):
        commit_ref = _canonical_project_commit_ref(ref, allowed_refs)
        if commit_ref:
            return commit_ref
    if ref.startswith("topic:"):
        topic_ref = _canonical_project_topic_ref(ref, allowed_refs, evidence_ref_texts)
        if topic_ref:
            return topic_ref
    return None


def _canonical_project_topic_ref(
    ref: str,
    allowed_refs: set[str],
    evidence_ref_texts: dict[str, str],
) -> str | None:
    repo_url, topic = _split_evidence_ref_value(ref.removeprefix("topic:"))
    if not repo_url or not topic:
        return None
    normalized_repo_url = _normalize_url(repo_url)
    normalized_topic = topic.strip().lower()
    repo_topic_refs: list[tuple[str, str]] = []
    for allowed_ref in allowed_refs:
        if not allowed_ref.startswith("topic:"):
            continue
        allowed_repo_url, allowed_topic = _split_evidence_ref_value(
            allowed_ref.removeprefix("topic:")
        )
        if not allowed_repo_url or not allowed_topic:
            continue
        if _normalize_url(allowed_repo_url) != normalized_repo_url:
            continue
        allowed_topic_normalized = allowed_topic.strip().lower()
        if allowed_topic_normalized == normalized_topic:
            return allowed_ref
        repo_topic_refs.append((allowed_ref, allowed_topic_normalized))
    if len(normalized_topic) < 4:
        return None
    prefix_matches = [
        allowed_ref
        for allowed_ref, allowed_topic in repo_topic_refs
        if allowed_topic.startswith(normalized_topic)
    ]
    if len(prefix_matches) == 1:
        return prefix_matches[0]
    evidence_text_ref = _canonical_project_topic_text_ref(
        normalized_repo_url,
        normalized_topic,
        evidence_ref_texts,
    )
    if evidence_text_ref:
        return evidence_text_ref
    return None


def _canonical_project_topic_text_ref(
    repo_url: str,
    topic: str,
    evidence_ref_texts: dict[str, str],
) -> str | None:
    if len(topic) < 4:
        return None
    readme_ref = f"readme:{repo_url}"
    readme_text = evidence_ref_texts.get(readme_ref, "")
    if topic in readme_text.lower():
        return readme_ref

    metadata_matches = [
        ref
        for ref, text in evidence_ref_texts.items()
        if ref.startswith(f"metadata:{repo_url}:") and topic in text.lower()
    ]
    if len(metadata_matches) == 1:
        return metadata_matches[0]

    commit_matches = [
        ref
        for ref, text in evidence_ref_texts.items()
        if ref.startswith(f"commit:{repo_url}:") and topic in text.lower()
    ]
    if len(commit_matches) == 1:
        return commit_matches[0]
    return None


def _project_evidence_ref_texts(
    github_project_evidence: list[dict[str, Any]],
) -> dict[str, str]:
    texts: dict[str, str] = {}
    for item in github_project_evidence:
        repo_url = _github_evidence_url(item)
        if not repo_url:
            continue

        repo = item.get("repo")
        if isinstance(repo, dict):
            for field in (
                "name",
                "full_name",
                "description",
                "language",
                "stars",
                "forks",
                "updated_at",
            ):
                value = repo.get(field)
                if value not in (None, "", []):
                    texts[f"metadata:{repo_url}:{field}"] = str(value)

        readme_excerpt = str(item.get("readme_excerpt") or "").strip()
        if readme_excerpt:
            texts[f"readme:{repo_url}"] = readme_excerpt

        commits = item.get("recent_commits")
        if isinstance(commits, list):
            for commit in commits:
                if not isinstance(commit, dict):
                    continue
                sha = str(commit.get("sha") or "").strip()
                if sha:
                    texts[f"commit:{repo_url}:{sha}"] = str(
                        commit.get("message") or ""
                    )
    return texts


def _canonical_project_commit_ref(ref: str, allowed_refs: set[str]) -> str | None:
    commit_ref = ref.removeprefix("commit:")
    repo_url, sha = _split_evidence_ref_value(commit_ref)
    if not repo_url or not sha:
        repo_url, sha = _commit_url_parts(commit_ref)
    if not repo_url or not sha:
        return None
    normalized_repo_url = _normalize_url(repo_url)
    normalized_sha = sha.strip().lower()
    if len(normalized_sha) < 6:
        return None
    for allowed_ref in allowed_refs:
        if not allowed_ref.startswith("commit:"):
            continue
        allowed_repo_url, allowed_sha = _split_evidence_ref_value(
            allowed_ref.removeprefix("commit:")
        )
        if not allowed_repo_url or not allowed_sha:
            continue
        if _normalize_url(allowed_repo_url) != normalized_repo_url:
            continue
        allowed_sha = allowed_sha.strip().lower()
        if len(allowed_sha) < 6:
            continue
        if allowed_sha.startswith(normalized_sha) or normalized_sha.startswith(allowed_sha):
            return allowed_ref
    return None


def _split_evidence_ref_value(value: str) -> tuple[str, str]:
    repo_url, separator, suffix = value.rpartition(":")
    if not separator:
        return "", ""
    if not repo_url.startswith(("http://", "https://")) or suffix.startswith("/"):
        return "", ""
    return _normalize_url(repo_url), suffix.strip()


def _commit_url_parts(value: str) -> tuple[str, str]:
    parsed = urlparse(_normalize_url(value))
    if parsed.netloc.lower() != "github.com":
        return "", ""
    parts = [part for part in parsed.path.strip("/").split("/") if part]
    if len(parts) < 4 or parts[2] != "commit":
        return "", ""
    repo_url = f"{parsed.scheme}://{parsed.netloc}/{parts[0]}/{parts[1]}"
    return _normalize_url(repo_url), parts[3].strip()


def _is_github_readme_url_for_repo(url: str, repo_url: str) -> bool:
    parsed_url = urlparse(url)
    parsed_repo = urlparse(repo_url)
    if parsed_url.netloc.lower() != "github.com" or parsed_repo.netloc.lower() != "github.com":
        return False
    repo_parts = [part for part in parsed_repo.path.strip("/").split("/") if part]
    url_parts = [part for part in parsed_url.path.strip("/").split("/") if part]
    if len(repo_parts) != 2 or len(url_parts) < 5:
        return False
    if [part.lower() for part in url_parts[:2]] != [part.lower() for part in repo_parts]:
        return False
    if url_parts[2] not in {"blob", "raw"}:
        return False
    return url_parts[-1].lower().startswith("readme")


def _repair_project_fit_evaluations(
    fit_evaluations: Any,
    *,
    repository_profiles: Any,
    target_role: str,
    time_budget: str,
) -> Any:
    """Repair non-critical explanation omissions before strict schema validation."""
    if not isinstance(fit_evaluations, list):
        return fit_evaluations
    profiles_by_url = _repository_profiles_by_url(repository_profiles)
    repaired: list[Any] = []
    for item in fit_evaluations:
        if not isinstance(item, dict):
            repaired.append(item)
            continue
        current = dict(item)
        rationale = current.get("rationale")
        if not isinstance(rationale, str) or not rationale.strip():
            current["rationale"] = _fallback_project_fit_rationale(
                current,
                profiles_by_url.get(str(current.get("repo_url", "")).rstrip("/")),
                target_role=target_role,
                time_budget=time_budget,
            )
        repaired.append(current)
    return repaired


def _repository_profiles_by_url(repository_profiles: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(repository_profiles, list):
        return {}
    profiles: dict[str, dict[str, Any]] = {}
    for profile in repository_profiles:
        if not isinstance(profile, dict):
            continue
        repo_url = str(profile.get("repo_url", "")).rstrip("/")
        if repo_url:
            profiles[repo_url] = profile
    return profiles


def _fallback_project_fit_rationale(
    evaluation: dict[str, Any],
    profile: dict[str, Any] | None,
    *,
    target_role: str,
    time_budget: str,
) -> str:
    repo_url = str(evaluation.get("repo_url", "")).rstrip("/")
    decision = str(evaluation.get("decision", "backup"))
    score = evaluation.get("overall_fit_score")
    modification = _short_text(evaluation.get("recommended_modification"), 220)
    purpose = _short_text((profile or {}).get("project_purpose"), 220)
    gaps = (profile or {}).get("evidence_gaps")
    gap_text = "；".join(str(item) for item in gaps[:2]) if isinstance(gaps, list) else ""
    parts = [
        f"该评估来自仓库证据 {repo_url}。",
        f"面向目标岗位 {target_role}，当前 decision={decision}，overall_fit_score={score}。",
        f"时间预算为 {time_budget}，建议改造范围：{modification or '需要结合证据做保守改造'}。",
    ]
    if purpose:
        parts.append(f"仓库用途摘要：{purpose}。")
    if gap_text:
        parts.append(f"仍需确认的证据缺口：{gap_text}。")
    return "".join(parts)


def rank_project_outputs(
    inputs: CareerInputs,
    *,
    taste: dict[str, Any],
    github_query_plan: dict[str, Any],
    github_search_queries: list[str],
    github_search_results: list[dict[str, Any]],
    github_project_evidence: list[dict[str, Any]],
    repository_profiles: list[dict[str, Any]],
    project_fit_evaluations: list[dict[str, Any]],
) -> dict[str, Any]:
    """Use the LLM to rank verified Project evidence and render report outputs."""
    analysis = project_llm_analysis(
        config=inputs.llm_config,
        jd=inputs.jd,
        resume_text=inputs.resume_text,
        target_role=inputs.target_role,
        time_budget=inputs.time_budget,
        run_depth=inputs.run_depth,
        taste=taste,
        assumptions=inputs.assumptions,
        github_query_plan=github_query_plan,
        github_search_queries=github_search_queries,
        github_search_results=github_search_results,
        github_project_evidence=github_project_evidence,
        repository_profiles=repository_profiles,
        project_fit_evaluations=project_fit_evaluations,
    )
    _ensure_llm_used(analysis, inputs.llm_config, "project research")
    ranking = _json_field(analysis, "ranking")
    ranking = _repair_project_ranking(
        ranking,
        project_fit_evaluations=project_fit_evaluations,
    )
    _validate_project_ranking_urls(ranking, github_project_evidence)
    _validate_project_ranking_fit_alignment(ranking, project_fit_evaluations)
    try:
        validate_project_outputs(ranking, github_project_evidence)
    except ValidationError as exc:
        raise CareerAgentLLMError(f"project 输出 schema 校验失败：{exc}") from exc
    allowed_markdown_urls = _github_evidence_urls(github_project_evidence)
    return {
        "candidate_projects.md": _sanitize_markdown_links(
            _text_field(analysis, "candidate_projects_markdown"),
            allowed_markdown_urls,
        ),
        "ranking.json": ranking,
        "resume_project_bullets.md": _sanitize_markdown_links(
            _text_field(analysis, "resume_project_bullets_markdown"),
            allowed_markdown_urls,
        ),
        "project_interview_qa.md": _sanitize_markdown_links(
            _text_field(analysis, "project_interview_qa_markdown"),
            allowed_markdown_urls,
        ),
        "llm_meta": analysis["_meta"],
    }


def _repair_project_ranking(
    ranking: Any,
    *,
    project_fit_evaluations: list[dict[str, Any]],
) -> Any:
    """Repair non-critical ranking field shape drift before strict validation."""
    if not isinstance(ranking, dict):
        return ranking
    candidates = ranking.get("candidates")
    if not isinstance(candidates, list):
        return ranking
    evaluation_by_url = _fit_evaluations_by_url(project_fit_evaluations)
    repaired = dict(ranking)
    repaired_candidates: list[Any] = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            repaired_candidates.append(candidate)
            continue
        current = dict(candidate)
        risk = current.get("risk")
        if isinstance(risk, list):
            current["risk"] = "；".join(str(item).strip() for item in risk if str(item).strip())
        repo_url = _normalize_url(str(current.get("repo_url") or ""))
        evaluation = evaluation_by_url.get(repo_url)
        decision = str((evaluation or {}).get("decision") or "").strip()
        if decision == "reject":
            continue
        repaired_candidates.append(current)
    if candidates and not repaired_candidates:
        repaired["candidates"] = candidates
        return repaired
    repaired["candidates"] = repaired_candidates
    candidate_names = {
        str(candidate.get("name") or "").strip()
        for candidate in repaired_candidates
        if isinstance(candidate, dict)
    }
    main_project = str(repaired.get("main_project") or "").strip()
    if repaired_candidates and main_project not in candidate_names:
        first_candidate = repaired_candidates[0]
        if isinstance(first_candidate, dict):
            repaired["main_project"] = str(first_candidate.get("name") or "")
    return repaired


def _fit_evaluations_by_url(
    project_fit_evaluations: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    evaluation_by_url: dict[str, dict[str, Any]] = {}
    if not isinstance(project_fit_evaluations, list):
        return evaluation_by_url
    for evaluation in project_fit_evaluations:
        if not isinstance(evaluation, dict):
            continue
        repo_url = _normalize_url(str(evaluation.get("repo_url") or ""))
        if repo_url:
            evaluation_by_url[repo_url] = evaluation
    return evaluation_by_url


def build_profile_outputs(inputs: CareerInputs) -> dict[str, Any]:
    """Build job readiness, resume rewrite, and project analysis outputs."""
    mode = _profile_mode(inputs.profile_mode)
    outputs: dict[str, Any] = {"profile_mode": mode, "llm_meta": {}}
    if mode in {"all", "readiness"}:
        readiness = build_job_readiness_plan_output(inputs)
        outputs.update(
            {
                "job_readiness_plan.json": readiness["job_readiness_plan.json"],
                "job_readiness_plan.md": readiness["job_readiness_plan.md"],
            }
        )
        outputs["llm_meta"]["job_readiness_plan"] = readiness["llm_meta"]

    if mode in {"all", "rewrite"}:
        rewrite = build_resume_experience_rewrite_output(inputs)
        outputs.update(
            {
                "resume_experience_rewrite.json": rewrite[
                    "resume_experience_rewrite.json"
                ],
                "resume_experience_rewrite.md": rewrite["resume_experience_rewrite.md"],
            }
        )
        outputs["llm_meta"]["resume_experience_rewrite"] = rewrite["llm_meta"]

    if mode in {"all", "projects"}:
        project_analysis_output = build_resume_project_analysis_output(inputs)
        outputs.update(
            {
                "resume_project_analysis.json": project_analysis_output[
                    "resume_project_analysis.json"
                ],
                "resume_project_analysis.md": project_analysis_output[
                    "resume_project_analysis.md"
                ],
            }
        )
        outputs["llm_meta"]["resume_project_analysis"] = project_analysis_output["llm_meta"]
    return outputs


def build_job_readiness_plan_output(inputs: CareerInputs) -> dict[str, Any]:
    """Build the Profile job readiness sub-output."""
    analysis = job_readiness_plan_analysis(
        config=inputs.llm_config,
        resume_text=inputs.resume_text,
        target_role=inputs.target_role,
        company_scope=inputs.company_scope,
        assumptions=inputs.assumptions,
    )
    _ensure_llm_used(analysis, inputs.llm_config, "profile readiness planning")
    readiness_plan = _json_field(analysis, "readiness_plan")
    try:
        validated = JobReadinessPlan.model_validate(readiness_plan).model_dump()
    except ValidationError as exc:
        raise CareerAgentLLMError(f"profile readiness 输出 schema 校验失败：{exc}") from exc
    return {
        "job_readiness_plan.json": validated,
        "job_readiness_plan.md": _text_field(analysis, "job_readiness_plan_markdown"),
        "llm_meta": analysis["_meta"],
    }


def build_resume_experience_rewrite_output(inputs: CareerInputs) -> dict[str, Any]:
    """Build the Profile resume experience rewrite sub-output."""
    analysis = resume_experience_rewrite_analysis(
        config=inputs.llm_config,
        resume_text=inputs.resume_text,
        experience_text=inputs.experience_text,
        target_role=inputs.target_role,
        assumptions=inputs.assumptions,
    )
    _ensure_llm_used(analysis, inputs.llm_config, "profile resume experience rewrite")
    experience_rewrite = _json_field(analysis, "experience_rewrite")
    try:
        validated = ResumeExperienceRewrite.model_validate(experience_rewrite).model_dump()
    except ValidationError as exc:
        raise CareerAgentLLMError(f"profile rewrite 输出 schema 校验失败：{exc}") from exc
    return {
        "resume_experience_rewrite.json": validated,
        "resume_experience_rewrite.md": _text_field(
            analysis,
            "resume_experience_rewrite_markdown",
        ),
        "llm_meta": analysis["_meta"],
    }


def build_resume_project_analysis_output(inputs: CareerInputs) -> dict[str, Any]:
    """Build the Profile existing-project analysis sub-output."""
    analysis = resume_project_analysis(
        config=inputs.llm_config,
        resume_text=inputs.resume_text,
        target_role=inputs.target_role,
        company_scope=inputs.company_scope,
        assumptions=inputs.assumptions,
    )
    _ensure_llm_used(analysis, inputs.llm_config, "profile resume project analysis")
    project_analysis = _json_field(analysis, "project_analysis")
    try:
        validated = ResumeProjectAnalysis.model_validate(project_analysis).model_dump()
    except ValidationError as exc:
        raise CareerAgentLLMError(f"profile project analysis 输出 schema 校验失败：{exc}") from exc
    return {
        "resume_project_analysis.json": validated,
        "resume_project_analysis.md": _text_field(
            analysis,
            "resume_project_analysis_markdown",
        ),
        "llm_meta": analysis["_meta"],
    }


def build_interview_outputs(inputs: CareerInputs) -> dict[str, Any]:
    """Build two-stage interview preparation outputs with a configured LLM."""
    generated = generate_interview_analysis(inputs)
    validated = validate_interview_analysis(generated["analysis"], generated["question_count"])
    return render_interview_outputs(
        inputs,
        analysis=generated["analysis"],
        questions=validated["questions"],
        concept_sections=validated["concept_sections"],
    )


def generate_interview_analysis(inputs: CareerInputs) -> dict[str, Any]:
    """Generate raw Interview LLM analysis."""
    question_count = _interview_question_count(inputs)
    analysis = interview_llm_analysis(
        config=inputs.llm_config,
        jd=inputs.jd,
        topic=inputs.topic,
        target_role=inputs.target_role,
        question_count=question_count,
        assumptions=inputs.assumptions,
    )
    _ensure_llm_used(analysis, inputs.llm_config, "interview preparation")
    return {"analysis": analysis, "question_count": question_count}


def validate_interview_analysis(
    analysis: dict[str, Any],
    question_count: int,
) -> dict[str, Any]:
    """Validate Interview LLM analysis before rendering reports."""
    questions = _questions_field(analysis, question_count)
    concept_sections = _concept_sections_field(analysis)
    return {"questions": questions, "concept_sections": concept_sections}


def render_interview_outputs(
    inputs: CareerInputs,
    *,
    analysis: dict[str, Any],
    questions: list[dict[str, Any]],
    concept_sections: list[dict[str, Any]],
) -> dict[str, Any]:
    """Render validated Interview analysis into report artifacts."""
    concept_markdown = (
        _format_concept_sections_markdown(concept_sections, inputs)
        if concept_sections
        else _format_concept_explainer_markdown(
            _text_field(analysis, "concept_explainer_markdown"),
            inputs,
        )
    )
    return {
        "questions": questions,
        "concept_explainer.md": concept_markdown,
        "senior_interviewer_questions.md": _format_interview_questions_markdown(questions),
        "answer_checklist.md": _answer_checklist_markdown(analysis, questions, inputs),
        "llm_meta": analysis["_meta"],
    }


def write_project_outputs(
    inputs: CareerInputs,
    out_dir: Path,
    progress_callback: ProjectProgressCallback | None = None,
) -> dict[str, Any]:
    """Write project research reports to disk."""
    outputs = build_project_outputs(inputs, progress_callback=progress_callback)
    for name in ("candidate_projects.md", "resume_project_bullets.md", "project_interview_qa.md"):
        write_text(out_dir / name, outputs[name])
    write_json(out_dir / "github_search_results.json", outputs["github_search_results.json"])
    write_json(out_dir / "github_project_evidence.json", outputs["github_project_evidence.json"])
    write_json(out_dir / "repository_profiles.json", outputs["repository_profiles.json"])
    write_json(out_dir / "project_fit_evaluations.json", outputs["project_fit_evaluations.json"])
    write_json(out_dir / "ranking.json", outputs["ranking.json"])
    return outputs


def write_profile_outputs(inputs: CareerInputs, out_dir: Path) -> dict[str, Any]:
    """Write profile workbench reports to disk."""
    outputs = build_profile_outputs(inputs)
    _remove_legacy_profile_outputs(out_dir)
    for name in (
        "job_readiness_plan.md",
        "resume_experience_rewrite.md",
        "resume_project_analysis.md",
    ):
        if name in outputs:
            write_text(out_dir / name, outputs[name])
    for name in (
        "job_readiness_plan.json",
        "resume_experience_rewrite.json",
        "resume_project_analysis.json",
    ):
        if name in outputs:
            write_json(out_dir / name, outputs[name])
    return outputs


def write_interview_outputs(inputs: CareerInputs, out_dir: Path) -> dict[str, Any]:
    """Write interview preparation reports to disk."""
    outputs = build_interview_outputs(inputs)
    for name in ("concept_explainer.md", "senior_interviewer_questions.md", "answer_checklist.md"):
        write_text(out_dir / name, outputs[name])
    write_json(out_dir / "interview_questions.json", outputs["questions"])
    return outputs


def write_all_outputs(inputs: CareerInputs, out_dir: Path) -> None:
    """Write every Career Copilot report group to disk."""
    write_project_outputs(inputs, out_dir / "project")
    write_profile_outputs(inputs, out_dir / "profile")
    write_interview_outputs(inputs, out_dir / "interview")
    write_text(out_dir / "README.md", _all_index(inputs))


def _ensure_llm_used(analysis: dict[str, Any], config: LLMConfig, module_name: str) -> None:
    meta = analysis.get("_meta", {}) if isinstance(analysis, dict) else {}
    if meta.get("used") is True:
        return
    reason = str(meta.get("reason") or "invalid_llm_result")
    raise CareerAgentLLMError(_llm_required_message(config, module_name, reason))


def _ensure_llm_configured(config: LLMConfig, module_name: str) -> None:
    if config.is_configured:
        return
    _ensure_llm_used({"_meta": {"used": False, "reason": "llm_not_configured"}}, config, module_name)


def _llm_required_message(config: LLMConfig, module_name: str, reason: str) -> str:
    lines = [
        "Career Copilot 现在只保留 API/本地模型驱动的真实分析流程。",
        "离线规则评分、固定项目池和模板问答已经移除，因此没有可用 LLM 时不会生成报告。",
        f"当前模块：{module_name}",
        f"当前配置：provider={config.provider}, model={config.model}, base_url={config.base_url}",
        f"失败原因：{reason}",
    ]
    env_name = API_KEY_ENV.get(config.provider)
    if reason == "llm_not_configured" and env_name:
        lines.extend(
            [
                f"请设置环境变量 {env_name}=你的 API Key，或在命令中传入 --api-key。",
                f"示例：{env_name}=... career-agent interview --jd jd.txt --llm-provider {config.provider} --model {config.model}",
            ]
        )
    elif reason == "llm_not_configured":
        lines.extend(
            [
                "该 provider 通常不需要 API Key，但需要本地 OpenAI-compatible 服务可访问。",
                "请先启动 Ollama/LMStudio，必要时通过 --base-url 覆盖服务地址。",
            ]
        )
    else:
        lines.extend(
            [
                "LLM 请求已发出但失败，说明配置已进入调用阶段；这通常不是单纯缺少 API Key。",
                "请检查网络、模型名、base_url、供应商服务状态和 JSON mode 兼容性。",
                "如果是超时，可尝试增加 --timeout 120，或先换用更快/更小的模型做 smoke test。",
                "如果服务返回 401/invalid_api_key，再检查对应 API Key 是否正确。",
            ]
        )
    lines.append("支持的 provider：" + ", ".join(sorted(SUPPORTED_PROVIDERS)))
    return "\n".join(lines)


def _text_field(analysis: dict[str, Any], key: str) -> str:
    value = analysis.get(key)
    if isinstance(value, str) and value.strip():
        return value
    raise CareerAgentLLMError(f"LLM 返回缺少字段或字段为空：{key}")


def _optional_text_field(analysis: dict[str, Any], key: str) -> str:
    value = analysis.get(key)
    return value.strip() if isinstance(value, str) else ""


def _json_field(analysis: dict[str, Any], key: str) -> Any:
    value = analysis.get(key)
    if value is not None:
        return value
    raise CareerAgentLLMError(f"LLM 返回缺少字段：{key}")


def _profile_mode(mode: str) -> str:
    normalized = str(mode or "all").strip().lower()
    if normalized not in PROFILE_MODES:
        supported = ", ".join(sorted(PROFILE_MODES))
        raise CareerAgentLLMError(f"Unsupported profile mode '{mode}'. Supported: {supported}")
    return normalized


def _interview_question_count(inputs: CareerInputs) -> int:
    return max(1, int(inputs.questions or DEFAULT_QUESTIONS))


def _validated_project_query_plan(analysis: dict[str, Any]) -> dict[str, Any]:
    meta = analysis.get("_meta", {}) if isinstance(analysis, dict) else {}
    validation_errors: list[str] = []
    if not isinstance(analysis, dict) or meta.get("used") is not True:
        validation_errors.append("planner_not_used")
        return {
            "domain": "",
            "search_queries": [],
            "positive_keywords": [],
            "complexity_keywords": [],
            "rationale": "",
            "validation_errors": validation_errors,
            "_meta": meta,
        }

    search_queries = github_search.merge_github_queries(
        deterministic_queries=[],
        llm_queries=_limited_string_list(
            analysis.get("search_queries"),
            max_items=PROJECT_QUERY_PLAN_MAX_QUERIES,
            max_chars=github_search.MAX_GITHUB_QUERY_CHARS,
        ),
        max_queries=PROJECT_QUERY_PLAN_MAX_QUERIES,
    )
    if not search_queries:
        validation_errors.append("missing_valid_search_queries")
    return {
        "domain": _short_text(analysis.get("domain"), PROJECT_QUERY_PLAN_TEXT_CHARS),
        "search_queries": search_queries,
        "positive_keywords": _limited_string_list(
            analysis.get("positive_keywords"),
            max_items=PROJECT_QUERY_PLAN_MAX_KEYWORDS,
            max_chars=80,
        ),
        "complexity_keywords": _limited_string_list(
            analysis.get("complexity_keywords"),
            max_items=PROJECT_QUERY_PLAN_MAX_KEYWORDS,
            max_chars=80,
        ),
        "rationale": _short_text(analysis.get("rationale"), PROJECT_QUERY_PLAN_TEXT_CHARS),
        "validation_errors": validation_errors,
        "_meta": meta,
    }


def _limited_string_list(value: Any, *, max_items: int, max_chars: int) -> list[str]:
    if not isinstance(value, list) or max_items <= 0:
        return []
    items: list[str] = []
    seen: set[str] = set()
    for item in value:
        text = _short_text(item, max_chars)
        if not text:
            continue
        normalized = text.casefold()
        if normalized in seen:
            continue
        seen.add(normalized)
        items.append(text)
        if len(items) >= max_items:
            break
    return items


def _short_text(value: Any, max_chars: int) -> str:
    text = " ".join(str(value or "").split())
    if max_chars <= 0:
        return ""
    return text[:max_chars].strip()


def _validate_project_ranking_urls(
    ranking: Any,
    github_project_evidence: list[dict[str, Any]],
) -> None:
    if not isinstance(ranking, dict):
        raise CareerAgentLLMError("LLM 返回 ranking 必须是 JSON object")
    candidates = ranking.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise CareerAgentLLMError("LLM 返回 ranking.candidates 必须是非空列表")
    allowed_urls = {_github_evidence_url(item) for item in github_project_evidence}
    allowed_urls.discard("")
    for index, candidate in enumerate(candidates, start=1):
        if not isinstance(candidate, dict):
            raise CareerAgentLLMError(f"LLM 返回 ranking.candidates[{index}] 必须是 JSON object")
        repo_url = str(candidate.get("repo_url") or "").strip()
        if repo_url not in allowed_urls:
            raise CareerAgentLLMError(
                "LLM 推荐的 repo_url 不在 GitHub 搜索结果/证据池中："
                f"{repo_url or '<empty>'}。project 模块不会接受编造或未验证仓库。"
            )


def _validate_project_ranking_fit_alignment(
    ranking: Any,
    project_fit_evaluations: list[dict[str, Any]],
) -> None:
    if not isinstance(ranking, dict):
        raise CareerAgentLLMError("LLM 返回 ranking 必须是 JSON object")
    candidates = ranking.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise CareerAgentLLMError("LLM 返回 ranking.candidates 必须是非空列表")
    if not isinstance(project_fit_evaluations, list) or not project_fit_evaluations:
        raise CareerAgentLLMError("LLM 返回 ranking 缺少对应 project_fit_evaluations")
    evaluation_by_url = _fit_evaluations_by_url(project_fit_evaluations)
    for index, candidate in enumerate(candidates, start=1):
        if not isinstance(candidate, dict):
            raise CareerAgentLLMError(f"LLM 返回 ranking.candidates[{index}] 必须是 JSON object")
        repo_url = _normalize_url(str(candidate.get("repo_url") or ""))
        matched_evaluation = evaluation_by_url.get(repo_url)
        if not matched_evaluation:
            raise CareerAgentLLMError(
                "LLM 返回 ranking.candidates 缺少对应 fit evaluation："
                f"{repo_url or '<empty>'}。ranking 必须接上 Repository Fit Evaluator。"
            )
        decision = str(matched_evaluation.get("decision") or "").strip()
        if decision == "reject":
            raise CareerAgentLLMError(
                "LLM 返回 ranking 包含 Fit Evaluator 已判为 reject 的项目："
                f"{repo_url}。project 模块不会把不适合的仓库包装成推荐项目。"
            )


def _validate_project_evidence_refs(
    repository_profiles: Any,
    github_project_evidence: list[dict[str, Any]],
) -> None:
    if not isinstance(repository_profiles, list) or not repository_profiles:
        raise CareerAgentLLMError("LLM 返回 repository_profiles 必须是非空列表")
    allowed_refs = _project_evidence_refs(github_project_evidence)
    for index, profile in enumerate(repository_profiles, start=1):
        if not isinstance(profile, dict):
            raise CareerAgentLLMError(f"LLM 返回 repository_profiles[{index}] 必须是 JSON object")
        refs = profile.get("evidence_refs", [])
        if not isinstance(refs, list):
            raise CareerAgentLLMError(
                f"LLM 返回 repository_profiles[{index}].evidence_refs 必须是列表"
            )
        for ref in refs:
            ref_text = str(ref or "").strip()
            if not ref_text:
                continue
            if ref_text not in allowed_refs:
                raise CareerAgentLLMError(
                    "LLM 引用了不存在的 GitHub evidence："
                    f"{ref_text}。project 模块不会接受未验证证据。"
                )


def _project_evidence_refs(github_project_evidence: list[dict[str, Any]]) -> set[str]:
    refs: set[str] = set()
    for item in github_project_evidence:
        repo_url = _github_evidence_url(item)
        if not repo_url:
            continue
        refs.add(f"repo:{repo_url}")
        repo = item.get("repo")
        if isinstance(repo, dict):
            for field in (
                "name",
                "full_name",
                "description",
                "language",
                "stars",
                "forks",
                "updated_at",
            ):
                if repo.get(field) not in (None, "", []):
                    refs.add(f"metadata:{repo_url}:{field}")
            topics = repo.get("topics")
            if isinstance(topics, list):
                for topic in topics:
                    text = str(topic or "").strip()
                    if text:
                        refs.add(f"topic:{repo_url}:{text}")
        if str(item.get("readme_excerpt") or "").strip():
            refs.add(f"readme:{repo_url}")
        commits = item.get("recent_commits")
        if isinstance(commits, list):
            for commit in commits:
                if not isinstance(commit, dict):
                    continue
                sha = str(commit.get("sha") or "").strip()
                if sha:
                    refs.add(f"commit:{repo_url}:{sha}")
    return refs


def _github_evidence_url(item: dict[str, Any]) -> str:
    repo = item.get("repo") if isinstance(item, dict) else None
    if isinstance(repo, dict):
        return str(repo.get("html_url") or "").strip()
    return str(item.get("html_url") or "").strip() if isinstance(item, dict) else ""


def _github_evidence_urls(github_project_evidence: list[dict[str, Any]]) -> set[str]:
    urls: set[str] = set()
    for item in github_project_evidence:
        repo_url = _github_evidence_url(item)
        if repo_url:
            urls.add(repo_url)
        readme_url = str(item.get("readme_url") or "").strip()
        if readme_url:
            urls.add(readme_url)
        commits = item.get("recent_commits")
        if isinstance(commits, list):
            for commit in commits:
                if isinstance(commit, dict):
                    commit_url = str(commit.get("html_url") or "").strip()
                    if commit_url:
                        urls.add(commit_url)
    return {_normalize_url(url) for url in urls}


def _sanitize_markdown_links(text: str, allowed_urls: set[str]) -> str:
    def markdown_replacement(match: re.Match[str]) -> str:
        label = match.group("label")
        url = match.group("url")
        if _normalize_url(url) in allowed_urls:
            return match.group(0)
        return label

    text = re.sub(
        r"\[(?P<label>[^\]]+)\]\((?P<url>https?://[^)\s]+)\)",
        markdown_replacement,
        text,
    )

    def bare_replacement(match: re.Match[str]) -> str:
        url = match.group(0)
        if _normalize_url(url) in allowed_urls:
            return url
        return "[removed-untrusted-link]"

    return re.sub(r"https?://[^\s)\]>，。；;]+", bare_replacement, text)


def _normalize_url(url: str) -> str:
    return url.strip().rstrip("/")


def _enrich_limit(requested: int, available: int) -> int:
    if available <= 0:
        return 0
    try:
        value = int(requested)
    except (TypeError, ValueError):
        value = DEFAULT_GITHUB_ENRICH_MAX_REPOS
    return max(1, min(value, available))


def _questions_field(analysis: dict[str, Any], expected_count: int) -> list[dict[str, Any]]:
    value = analysis.get("questions")
    try:
        questions = validate_interview_questions(value, expected_count=expected_count)
    except ValueError as exc:
        message = str(exc)
        if "count mismatch" in message:
            raise CareerAgentLLMError(
                f"LLM 返回问题数量不符合要求：期望 {expected_count}，实际 {len(value) if isinstance(value, list) else 0}"
            ) from exc
        raise CareerAgentLLMError(f"interview questions schema 校验失败：{exc}") from exc
    except ValidationError as exc:
        raise CareerAgentLLMError(f"interview questions schema 校验失败：{exc}") from exc
    return [question.model_dump() for question in questions]


def _concept_sections_field(analysis: dict[str, Any]) -> list[dict[str, Any]]:
    value = analysis.get("concept_sections")
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _format_interview_questions_markdown(questions: list[dict[str, Any]]) -> str:
    lines = [
        "# 阶段二：资深面试官高频追问",
        "",
        f"共 {len(questions)} 个问题。",
    ]
    for index, item in enumerate(questions, start=1):
        topic = _string_field(item, "topic")
        title = topic or f"问题 {index}"
        lines.extend(
            [
                "",
                f"## {index}. {title}",
                "",
                f"题目：{_string_field(item, 'question')}",
                "",
                f"考察点：{_string_field(item, 'assessment')}",
                "",
                f"答案：{_string_field(item, 'answer')}",
                "",
                f"追问方向：{_string_field(item, 'follow_up')}",
                "",
                f"踩坑提醒：{_string_field(item, 'pitfall')}",
            ]
        )
    return "\n".join(lines).strip() + "\n"


def _answer_checklist_markdown(
    analysis: dict[str, Any],
    questions: list[dict[str, Any]],
    inputs: CareerInputs,
) -> str:
    checklist = _optional_text_field(analysis, "answer_checklist_markdown")
    if checklist:
        return checklist
    title = "# 模拟面试回答自检" if inputs.topic == MOCK_INTERVIEW_TOPIC else "# 回答自检清单"
    lines = [
        title,
        "",
        "- 先讲清真实经历或概念定义，再说明工程取舍，不要只堆技术名词。",
        "- 每个回答至少补一个实现细节、验证方式、失败处理或边界条件。",
        "- 未在简历、JD 或项目证据中出现的指标、上线效果和个人贡献，不要直接写成已完成事实。",
    ]
    for question in questions[:3]:
        focus = _string_field(question, "assessment")
        if focus:
            lines.append(f"- 回答「{_string_field(question, 'question')}」时重点覆盖：{focus}。")
    return "\n".join(lines).strip() + "\n"


def _format_concept_sections_markdown(
    sections: list[dict[str, Any]], inputs: CareerInputs
) -> str:
    input_points = split_knowledge_points(inputs.topic)
    section_points = [_string_field(section, "knowledge_point") for section in sections]
    subjects = input_points or section_points or ["根据 JD 自动提炼的核心知识点"]
    lines = [
        "# 阶段一：原理与工程精讲",
        "",
        "## 课程定位",
        "",
        f"- 目标岗位：{inputs.target_role}",
        "- 知识点：" + "、".join(subjects),
        "- 使用方式：先按章节理解原理，再把工程实现、失败排查和面试表达整理成自己的项目话术。",
    ]
    for index, section in enumerate(sections, start=1):
        title = _string_field(section, "knowledge_point")
        lines.extend(
            [
                "",
                f"## {index}. {title}",
                "",
                f"### {index}.1 这个知识点是什么，要解决什么问题",
                "",
                f"- 是什么：{_string_value(section.get('overview'))}",
                f"- 解决问题：{_string_value(section.get('problem_solved'))}",
                "",
                f"### {index}.2 在 {inputs.target_role} 相关系统中的位置和作用",
                "",
                _format_course_value(section.get("system_role")),
                "",
                f"### {index}.3 核心原理、关键流程和典型架构",
                "",
                _format_course_values(
                    section.get("core_principles"),
                    section.get("architecture_and_flow"),
                ),
                "",
                f"### {index}.4 与相关概念的区别与联系",
                "",
                _format_course_value(section.get("related_concepts")),
                "",
                f"### {index}.5 工程实现：输入输出、模块拆分、数据流、调用链路",
                "",
                _format_course_value(section.get("implementation")),
                "",
                f"### {index}.6 常见方案、设计模式或伪代码",
                "",
                _format_course_value(section.get("patterns_or_pseudocode")),
                "",
                f"### {index}.7 工程落地难点",
                "",
                _format_course_value(section.get("engineering_challenges")),
                "",
                f"### {index}.8 效果评估指标",
                "",
                _format_course_value(section.get("evaluation")),
                "",
                f"### {index}.9 常见失败场景和排查思路",
                "",
                _format_course_value(section.get("failure_modes")),
                "",
                f"### {index}.10 真实项目或业务场景应用案例",
                "",
                _format_course_value(section.get("project_case")),
                "",
                f"### {index}.11 面试表达话术",
                "",
                _format_course_value(section.get("interview_talk_track")),
            ]
        )
    lines.extend(
        [
            "",
            "## 复习建议",
            "",
            "- 每个知识点先准备一句定义、一段工程流程、一个失败案例。",
            "- 面试回答按“问题背景 -> 方案设计 -> 取舍 -> 评估 -> 失败处理”的顺序组织。",
            "- 如果多个知识点有关联，先讲边界，再讲它们如何在项目中协作。",
        ]
    )
    return "\n".join(lines).strip() + "\n"


def _format_concept_explainer_markdown(content: str, inputs: CareerInputs) -> str:
    topic = (inputs.topic or "").strip()
    subject = topic or "根据 JD 自动提炼的核心知识点"
    question = (
        f"请系统讲解 {subject} 的原理、工程落地方式、常见失败模式，"
        f"并说明在 {inputs.target_role} 面试中应该如何表达。"
    )
    lines = [
        "# 阶段一：原理与工程精讲",
        "",
        "## 学习主题",
        "",
        f"- 知识点：{subject}",
        f"- 目标岗位：{inputs.target_role}",
        "",
        "## 精讲问题",
        "",
        f"题目：{question}",
        "",
        "## 系统答案",
        "",
        f"答案：{content.strip()}",
        "",
        "## 使用建议",
        "",
        "- 先用自己的话复述核心原理。",
        "- 再补一个能落到项目里的工程例子。",
        "- 最后准备失败处理、测试方法、性能/成本权衡。",
    ]
    return "\n".join(lines).strip() + "\n"


def _format_course_value(value: Any) -> str:
    if isinstance(value, list):
        items = [_string_value(item) for item in value]
        items = [item for item in items if item != "未提供"]
        return "\n".join(f"- {item}" for item in items) if items else "未提供"
    if isinstance(value, dict):
        items = []
        for key, item in value.items():
            rendered = _string_value(item)
            if rendered != "未提供":
                items.append(f"- {key}：{rendered}")
        return "\n".join(items) if items else "未提供"
    return _string_value(value)


def _format_course_values(*values: Any) -> str:
    rendered = [_format_course_value(value) for value in values]
    rendered = [value for value in rendered if value != "未提供"]
    return "\n".join(rendered) if rendered else "未提供"


def _string_value(value: Any) -> str:
    if value is None:
        return "未提供"
    if isinstance(value, str):
        return value.strip() or "未提供"
    return str(value).strip() or "未提供"


def _string_field(item: dict[str, Any], key: str) -> str:
    value = item.get(key)
    if value is None:
        return "未提供"
    if isinstance(value, str):
        return value.strip() or "未提供"
    return str(value).strip() or "未提供"


def _assumptions_block(inputs: CareerInputs) -> str:
    lines = [
        f"- 目标岗位：{inputs.target_role}",
        f"- 时间预算：{inputs.time_budget}",
        f"- 运行深度：{inputs.run_depth}",
        f"- 公司范围：{inputs.company_scope}",
        f"- LLM provider：{inputs.llm_config.provider}",
        f"- 模型：{inputs.llm_config.model}",
    ]
    if inputs.assumptions:
        lines.append("- 默认/假设：" + "；".join(inputs.assumptions))
    return "\n".join(lines)


def _all_index(inputs: CareerInputs) -> str:
    return f"""# Career Copilot Agent 输出索引

已按以下配置生成完整报告：
{_assumptions_block(inputs)}

- `project/`：项目研究、候选项目排序、简历项目表达。
- `profile/`：求职准备诊断、简历经历优化、已有项目分析。
- `interview/`：知识点精讲、资深面试官追问、回答清单。
"""


def _remove_legacy_profile_outputs(out_dir: Path) -> None:
    for name in (
        "profile_level.md",
        "target_companies.md",
        "application_strategy.md",
        "profile_scorecard.json",
        "resume_level_analysis.md",
        "resume_project_packaging.md",
        "job_readiness_plan.md",
        "job_readiness_plan.json",
        "resume_experience_rewrite.md",
        "resume_experience_rewrite.json",
        "resume_project_analysis.md",
        "resume_project_analysis.json",
    ):
        (out_dir / name).unlink(missing_ok=True)
