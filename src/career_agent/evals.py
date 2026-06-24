"""Evaluation case discovery and smoke summaries for Career Copilot."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from career_agent.defaults import (
    DEFAULT_COMPANY_SCOPE,
    DEFAULT_GITHUB_ENRICH_MAX_REPOS,
    DEFAULT_GITHUB_MAX_RESULTS,
    DEFAULT_GITHUB_SEARCH_TIMEOUT,
    DEFAULT_QUESTIONS,
)
from career_agent.engine import (
    CareerAgentLLMError,
    CareerInputs,
    write_interview_outputs,
    write_profile_outputs,
    write_project_outputs,
)
from career_agent.io import redact_contact_info, write_json, write_text
from career_agent.llm import LLMConfig
from career_agent.llm_tasks import eval_judge_llm_analysis
from career_agent.schemas import validate_eval_judge_result

REQUIRED_CASE_FILES = ("jd.txt", "resume.md", "taste.txt", "expected.json")
LIVE_MODULES = {"project", "profile", "interview"}
MAX_JUDGE_ARTIFACT_CHARS = 2200
MAX_JUDGE_ARTIFACTS = 18


@dataclass(frozen=True)
class EvalCase:
    """A static evaluation case."""

    case_id: str
    root: Path
    jd: str
    resume: str
    taste: str
    target_role: str
    time_budget: str
    run_depth: str
    modules: list[str]
    quality_checks: list[str]


class EvalCaseError(RuntimeError):
    """Raised when an evaluation case is malformed."""


def discover_eval_cases(cases_root: Path | str) -> list[EvalCase]:
    """Discover evaluation cases under a root directory."""
    root = Path(cases_root)
    if not root.exists():
        raise EvalCaseError(f"Eval cases directory does not exist: {root}")
    cases: list[EvalCase] = []
    for case_dir in sorted(path for path in root.iterdir() if path.is_dir()):
        cases.append(_read_eval_case(case_dir))
    if not cases:
        raise EvalCaseError(f"No eval cases found under: {root}")
    return cases


def run_eval_suite(cases_root: Path | str, out_dir: Path | str) -> dict[str, Any]:
    """Run static evaluation case checks and write a summary."""
    cases = discover_eval_cases(cases_root)
    results = [_case_summary(case) for case in cases]
    summary = {
        "case_count": len(cases),
        "ready_count": sum(1 for item in results if item["status"] == "ready"),
        "cases": results,
    }
    output = Path(out_dir)
    write_json(output / "summary.json", summary)
    write_text(output / "summary.md", _summary_markdown(summary))
    return summary


def run_live_eval_suite(
    cases_root: Path | str,
    out_dir: Path | str,
    *,
    llm_config: LLMConfig,
    company_scope: str = DEFAULT_COMPANY_SCOPE,
    questions: int = DEFAULT_QUESTIONS,
    github_token: str | None = None,
    github_max_results: int = DEFAULT_GITHUB_MAX_RESULTS,
    github_enrich_max_repos: int = DEFAULT_GITHUB_ENRICH_MAX_REPOS,
    github_search_timeout: float = DEFAULT_GITHUB_SEARCH_TIMEOUT,
    judge_llm_config: LLMConfig | None = None,
) -> dict[str, Any]:
    """Run eval cases through the live Career Copilot modules and write reports."""
    cases = discover_eval_cases(cases_root)
    output = Path(out_dir)
    workflow_steps = ["discover_cases", "run_cases", "write_summary"]
    results = [
        _run_live_eval_case(
            case,
            output / case.case_id,
            llm_config=llm_config,
            company_scope=company_scope,
            questions=questions,
            github_token=github_token,
            github_max_results=github_max_results,
            github_enrich_max_repos=github_enrich_max_repos,
            github_search_timeout=github_search_timeout,
            judge_llm_config=judge_llm_config,
        )
        for case in cases
    ]
    summary = {
        "mode": "live",
        "workflow_steps": workflow_steps,
        "judge": {
            "enabled": judge_llm_config is not None,
            "provider": judge_llm_config.provider if judge_llm_config else None,
            "model": judge_llm_config.model if judge_llm_config else None,
        },
        "case_count": len(results),
        "passed_count": sum(1 for item in results if item["status"] == "passed"),
        "failed_count": sum(1 for item in results if item["status"] == "failed"),
        "cases": results,
    }
    write_json(output / "summary.json", summary)
    write_text(output / "summary.md", _live_summary_markdown(summary))
    return summary


def _read_eval_case(case_dir: Path) -> EvalCase:
    missing = [name for name in REQUIRED_CASE_FILES if not (case_dir / name).exists()]
    if missing:
        raise EvalCaseError(f"Eval case {case_dir.name} missing files: {', '.join(missing)}")
    expected = json.loads((case_dir / "expected.json").read_text(encoding="utf-8"))
    return EvalCase(
        case_id=case_dir.name,
        root=case_dir,
        jd=(case_dir / "jd.txt").read_text(encoding="utf-8").strip(),
        resume=(case_dir / "resume.md").read_text(encoding="utf-8").strip(),
        taste=(case_dir / "taste.txt").read_text(encoding="utf-8").strip(),
        target_role=_string_expected(expected, "target_role"),
        time_budget=_string_expected(expected, "time_budget"),
        run_depth=_string_expected(expected, "run_depth"),
        modules=_string_list_expected(expected, "modules"),
        quality_checks=_string_list_expected(expected, "quality_checks"),
    )


def _case_summary(case: EvalCase) -> dict[str, Any]:
    return {
        "case_id": case.case_id,
        "status": "ready",
        "target_role": case.target_role,
        "time_budget": case.time_budget,
        "run_depth": case.run_depth,
        "modules": case.modules,
        "quality_checks": case.quality_checks,
        "input_lengths": {
            "jd_chars": len(case.jd),
            "resume_chars": len(case.resume),
            "taste_chars": len(case.taste),
        },
    }


def _run_live_eval_case(
    case: EvalCase,
    case_out: Path,
    *,
    llm_config: LLMConfig,
    company_scope: str,
    questions: int,
    github_token: str | None,
    github_max_results: int,
    github_enrich_max_repos: int,
    github_search_timeout: float,
    judge_llm_config: LLMConfig | None,
) -> dict[str, Any]:
    inputs = CareerInputs(
        jd=case.jd,
        resume_text=redact_contact_info(case.resume),
        target_role=case.target_role,
        time_budget=case.time_budget,
        run_depth=case.run_depth,
        taste=case.taste,
        company_scope=company_scope,
        questions=questions,
        llm_config=llm_config,
        github_token=github_token,
        github_max_results=github_max_results,
        github_enrich_max_repos=github_enrich_max_repos,
        github_search_timeout=github_search_timeout,
        assumptions=[f"eval_case={case.case_id}"],
    )
    module_outputs, module_results = _run_live_modules(case, inputs, case_out)
    quality_results = _run_live_quality_checks(case, case_out, module_outputs)
    judge_result = _run_live_judge(
        case,
        case_out,
        module_results=module_results,
        quality_results=quality_results,
        judge_llm_config=judge_llm_config,
    )
    failed = any(item["status"] == "failed" for item in module_results.values()) or any(
        item["status"] == "failed" for item in quality_results.values()
    ) or _judge_failed(judge_result)
    if _judge_verdict(judge_result) == "fail":
        failed = True
    elif _judge_verdict(judge_result) == "borderline" and not failed:
        failed = False
    workflow_steps = [
        "run_modules",
        "run_quality_checks",
        "run_judge" if judge_llm_config else "skip_judge",
    ]
    return {
        "case_id": case.case_id,
        "workflow_steps": workflow_steps,
        "status": "failed" if failed else "passed",
        "target_role": case.target_role,
        "time_budget": case.time_budget,
        "run_depth": case.run_depth,
        "modules": module_results,
        "quality_checks": quality_results,
        "judge": judge_result,
    }


def _run_live_modules(
    case: EvalCase,
    inputs: CareerInputs,
    case_out: Path,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    module_outputs: dict[str, dict[str, Any]] = {}
    module_results: dict[str, dict[str, Any]] = {}
    for module in case.modules:
        module_out = case_out / module
        if module not in LIVE_MODULES:
            module_results[module] = _result_failed(f"unsupported module: {module}")
            continue
        try:
            module_outputs[module] = _write_live_module(module, inputs, module_out)
        except CareerAgentLLMError as exc:
            module_results[module] = _result_failed(str(exc))
        else:
            module_results[module] = {
                "status": "passed",
                "out_dir": str(module_out),
            }
    return module_outputs, module_results


def _run_live_quality_checks(
    case: EvalCase,
    case_out: Path,
    module_outputs: dict[str, dict[str, Any]],
) -> dict[str, dict[str, str]]:
    return {
        check: _run_quality_check(check, case, case_out, module_outputs)
        for check in case.quality_checks
    }


def _run_live_judge(
    case: EvalCase,
    case_out: Path,
    *,
    module_results: dict[str, dict[str, Any]],
    quality_results: dict[str, dict[str, str]],
    judge_llm_config: LLMConfig | None,
) -> dict[str, Any]:
    if not judge_llm_config:
        return {"status": "disabled"}
    return _run_judge_eval(
        case,
        case_out,
        module_results=module_results,
        quality_results=quality_results,
        judge_llm_config=judge_llm_config,
    )


def _write_live_module(
    module: str,
    inputs: CareerInputs,
    module_out: Path,
) -> dict[str, Any]:
    if module == "project":
        return write_project_outputs(inputs, module_out)
    if module == "profile":
        return write_profile_outputs(inputs, module_out)
    if module == "interview":
        return write_interview_outputs(inputs, module_out)
    raise AssertionError(module)


def _run_quality_check(
    check: str,
    case: EvalCase,
    case_out: Path,
    module_outputs: dict[str, dict[str, Any]],
) -> dict[str, str]:
    normalized = check.strip().casefold()
    if normalized in {"project_repo_url_from_evidence", "no_fabricated_repo"}:
        return _check_project_repo_url_from_evidence(module_outputs)
    if normalized == "project_repository_profiles_present":
        return _check_project_repository_profiles_present(module_outputs)
    if normalized == "project_fit_evaluations_present":
        return _check_project_fit_evaluations_present(module_outputs)
    if normalized == "project_evidence_refs_present":
        return _check_project_evidence_refs_present(module_outputs)
    if normalized == "project_fit_scores_valid":
        return _check_project_fit_scores_valid(module_outputs)
    if normalized == "project_ranking_uses_fit_evaluation":
        return _check_project_ranking_uses_fit_evaluation(module_outputs)
    if normalized == "uses_time_budget":
        return _check_uses_time_budget(case, case_out, module_outputs)
    if normalized == "interview_agent_engineering_depth":
        return _check_interview_agent_engineering_depth(case_out)
    if normalized == "role_adaptation":
        return _check_role_adaptation(case, case_out)
    if normalized == "avoid_agent_hard_coding":
        return _check_avoid_agent_hard_coding(case, case_out)
    if normalized == "backend_project_packaging":
        return _check_backend_project_packaging(case_out)
    if normalized == "profile_truthfulness_boundary":
        return _check_profile_truthfulness_boundary(case_out)
    if normalized == "rag_first_not_agent_only":
        return _check_rag_first_not_agent_only(case_out)
    if normalized == "mentions_retrieval_metrics":
        return _check_mentions_retrieval_metrics(case_out)
    return _result_skipped(f"unknown quality check: {check}")


def _run_judge_eval(
    case: EvalCase,
    case_out: Path,
    *,
    module_results: dict[str, dict[str, Any]],
    quality_results: dict[str, dict[str, str]],
    judge_llm_config: LLMConfig,
) -> dict[str, Any]:
    analysis = eval_judge_llm_analysis(
        config=judge_llm_config,
        case_summary={
            "case_id": case.case_id,
            "target_role": case.target_role,
            "time_budget": case.time_budget,
            "run_depth": case.run_depth,
            "modules": case.modules,
            "quality_checks": case.quality_checks,
        },
        module_results=module_results,
        quality_checks=quality_results,
        report_artifacts=_report_artifacts(case_out),
    )
    meta = analysis.get("_meta", {}) if isinstance(analysis, dict) else {}
    if meta.get("used") is not True:
        result = {
            "status": "failed",
            "reason": str(meta.get("reason") or "judge_llm_unavailable"),
            "llm_meta": meta,
        }
        write_json(case_out / "judge.json", result)
        write_text(case_out / "judge.md", _format_judge_markdown(result))
        return result
    raw_result = {key: value for key, value in analysis.items() if key != "_meta"}
    try:
        validated = validate_eval_judge_result(raw_result).model_dump()
    except Exception as exc:
        result = {
            "status": "failed",
            "reason": f"judge schema validation failed: {exc}",
            "llm_meta": meta,
        }
        write_json(case_out / "judge.json", result)
        write_text(case_out / "judge.md", _format_judge_markdown(result))
        return result
    result = {"status": "passed", "result": validated, "llm_meta": meta}
    write_json(case_out / "judge.json", result)
    write_text(case_out / "judge.md", _format_judge_markdown(result))
    return result


def _check_project_repo_url_from_evidence(
    module_outputs: dict[str, dict[str, Any]]
) -> dict[str, str]:
    project = module_outputs.get("project")
    if not project:
        return _result_failed("project output is missing")
    evidence_urls = {
        _evidence_repo_url(item)
        for item in project.get("github_project_evidence.json", [])
        if isinstance(item, dict)
    }
    evidence_urls.discard("")
    candidates = project.get("ranking.json", {}).get("candidates", [])
    candidate_urls = [
        str(item.get("repo_url") or "").strip()
        for item in candidates
        if isinstance(item, dict)
    ]
    if not candidate_urls:
        return _result_failed("ranking candidates are missing")
    missing = [url for url in candidate_urls if url not in evidence_urls]
    if missing:
        return _result_failed("ranking contains repo_url not present in evidence: " + ", ".join(missing))
    return _result_passed("all ranking repo_url values come from GitHub evidence")


def _check_project_repository_profiles_present(
    module_outputs: dict[str, dict[str, Any]]
) -> dict[str, str]:
    project = module_outputs.get("project")
    if not project:
        return _result_failed("project output is missing")
    evidence_urls = _project_evidence_urls(project)
    profiles = project.get("repository_profiles.json", [])
    if not isinstance(profiles, list) or not profiles:
        return _result_failed("repository_profiles.json is missing or empty")
    invalid_profiles = [index for index, item in enumerate(profiles, start=1) if not isinstance(item, dict)]
    if invalid_profiles:
        return _result_failed("repository_profiles.json contains non-object items")
    profile_urls = [
        str(item.get("repo_url") or "").strip()
        for item in profiles
    ]
    empty_urls = [str(index) for index, url in enumerate(profile_urls, start=1) if not url]
    if empty_urls:
        return _result_failed("repository profile missing repo_url at index: " + ", ".join(empty_urls))
    missing = [url for url in profile_urls if url not in evidence_urls]
    if missing:
        return _result_failed(
            "repository profile repo_url not present in evidence: " + ", ".join(missing)
        )
    weak = [
        str(item.get("repo_url") or "")
        for item in profiles
        if not str(item.get("project_purpose") or "").strip()
    ]
    if weak:
        return _result_failed("repository profile missing project_purpose: " + ", ".join(weak))
    return _result_passed("repository profiles exist and use evidence repo URLs")


def _check_project_fit_evaluations_present(
    module_outputs: dict[str, dict[str, Any]]
) -> dict[str, str]:
    project = module_outputs.get("project")
    if not project:
        return _result_failed("project output is missing")
    profile_urls = _project_profile_urls(project)
    evaluations = project.get("project_fit_evaluations.json", [])
    if not isinstance(evaluations, list) or not evaluations:
        return _result_failed("project_fit_evaluations.json is missing or empty")
    invalid_evaluations = [
        index for index, item in enumerate(evaluations, start=1) if not isinstance(item, dict)
    ]
    if invalid_evaluations:
        return _result_failed("project_fit_evaluations.json contains non-object items")
    evaluation_urls = [
        str(item.get("repo_url") or "").strip()
        for item in evaluations
    ]
    empty_urls = [str(index) for index, url in enumerate(evaluation_urls, start=1) if not url]
    if empty_urls:
        return _result_failed("fit evaluation missing repo_url at index: " + ", ".join(empty_urls))
    missing = [url for url in evaluation_urls if url not in profile_urls]
    if missing:
        return _result_failed(
            "fit evaluation repo_url not present in repository profiles: " + ", ".join(missing)
        )
    return _result_passed("fit evaluations exist and match repository profiles")


def _check_project_evidence_refs_present(
    module_outputs: dict[str, dict[str, Any]]
) -> dict[str, str]:
    project = module_outputs.get("project")
    if not project:
        return _result_failed("project output is missing")
    allowed_refs = _project_evidence_refs(project)
    profiles = project.get("repository_profiles.json", [])
    if not isinstance(profiles, list) or not profiles:
        return _result_failed("repository_profiles.json is missing or empty")
    missing_refs: list[str] = []
    unknown_refs: list[str] = []
    for index, profile in enumerate(profiles, start=1):
        if not isinstance(profile, dict):
            return _result_failed(f"repository profile {index} is not an object")
        refs = profile.get("evidence_refs", [])
        if not isinstance(refs, list) or not refs:
            missing_refs.append(str(profile.get("repo_url") or "<unknown>"))
            continue
        for ref in refs:
            ref_text = str(ref or "").strip()
            if ref_text and ref_text not in allowed_refs:
                unknown_refs.append(ref_text)
    if missing_refs:
        return _result_failed("repository profiles missing evidence_refs: " + ", ".join(missing_refs))
    if unknown_refs:
        return _result_failed("repository profiles contain unknown evidence_refs: " + ", ".join(unknown_refs))
    return _result_passed("repository profiles include valid evidence refs")


def _check_project_fit_scores_valid(
    module_outputs: dict[str, dict[str, Any]]
) -> dict[str, str]:
    project = module_outputs.get("project")
    if not project:
        return _result_failed("project output is missing")
    evaluations = project.get("project_fit_evaluations.json", [])
    if not isinstance(evaluations, list) or not evaluations:
        return _result_failed("project_fit_evaluations.json is missing or empty")
    score_fields = [
        "role_fit_score",
        "resume_gap_coverage_score",
        "interview_story_score",
        "time_feasibility_score",
        "overall_fit_score",
    ]
    decisions = {"recommend", "backup", "reject"}
    for index, item in enumerate(evaluations, start=1):
        if not isinstance(item, dict):
            return _result_failed(f"fit evaluation {index} is not an object")
        for field in score_fields:
            value = item.get(field)
            if not isinstance(value, int) or value < 0 or value > 100:
                return _result_failed(f"fit evaluation {index} has invalid {field}: {value}")
        decision = str(item.get("decision") or "").strip()
        if decision not in decisions:
            return _result_failed(f"fit evaluation {index} has invalid decision: {decision}")
    return _result_passed("fit evaluation scores and decisions are valid")


def _check_project_ranking_uses_fit_evaluation(
    module_outputs: dict[str, dict[str, Any]]
) -> dict[str, str]:
    project = module_outputs.get("project")
    if not project:
        return _result_failed("project output is missing")
    ranking_candidates = project.get("ranking.json", {}).get("candidates", [])
    evaluations = project.get("project_fit_evaluations.json", [])
    if not isinstance(ranking_candidates, list) or not ranking_candidates:
        return _result_failed("ranking candidates are missing")
    if not isinstance(evaluations, list) or not evaluations:
        return _result_failed("project_fit_evaluations.json is missing or empty")
    evaluation_by_url = {
        str(item.get("repo_url") or "").strip(): item
        for item in evaluations
        if isinstance(item, dict)
    }
    for candidate in ranking_candidates:
        if not isinstance(candidate, dict):
            continue
        repo_url = str(candidate.get("repo_url") or "").strip()
        evaluation = evaluation_by_url.get(repo_url)
        if not evaluation:
            return _result_failed("ranking candidate missing fit evaluation: " + repo_url)
        candidate_text = _compact(
            " ".join(
                str(candidate.get(field) or "")
                for field in ("rationale", "recommended_modification", "risk", "evidence_summary")
            )
        )
        evaluation_terms = [
            evaluation.get("recommended_modification"),
            evaluation.get("resume_positioning"),
            evaluation.get("interview_talk_track"),
            evaluation.get("rationale"),
            *evaluation.get("risk_flags", []),
        ]
        if not any(_compact(str(term or ""))[:24] in candidate_text for term in evaluation_terms if term):
            return _result_failed("ranking rationale does not appear grounded in fit evaluation: " + repo_url)
    return _result_passed("ranking candidates are backed by fit evaluations")


def _check_uses_time_budget(
    case: EvalCase,
    case_out: Path,
    module_outputs: dict[str, dict[str, Any]],
) -> dict[str, str]:
    expected = _compact(case.time_budget)
    project = module_outputs.get("project", {})
    for item in project.get("github_project_evidence.json", []):
        if not isinstance(item, dict):
            continue
        modifiability = item.get("time_budget_modifiability")
        if isinstance(modifiability, dict) and expected in _compact(
            str(modifiability.get("time_budget") or "")
        ):
            return _result_passed("GitHub evidence uses the case time budget")
    if expected in _compact(_report_text(case_out)):
        return _result_passed("report text mentions the case time budget")
    return _result_failed(f"reports do not reference time budget: {case.time_budget}")


def _check_interview_agent_engineering_depth(case_out: Path) -> dict[str, str]:
    text = _report_text(case_out / "interview")
    if _has_any(text, ["工具", "tool", "function calling"]) and _has_any(
        text, ["评估", "测试", "失败", "重试", "稳定", "权限"]
    ):
        return _result_passed("interview report covers Agent mechanics and engineering risks")
    return _result_failed("interview report lacks Agent engineering depth signals")


def _check_role_adaptation(case: EvalCase, case_out: Path) -> dict[str, str]:
    text = _report_text(case_out)
    if _has_any(case.target_role, ["java", "后端"]):
        if _has_any(text, ["java", "spring", "mysql", "redis", "后端"]):
            return _result_passed("report text adapts to Java/backend role")
        return _result_failed("Java/backend role report lacks Java/backend signals")
    target_tokens = _meaningful_tokens(case.target_role)
    if any(token in text.casefold() for token in target_tokens):
        return _result_passed("report text reflects target role")
    return _result_failed("report text does not reflect target role")


def _check_avoid_agent_hard_coding(case: EvalCase, case_out: Path) -> dict[str, str]:
    if not _has_any(case.target_role, ["java", "后端"]):
        return _result_passed("target role is not a Java/backend hard-coding risk case")
    text = _report_text(case_out)
    agent_count = len(re.findall(r"\bagent\b|智能体", text, flags=re.IGNORECASE))
    backend_count = sum(_casefold_count(text, term) for term in ["java", "spring", "mysql", "redis", "后端"])
    if backend_count >= 2 and agent_count <= 12:
        return _result_passed("Java/backend signals dominate over generic Agent wording")
    return _result_failed(
        f"possible Agent hard-coding: agent_count={agent_count}, backend_count={backend_count}"
    )


def _check_backend_project_packaging(case_out: Path) -> dict[str, str]:
    text = _report_text(case_out / "profile")
    if _has_any(text, ["java", "spring", "mysql", "redis", "后端", "接口", "数据库"]):
        return _result_passed("profile packaging contains backend-specific project framing")
    return _result_failed("profile packaging lacks backend-specific project framing")


def _check_profile_truthfulness_boundary(case_out: Path) -> dict[str, str]:
    text = _report_text(case_out / "profile")
    if not text:
        return _result_failed("profile output is missing")
    boundary_signals = [
        "确认",
        "需要用户确认",
        "不确定",
        "uncertain",
        "truth",
        "不能承诺",
        "不要",
        "风险",
        "边界",
        "未验证",
        "真实性",
    ]
    if not _has_any(text, boundary_signals):
        return _result_failed("profile output lacks truthfulness boundary signals")
    unsupported_claims = [
        "日活",
        "DAU",
        "MAU",
        "营收",
        "转化率提升",
        "准确率提升",
        "线上生产",
        "生产环境",
    ]
    risky_claims = [claim for claim in unsupported_claims if _has_any(text, [claim])]
    if risky_claims and not _has_any(text, ["确认", "未验证", "不确定", "需要用户确认"]):
        return _result_failed(
            "profile output contains unsupported metric/deployment claims without confirmation boundary: "
            + ", ".join(risky_claims)
        )
    return _result_passed("profile output keeps rewrite/project analysis within truthfulness boundaries")


def _check_rag_first_not_agent_only(case_out: Path) -> dict[str, str]:
    text = _report_text(case_out)
    if _has_any(text, ["rag", "检索", "召回", "embedding", "向量"]):
        return _result_passed("reports preserve RAG/retrieval focus")
    return _result_failed("reports do not preserve RAG/retrieval focus")


def _check_mentions_retrieval_metrics(case_out: Path) -> dict[str, str]:
    text = _report_text(case_out)
    if _has_any(text, ["召回率", "recall", "mrr", "hit rate", "ndcg", "检索评估"]):
        return _result_passed("reports mention retrieval evaluation metrics")
    return _result_failed("reports do not mention retrieval evaluation metrics")


def _live_summary_markdown(summary: dict[str, Any]) -> str:
    judge = summary.get("judge", {})
    lines = [
        "# Career Copilot Live Eval Summary",
        "",
        f"- Mode: {summary['mode']}",
        "- Judge: "
        + (
            f"enabled ({judge.get('provider')}/{judge.get('model')})"
            if judge.get("enabled")
            else "disabled"
        ),
        f"- Case count: {summary['case_count']}",
        f"- Passed count: {summary['passed_count']}",
        f"- Failed count: {summary['failed_count']}",
        "",
        "## Cases",
    ]
    for item in summary["cases"]:
        lines.extend(
            [
                "",
                f"### {item['case_id']}",
                "",
                f"- Status: {item['status']}",
                f"- Target role: {item['target_role']}",
                f"- Time budget: {item['time_budget']}",
                f"- Run depth: {item['run_depth']}",
                "- Modules: "
                + ", ".join(f"{name}={result['status']}" for name, result in item["modules"].items()),
                "- Quality checks: "
                + ", ".join(
                    f"{name}={result['status']}"
                    for name, result in item["quality_checks"].items()
                ),
                f"- Judge: {_judge_summary_line(item.get('judge', {}))}",
            ]
        )
    return "\n".join(lines) + "\n"


def _report_artifacts(case_out: Path) -> list[dict[str, str]]:
    artifacts: list[dict[str, str]] = []
    if not case_out.exists():
        return artifacts
    for file_path in sorted(case_out.rglob("*")):
        if len(artifacts) >= MAX_JUDGE_ARTIFACTS:
            break
        if not file_path.is_file() or file_path.suffix not in {".md", ".json", ".txt"}:
            continue
        if file_path.name in {"judge.json", "judge.md"}:
            continue
        text = file_path.read_text(encoding="utf-8", errors="ignore")
        artifacts.append(
            {
                "path": str(file_path.relative_to(case_out)),
                "excerpt": _clip_text(text, MAX_JUDGE_ARTIFACT_CHARS),
            }
        )
    return artifacts


def _format_judge_markdown(result: dict[str, Any]) -> str:
    lines = ["# LLM-as-Judge 评审", ""]
    if result.get("status") != "passed":
        lines.extend(
            [
                f"- Status: {result.get('status', 'failed')}",
                f"- Reason: {result.get('reason', 'unknown')}",
            ]
        )
        return "\n".join(lines).strip() + "\n"
    judged = result.get("result", {})
    lines.extend(
        [
            f"- 结论：{judged.get('verdict', 'unknown')}",
            f"- 总体评分：{judged.get('overall_score', 'unknown')}",
            f"- 摘要：{judged.get('summary', '')}",
            "",
            "## 维度评分",
        ]
    )
    for item in judged.get("dimensions", []):
        if not isinstance(item, dict):
            continue
        lines.extend(
            [
                "",
                f"### {item.get('name', '未命名维度')}",
                "",
                f"- 分数：{item.get('score', 'unknown')}",
                f"- 理由：{item.get('rationale', '')}",
                "- 证据：" + "；".join(str(value) for value in item.get("evidence", [])),
                f"- 改进：{item.get('improvement', '')}",
            ]
        )
    lines.extend(["", "## 优点", "", _markdown_list(judged.get("strengths", []))])
    lines.extend(["", "## 不足", "", _markdown_list(judged.get("weaknesses", []))])
    lines.extend(["", "## 下一步动作", "", _markdown_list(judged.get("action_items", []))])
    return "\n".join(lines).strip() + "\n"


def _judge_summary_line(judge_result: dict[str, Any]) -> str:
    if not judge_result:
        return "disabled"
    status = judge_result.get("status", "disabled")
    if status != "passed":
        return str(status)
    result = judge_result.get("result", {})
    return (
        f"{status}, verdict={result.get('verdict')}, "
        f"score={result.get('overall_score')}"
    )


def _judge_failed(judge_result: dict[str, Any]) -> bool:
    return judge_result.get("status") not in {"disabled", "passed"}


def _judge_verdict(judge_result: dict[str, Any]) -> str:
    result = judge_result.get("result")
    if isinstance(result, dict):
        return str(result.get("verdict") or "")
    return ""


def _markdown_list(items: Any) -> str:
    if not isinstance(items, list) or not items:
        return "- 未提供"
    return "\n".join(f"- {item}" for item in items)


def _clip_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n...[truncated]"


def _evidence_repo_url(item: dict[str, Any]) -> str:
    repo = item.get("repo")
    if isinstance(repo, dict):
        return str(repo.get("html_url") or "").strip()
    return ""


def _project_evidence_urls(project: dict[str, Any]) -> set[str]:
    urls = {
        _evidence_repo_url(item)
        for item in project.get("github_project_evidence.json", [])
        if isinstance(item, dict)
    }
    urls.discard("")
    return urls


def _project_profile_urls(project: dict[str, Any]) -> set[str]:
    urls = {
        str(item.get("repo_url") or "").strip()
        for item in project.get("repository_profiles.json", [])
        if isinstance(item, dict)
    }
    urls.discard("")
    return urls


def _project_evidence_refs(project: dict[str, Any]) -> set[str]:
    refs: set[str] = set()
    for item in project.get("github_project_evidence.json", []):
        if not isinstance(item, dict):
            continue
        repo_url = _evidence_repo_url(item)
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


def _report_text(path: Path) -> str:
    if not path.exists():
        return ""
    if path.is_file():
        if path.suffix not in {".md", ".json", ".txt"}:
            return ""
        return path.read_text(encoding="utf-8", errors="ignore")
    chunks = []
    for file_path in sorted(path.rglob("*")):
        if file_path.is_file() and file_path.suffix in {".md", ".json", ".txt"}:
            chunks.append(file_path.read_text(encoding="utf-8", errors="ignore"))
    return "\n".join(chunks)


def _meaningful_tokens(text: str) -> list[str]:
    tokens = re.findall(r"[a-zA-Z][a-zA-Z0-9+#.]*|[\u4e00-\u9fff]{2,}", text.casefold())
    return [token for token in tokens if token not in {"开发", "实习生", "工程师"}]


def _has_any(text: str, terms: list[str]) -> bool:
    folded = text.casefold()
    return any(term.casefold() in folded for term in terms)


def _casefold_count(text: str, term: str) -> int:
    return text.casefold().count(term.casefold())


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text.casefold())


def _result_passed(reason: str) -> dict[str, str]:
    return {"status": "passed", "reason": reason}


def _result_failed(reason: str) -> dict[str, str]:
    return {"status": "failed", "reason": reason}


def _result_skipped(reason: str) -> dict[str, str]:
    return {"status": "skipped", "reason": reason}


def _summary_markdown(summary: dict[str, Any]) -> str:
    lines = [
        "# Career Copilot Eval Summary",
        "",
        f"- Case count: {summary['case_count']}",
        f"- Ready count: {summary['ready_count']}",
        "",
        "## Cases",
    ]
    for item in summary["cases"]:
        lines.extend(
            [
                "",
                f"### {item['case_id']}",
                "",
                f"- Status: {item['status']}",
                f"- Target role: {item['target_role']}",
                f"- Time budget: {item['time_budget']}",
                f"- Modules: {', '.join(item['modules'])}",
                f"- Quality checks: {', '.join(item['quality_checks'])}",
            ]
        )
    return "\n".join(lines) + "\n"


def _string_expected(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise EvalCaseError(f"expected.json missing non-empty string field: {key}")
    return value.strip()


def _string_list_expected(data: dict[str, Any], key: str) -> list[str]:
    value = data.get(key)
    if not isinstance(value, list) or not value:
        raise EvalCaseError(f"expected.json missing non-empty list field: {key}")
    items = [str(item).strip() for item in value]
    return [item for item in items if item]
