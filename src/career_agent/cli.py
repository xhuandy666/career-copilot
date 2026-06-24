"""Command line interface for Career Copilot Agent."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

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
from career_agent.engine import (
    CareerAgentLLMError,
    CareerInputs,
    write_all_outputs,
    write_interview_outputs,
    write_profile_outputs,
    write_project_outputs,
)
from career_agent.evals import EvalCaseError, run_eval_suite, run_live_eval_suite
from career_agent.io import (
    InputReadError,
    extract_resume_text,
    read_json_or_text,
    read_text_or_literal,
    redact_contact_info,
    write_json,
)
from career_agent.llm import LLMConfig
from career_agent.storage import CareerAgentStore, RunRecord, artifact_paths


def build_parser() -> argparse.ArgumentParser:
    """Build the Career Copilot CLI parser."""
    parser = argparse.ArgumentParser(prog="career-agent", description="Career Copilot Agent")
    subparsers = parser.add_subparsers(dest="command", required=True)

    project = subparsers.add_parser("project", help="Generate project research reports")
    _add_common(project)
    project.add_argument("--out", default="reports/project")

    profile = subparsers.add_parser("profile", help="Run profile readiness and resume optimization")
    _add_common(profile)
    profile.add_argument(
        "--profile-mode",
        choices=["all", "readiness", "rewrite", "projects"],
        default="all",
        help="Profile workbench capability to run",
    )
    profile.add_argument(
        "--experience",
        help="Path or literal resume experience text for resume experience rewrite",
    )
    profile.add_argument("--out", default="reports/profile")

    interview = subparsers.add_parser("interview", help="Generate interview preparation pack")
    _add_common(interview)
    interview.add_argument("--out", default="reports/interview")

    all_cmd = subparsers.add_parser("all", help="Run project, profile, and interview modules")
    _add_common(all_cmd)
    all_cmd.add_argument("--out", default="reports/all")

    evals = subparsers.add_parser("evals", help="Run static evaluation case checks")
    evals.add_argument("--cases", default="evals/cases")
    evals.add_argument("--out", default="reports/evals")
    _add_history_options(evals)

    evals_run = subparsers.add_parser("evals-run", help="Run live module eval cases")
    _add_eval_run(evals_run)

    history = subparsers.add_parser("history", help="Inspect local run history")
    history_subparsers = history.add_subparsers(dest="history_command", required=True)
    history_list = history_subparsers.add_parser("list", help="List recent runs")
    history_list.add_argument("--limit", type=int, default=20)
    _add_history_db_option(history_list)
    history_latest = history_subparsers.add_parser("latest", help="Show latest run")
    _add_history_db_option(history_latest)
    history_show = history_subparsers.add_parser("show", help="Show one run")
    history_show.add_argument("run_id")
    _add_history_db_option(history_show)
    history_delete = history_subparsers.add_parser("delete", help="Delete one run")
    history_delete.add_argument("run_id")
    _add_history_db_option(history_delete)
    history_clear = history_subparsers.add_parser("clear", help="Delete all run history")
    history_clear.add_argument("--yes", action="store_true")
    _add_history_db_option(history_clear)
    history_export = history_subparsers.add_parser("export", help="Export local history as JSON")
    history_export.add_argument("--out", required=True)
    _add_history_db_option(history_export)

    prefs = subparsers.add_parser("prefs", help="Manage reusable local preferences")
    prefs_subparsers = prefs.add_subparsers(dest="prefs_command", required=True)
    prefs_list = prefs_subparsers.add_parser("list", help="List preferences")
    _add_history_db_option(prefs_list)
    prefs_set = prefs_subparsers.add_parser("set", help="Set one preference")
    prefs_set.add_argument("key")
    prefs_set.add_argument("value")
    _add_history_db_option(prefs_set)
    prefs_unset = prefs_subparsers.add_parser("unset", help="Unset one preference")
    prefs_unset.add_argument("key")
    _add_history_db_option(prefs_unset)
    prefs_clear = prefs_subparsers.add_parser("clear", help="Clear all preferences")
    prefs_clear.add_argument("--yes", action="store_true")
    _add_history_db_option(prefs_clear)

    rerun = subparsers.add_parser("rerun", help="Replay a previous core module run")
    rerun.add_argument("run_id")
    rerun.add_argument("--out", default=None)
    _add_rerun_args(rerun)
    return parser


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--jd", help="Path to JD text file or literal JD text")
    parser.add_argument("--resume", help="Path to resume .md/.txt/.pdf/.docx or literal text")
    parser.add_argument("--profile", help="Path to additional profile text or literal text")
    parser.add_argument("--topic", help="Interview topic override")
    parser.add_argument("--target-role", default=None)
    parser.add_argument("--time-budget", default=None)
    parser.add_argument("--run-depth", default=None)
    parser.add_argument("--taste", help="Taste text, JSON string, or JSON file")
    parser.add_argument("--company-scope", default=None)
    parser.add_argument("--questions", type=int, default=None)
    parser.add_argument("--llm-provider", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--api-key-stdin", action="store_true")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--temperature", type=float, default=None)
    parser.add_argument("--max-tokens", type=int, default=None)
    parser.add_argument("--timeout", type=float, default=None)
    parser.add_argument("--use-tool-calling", action="store_true")
    parser.add_argument("--no-json-mode", action="store_true")
    parser.add_argument("--fallback-provider", default=None)
    parser.add_argument("--github-token", default=None)
    parser.add_argument("--github-token-stdin", action="store_true")
    parser.add_argument("--github-max-results", type=int, default=None)
    parser.add_argument("--github-enrich-max-repos", type=int, default=None)
    parser.add_argument("--github-search-timeout", type=float, default=None)
    parser.add_argument("--allow-default-inputs", action="store_true")
    parser.add_argument("--no-redact-pii", action="store_true")
    parser.add_argument("--allow-remote-pii", dest="no_redact_pii", action="store_true")
    _add_history_options(parser)


def _add_eval_run(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--cases", default="evals/cases")
    parser.add_argument("--out", default="reports/evals-run")
    parser.add_argument("--company-scope", default=None)
    parser.add_argument("--questions", type=int, default=None)
    parser.add_argument("--llm-provider", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--api-key-stdin", action="store_true")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--temperature", type=float, default=None)
    parser.add_argument("--max-tokens", type=int, default=None)
    parser.add_argument("--timeout", type=float, default=None)
    parser.add_argument("--use-tool-calling", action="store_true")
    parser.add_argument("--no-json-mode", action="store_true")
    parser.add_argument("--fallback-provider", default=None)
    parser.add_argument("--github-token", default=None)
    parser.add_argument("--github-token-stdin", action="store_true")
    parser.add_argument("--github-max-results", type=int, default=None)
    parser.add_argument("--github-enrich-max-repos", type=int, default=None)
    parser.add_argument("--github-search-timeout", type=float, default=None)
    _add_judge_args(parser)
    _add_history_options(parser)


def _add_rerun_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--jd", help="Override replayed JD path/text")
    parser.add_argument("--resume", help="Override replayed resume path/text")
    parser.add_argument("--profile", help="Override replayed profile path/text")
    parser.add_argument("--topic", help="Override replayed interview topic")
    parser.add_argument("--target-role", default=None)
    parser.add_argument("--time-budget", default=None)
    parser.add_argument("--run-depth", default=None)
    parser.add_argument("--taste", help="Override replayed taste text, JSON string, or JSON file")
    parser.add_argument("--company-scope", default=None)
    parser.add_argument("--questions", type=int, default=None)
    parser.add_argument("--llm-provider", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--api-key-stdin", action="store_true")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--temperature", type=float, default=None)
    parser.add_argument("--max-tokens", type=int, default=None)
    parser.add_argument("--timeout", type=float, default=None)
    parser.add_argument("--use-tool-calling", action="store_true")
    parser.add_argument("--no-json-mode", action="store_true")
    parser.add_argument("--fallback-provider", default=None)
    parser.add_argument("--github-token", default=None)
    parser.add_argument("--github-token-stdin", action="store_true")
    parser.add_argument("--github-max-results", type=int, default=None)
    parser.add_argument("--github-enrich-max-repos", type=int, default=None)
    parser.add_argument("--github-search-timeout", type=float, default=None)
    parser.add_argument("--allow-default-inputs", action="store_true")
    parser.add_argument("--no-redact-pii", action="store_true")
    parser.add_argument("--allow-remote-pii", dest="no_redact_pii", action="store_true")
    _add_history_db_option(parser)
    parser.add_argument("--no-history", action="store_true")


def _add_judge_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--judge-provider", default=None)
    parser.add_argument("--judge-model", default=None)
    parser.add_argument("--judge-api-key", default=None)
    parser.add_argument("--judge-api-key-stdin", action="store_true")
    parser.add_argument("--judge-base-url", default=None)
    parser.add_argument("--judge-temperature", type=float, default=None)
    parser.add_argument("--judge-max-tokens", type=int, default=None)
    parser.add_argument("--judge-timeout", type=float, default=None)
    parser.add_argument("--judge-no-json-mode", action="store_true")


def _add_history_options(parser: argparse.ArgumentParser) -> None:
    _add_history_db_option(parser)
    parser.add_argument("--reuse-history", action="store_true")
    parser.add_argument("--no-history", action="store_true")


def _add_history_db_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--history-db", default=None)


def main(argv: list[str] | None = None) -> int:
    """Run the Career Copilot CLI."""
    _load_dotenv_if_available()
    args = build_parser().parse_args(argv)
    if args.command == "history":
        return _run_history_command(args)
    if args.command == "prefs":
        return _run_prefs_command(args)
    if args.command == "rerun":
        return _run_rerun_command(args)
    _apply_history_reuse(args)
    out_dir = Path(args.out)
    inputs: CareerInputs | None = None
    try:
        if args.command == "evals":
            run_eval_suite(Path(args.cases), out_dir)
            _record_cli_history(args, out_dir, status="success")
            sys.stdout.write(f"Wrote Career Copilot reports to {out_dir}\n")
            return 0
        if args.command == "evals-run":
            summary = run_live_eval_suite(
                Path(args.cases),
                out_dir,
                llm_config=_llm_config_from_args(args),
                company_scope=args.company_scope or DEFAULT_COMPANY_SCOPE,
                questions=args.questions if args.questions is not None else DEFAULT_QUESTIONS,
                github_token=_github_token_from_args(args),
                github_max_results=(
                    args.github_max_results
                    if args.github_max_results is not None
                    else DEFAULT_GITHUB_MAX_RESULTS
                ),
                github_enrich_max_repos=(
                    args.github_enrich_max_repos
                    if args.github_enrich_max_repos is not None
                    else DEFAULT_GITHUB_ENRICH_MAX_REPOS
                ),
                github_search_timeout=(
                    args.github_search_timeout
                    if args.github_search_timeout is not None
                    else DEFAULT_GITHUB_SEARCH_TIMEOUT
                ),
                judge_llm_config=_judge_llm_config_from_args(args),
            )
            failed_count = int(summary.get("failed_count", 0))
            status = "success" if failed_count == 0 else "failed"
            _record_cli_history(args, out_dir, status=status, metadata=summary)
            sys.stdout.write(f"Wrote Career Copilot reports to {out_dir}\n")
            return 0 if failed_count == 0 else 1
        inputs = _inputs_from_args(args)
        if args.command == "project":
            write_project_outputs(inputs, out_dir)
        elif args.command == "profile":
            write_profile_outputs(inputs, out_dir)
        elif args.command == "interview":
            write_interview_outputs(inputs, out_dir)
        elif args.command == "all":
            write_all_outputs(inputs, out_dir)
        else:
            raise AssertionError(args.command)
    except (CareerAgentLLMError, EvalCaseError, InputReadError) as exc:
        _record_cli_history(args, out_dir, status="failed", error=str(exc), inputs=inputs)
        sys.stderr.write(f"{exc}\n")
        return 2
    _record_cli_history(args, out_dir, status="success", inputs=inputs)
    sys.stdout.write(f"Wrote Career Copilot reports to {out_dir}\n")
    return 0


def _inputs_from_args(args: argparse.Namespace) -> CareerInputs:
    assumptions: list[str] = []
    interactive = sys.stdin.isatty()

    jd_arg = _prompt_if_missing(args.jd, "JD", _needs_jd(args) and interactive)
    resume_arg = _prompt_if_missing(
        args.resume,
        "resume",
        _needs_resume(args) and interactive,
    )
    _ensure_required_inputs(args, jd_arg, resume_arg)
    target_role = _value_or_default(args.target_role, DEFAULT_TARGET_ROLE, "target role", assumptions)
    time_budget = _value_or_default(args.time_budget, DEFAULT_TIME_BUDGET, "time budget", assumptions)
    run_depth = _value_or_default(args.run_depth, DEFAULT_RUN_DEPTH, "run depth", assumptions)
    company_scope = _value_or_default(
        args.company_scope, DEFAULT_COMPANY_SCOPE, "company scope", assumptions
    )
    questions = args.questions if args.questions is not None else DEFAULT_QUESTIONS
    if args.questions is None:
        assumptions.append(f"questions={DEFAULT_QUESTIONS}")

    jd, jd_source = read_text_or_literal(jd_arg, DEFAULT_JD)
    if jd_source == "default":
        assumptions.append("JD 未提供，使用默认 JD 假设")
    resume_text, resume_source = extract_resume_text(resume_arg, DEFAULT_RESUME)
    if resume_source == "default":
        assumptions.append("简历未提供，使用默认简历假设")
    if args.profile:
        profile_text, _ = read_text_or_literal(args.profile, "")
        resume_text = f"{resume_text}\n\n补充画像：\n{profile_text}".strip()
    experience_text = ""
    if getattr(args, "experience", None):
        experience_text, experience_source = read_text_or_literal(args.experience, "")
        if experience_source == "default":
            assumptions.append("简历经历优化未提供单独经历文本")
    if not getattr(args, "no_redact_pii", False):
        redacted_resume = redact_contact_info(resume_text)
        if redacted_resume != resume_text:
            assumptions.append("简历联系方式已在发送给 LLM 前默认脱敏")
        resume_text = redacted_resume
        redacted_experience = redact_contact_info(experience_text)
        if redacted_experience != experience_text:
            assumptions.append("经历文本联系方式已在发送给 LLM 前默认脱敏")
        experience_text = redacted_experience

    taste = read_json_or_text(args.taste) if args.taste else DEFAULT_TASTE
    if not args.taste:
        assumptions.append("taste 使用默认值")
    github_max_results = (
        args.github_max_results
        if args.github_max_results is not None
        else DEFAULT_GITHUB_MAX_RESULTS
    )
    github_search_timeout = (
        args.github_search_timeout
        if args.github_search_timeout is not None
        else DEFAULT_GITHUB_SEARCH_TIMEOUT
    )
    github_enrich_max_repos = (
        args.github_enrich_max_repos
        if args.github_enrich_max_repos is not None
        else DEFAULT_GITHUB_ENRICH_MAX_REPOS
    )

    llm_config = _llm_config_from_args(args)

    return CareerInputs(
        jd=jd,
        resume_text=resume_text,
        topic=args.topic,
        target_role=target_role,
        time_budget=time_budget,
        run_depth=run_depth,
        taste=taste,
        company_scope=company_scope,
        questions=questions,
        profile_mode=getattr(args, "profile_mode", "all"),
        experience_text=experience_text,
        llm_config=llm_config,
        github_token=_github_token_from_args(args),
        github_max_results=github_max_results,
        github_enrich_max_repos=github_enrich_max_repos,
        github_search_timeout=github_search_timeout,
        assumptions=assumptions,
    )


def _llm_config_from_args(args: argparse.Namespace) -> LLMConfig:
    return LLMConfig.from_values(
        provider=getattr(args, "llm_provider", None),
        model=getattr(args, "model", None),
        api_key=_secret_from_args(args, "api_key", "api_key_stdin", "API key"),
        base_url=getattr(args, "base_url", None),
        temperature=getattr(args, "temperature", None),
        max_tokens=getattr(args, "max_tokens", None),
        use_tool_calling=getattr(args, "use_tool_calling", None),
        json_mode=not getattr(args, "no_json_mode", False),
        timeout=getattr(args, "timeout", None),
        fallback_provider=getattr(args, "fallback_provider", None),
    )


def _judge_llm_config_from_args(args: argparse.Namespace) -> LLMConfig | None:
    if not getattr(args, "judge_provider", None):
        return None
    return LLMConfig.from_values(
        provider=args.judge_provider,
        model=args.judge_model,
        api_key=_secret_from_args(args, "judge_api_key", "judge_api_key_stdin", "judge API key"),
        base_url=args.judge_base_url,
        temperature=args.judge_temperature,
        max_tokens=args.judge_max_tokens,
        use_tool_calling=False,
        json_mode=not args.judge_no_json_mode,
        timeout=args.judge_timeout,
    )


def _load_dotenv_if_available() -> None:
    try:
        from dotenv import load_dotenv  # type: ignore
    except Exception:
        return
    load_dotenv(Path.cwd() / ".env", override=False)


def _github_token_from_args(args: argparse.Namespace) -> str | None:
    return _secret_from_args(args, "github_token", "github_token_stdin", "GitHub token") or os.getenv(
        "GITHUB_TOKEN"
    )


def _secret_from_args(
    args: argparse.Namespace,
    value_attr: str,
    stdin_attr: str,
    label: str,
) -> str | None:
    value = getattr(args, value_attr, None)
    if value:
        return value
    if not getattr(args, stdin_attr, False):
        return None
    cached_attr = f"_{value_attr}_from_stdin"
    cached = getattr(args, cached_attr, None)
    if cached:
        return cached
    secret = sys.stdin.readline().strip()
    if not secret:
        raise InputReadError(f"{label} stdin is empty.")
    setattr(args, cached_attr, secret)
    return secret


def _record_cli_history(
    args: argparse.Namespace,
    out_dir: Path,
    *,
    status: str,
    error: str | None = None,
    inputs: CareerInputs | None = None,
    metadata: dict[str, object] | None = None,
) -> None:
    if getattr(args, "no_history", False):
        return
    llm_config = inputs.llm_config if inputs else _llm_config_from_args(args)
    judge_config = _judge_llm_config_from_args(args) if hasattr(args, "judge_provider") else None
    store = CareerAgentStore(getattr(args, "history_db", None))
    run_metadata = _run_metadata_from_args(args, inputs, llm_config, judge_config, metadata)
    store.record_run(
        command=args.command,
        status=status,
        out_dir=out_dir,
        target_role=inputs.target_role if inputs else getattr(args, "target_role", None),
        time_budget=inputs.time_budget if inputs else getattr(args, "time_budget", None),
        run_depth=inputs.run_depth if inputs else getattr(args, "run_depth", None),
        taste=inputs.taste if inputs else getattr(args, "taste", None),
        provider=llm_config.provider,
        model=llm_config.model,
        judge_provider=judge_config.provider if judge_config else None,
        judge_model=judge_config.model if judge_config else None,
        error=error,
        artifacts=artifact_paths(out_dir),
        metadata=run_metadata,
    )
    if status == "success":
        store.set_preferences(_preferences_from_run_args(args, inputs, llm_config, judge_config))


def _run_metadata_from_args(
    args: argparse.Namespace,
    inputs: CareerInputs | None,
    llm_config: LLMConfig,
    judge_config: LLMConfig | None,
    metadata: dict[str, object] | None,
) -> dict[str, object]:
    """Build non-sensitive metadata for history and rerun."""
    run_metadata = dict(metadata or {})
    safe_inputs = _preferences_from_run_args(args, inputs, llm_config, judge_config)
    safe_inputs.update(
        {
            "topic": _explicit_value(args, "topic"),
            "temperature": llm_config.temperature,
            "max_tokens": llm_config.max_tokens,
            "timeout": llm_config.timeout,
            "use_tool_calling": llm_config.use_tool_calling,
            "json_mode": llm_config.json_mode,
            "fallback_provider": llm_config.fallback_provider,
        }
    )
    run_metadata["safe_inputs"] = {
        key: value
        for key, value in safe_inputs.items()
        if value is not None and str(value).strip()
    }
    return run_metadata


def _apply_history_reuse(args: argparse.Namespace) -> None:
    if not getattr(args, "reuse_history", False):
        return
    preferences = CareerAgentStore(getattr(args, "history_db", None)).list_preferences()
    if not preferences:
        return
    for attr, key in _REUSABLE_ARG_PREFERENCES.items():
        if not hasattr(args, attr):
            continue
        if getattr(args, attr) is not None:
            continue
        value = preferences.get(key)
        if value is None:
            continue
        setattr(args, attr, _coerce_reused_value(attr, value))


_REUSABLE_ARG_PREFERENCES = {
    "jd": "jd_path",
    "resume": "resume_path",
    "profile": "profile_path",
    "experience": "experience_path",
    "profile_mode": "profile_mode",
    "target_role": "target_role",
    "time_budget": "time_budget",
    "run_depth": "run_depth",
    "taste": "taste",
    "company_scope": "company_scope",
    "questions": "questions",
    "llm_provider": "llm_provider",
    "model": "model",
    "base_url": "base_url",
    "github_max_results": "github_max_results",
    "github_enrich_max_repos": "github_enrich_max_repos",
    "github_search_timeout": "github_search_timeout",
    "judge_provider": "judge_provider",
    "judge_model": "judge_model",
}


def _coerce_reused_value(attr: str, value: str) -> object:
    if attr in {"questions", "github_max_results", "github_enrich_max_repos"}:
        return int(value)
    if attr == "github_search_timeout":
        return float(value)
    return value


def _preferences_from_run_args(
    args: argparse.Namespace,
    inputs: CareerInputs | None,
    llm_config: LLMConfig,
    judge_config: LLMConfig | None,
) -> dict[str, object | None]:
    values: dict[str, object | None] = {
        "target_role": inputs.target_role if inputs else getattr(args, "target_role", None),
        "time_budget": inputs.time_budget if inputs else getattr(args, "time_budget", None),
        "run_depth": inputs.run_depth if inputs else getattr(args, "run_depth", None),
        "taste": inputs.taste if inputs else getattr(args, "taste", None),
        "company_scope": inputs.company_scope if inputs else getattr(args, "company_scope", None),
        "questions": inputs.questions if inputs else getattr(args, "questions", None),
        "llm_provider": llm_config.provider,
        "model": llm_config.model,
        "base_url": _explicit_value(args, "base_url"),
        "github_max_results": (
            inputs.github_max_results if inputs else getattr(args, "github_max_results", None)
        ),
        "github_enrich_max_repos": (
            inputs.github_enrich_max_repos
            if inputs
            else getattr(args, "github_enrich_max_repos", None)
        ),
        "github_search_timeout": (
            inputs.github_search_timeout
            if inputs
            else getattr(args, "github_search_timeout", None)
        ),
        "judge_provider": judge_config.provider if judge_config else None,
        "judge_model": judge_config.model if judge_config else None,
    }
    values.update(_safe_input_path_preferences(args))
    return values


def _safe_input_path_preferences(args: argparse.Namespace) -> dict[str, str]:
    values = {}
    for attr, key in {"jd": "jd_path", "resume": "resume_path", "profile": "profile_path"}.items():
        candidate = getattr(args, attr, None)
        if not candidate:
            continue
        path = Path(str(candidate))
        if path.exists():
            values[key] = str(path)
    return values


def _explicit_value(args: argparse.Namespace, attr: str) -> object | None:
    return getattr(args, attr, None) if hasattr(args, attr) else None


def _run_history_command(args: argparse.Namespace) -> int:
    store = CareerAgentStore(args.history_db)
    if args.history_command == "list":
        runs = store.list_runs(limit=args.limit)
        if not runs:
            sys.stdout.write("No Career Copilot history found.\n")
            return 0
        for listed_run in runs:
            sys.stdout.write(listed_run.summary_line() + "\n")
        return 0
    if args.history_command == "latest":
        latest_run = store.latest_run()
        if latest_run is None:
            sys.stdout.write("No Career Copilot history found.\n")
            return 0
        _write_run_record(latest_run)
        return 0
    if args.history_command == "show":
        shown_run = store.get_run(args.run_id)
        if shown_run is None:
            sys.stderr.write(f"Run not found: {args.run_id}\n")
            return 2
        _write_run_record(shown_run)
        return 0
    if args.history_command == "delete":
        if not store.delete_run(args.run_id):
            sys.stderr.write(f"Run not found: {args.run_id}\n")
            return 2
        sys.stdout.write(f"Deleted run {args.run_id}\n")
        return 0
    if args.history_command == "clear":
        if not args.yes:
            sys.stderr.write("Refusing to clear history without --yes.\n")
            return 2
        count = store.clear_history()
        sys.stdout.write(f"Deleted {count} run(s).\n")
        return 0
    if args.history_command == "export":
        out_path = Path(args.out)
        write_json(out_path, store.export_history())
        sys.stdout.write(f"Exported Career Copilot history to {out_path}\n")
        return 0
    raise AssertionError(args.history_command)


def _run_prefs_command(args: argparse.Namespace) -> int:
    store = CareerAgentStore(args.history_db)
    if args.prefs_command == "list":
        preferences = store.list_preferences()
        if not preferences:
            sys.stdout.write("No Career Copilot preferences found.\n")
            return 0
        for key, value in preferences.items():
            sys.stdout.write(f"{key}={value}\n")
        return 0
    if args.prefs_command == "set":
        store.set_preference(args.key, args.value)
        sys.stdout.write(f"Set preference {args.key}\n")
        return 0
    if args.prefs_command == "unset":
        if not store.unset_preference(args.key):
            sys.stderr.write(f"Preference not found: {args.key}\n")
            return 2
        sys.stdout.write(f"Unset preference {args.key}\n")
        return 0
    if args.prefs_command == "clear":
        if not args.yes:
            sys.stderr.write("Refusing to clear preferences without --yes.\n")
            return 2
        count = store.clear_preferences()
        sys.stdout.write(f"Deleted {count} preference(s).\n")
        return 0
    raise AssertionError(args.prefs_command)


def _run_rerun_command(args: argparse.Namespace) -> int:
    store = CareerAgentStore(args.history_db)
    run = store.get_run(args.run_id)
    if run is None:
        sys.stderr.write(f"Run not found: {args.run_id}\n")
        return 2
    if run.command not in {"project", "profile", "interview", "all"}:
        sys.stderr.write(f"Run {args.run_id} command '{run.command}' cannot be replayed.\n")
        return 2

    safe_inputs = run.metadata.get("safe_inputs", {})
    if not isinstance(safe_inputs, dict):
        safe_inputs = {}
    replay_argv = _rerun_argv(args, run, safe_inputs)
    return main(replay_argv)


def _rerun_argv(
    args: argparse.Namespace,
    run: RunRecord,
    safe_inputs: dict[str, object],
) -> list[str]:
    replay_argv = [run.command]
    out_dir = args.out or f"{run.out_dir}-rerun"
    _append_option(replay_argv, "--out", out_dir)
    _append_option(replay_argv, "--history-db", args.history_db)
    if args.no_history:
        replay_argv.append("--no-history")

    for attr, option, safe_key in _RERUN_VALUE_OPTIONS:
        value = _rerun_value(args, attr, safe_inputs, safe_key)
        _append_option(replay_argv, option, value)

    provider = args.llm_provider or safe_inputs.get("llm_provider") or run.provider
    model = args.model or safe_inputs.get("model") or run.model
    _append_option(replay_argv, "--llm-provider", provider)
    _append_option(replay_argv, "--model", model)
    if getattr(args, "api_key_stdin", False):
        replay_argv.append("--api-key-stdin")
    else:
        _append_option(replay_argv, "--api-key", args.api_key)

    base_url = args.base_url or safe_inputs.get("base_url")
    _append_option(replay_argv, "--base-url", base_url)
    _append_option(replay_argv, "--temperature", _rerun_value(args, "temperature", safe_inputs))
    _append_option(replay_argv, "--max-tokens", _rerun_value(args, "max_tokens", safe_inputs))
    _append_option(replay_argv, "--timeout", _rerun_value(args, "timeout", safe_inputs))
    _append_option(replay_argv, "--fallback-provider", _rerun_value(args, "fallback_provider", safe_inputs))

    if bool(args.use_tool_calling or safe_inputs.get("use_tool_calling")):
        replay_argv.append("--use-tool-calling")
    if args.no_json_mode or safe_inputs.get("json_mode") is False:
        replay_argv.append("--no-json-mode")
    if getattr(args, "github_token_stdin", False):
        replay_argv.append("--github-token-stdin")

    return replay_argv


_RERUN_VALUE_OPTIONS = [
    ("jd", "--jd", "jd_path"),
    ("resume", "--resume", "resume_path"),
    ("profile", "--profile", "profile_path"),
    ("experience", "--experience", "experience_path"),
    ("profile_mode", "--profile-mode", "profile_mode"),
    ("topic", "--topic", "topic"),
    ("target_role", "--target-role", "target_role"),
    ("time_budget", "--time-budget", "time_budget"),
    ("run_depth", "--run-depth", "run_depth"),
    ("taste", "--taste", "taste"),
    ("company_scope", "--company-scope", "company_scope"),
    ("questions", "--questions", "questions"),
    ("github_token", "--github-token", "github_token"),
    ("github_max_results", "--github-max-results", "github_max_results"),
    ("github_enrich_max_repos", "--github-enrich-max-repos", "github_enrich_max_repos"),
    ("github_search_timeout", "--github-search-timeout", "github_search_timeout"),
]


def _rerun_value(
    args: argparse.Namespace,
    attr: str,
    safe_inputs: dict[str, object],
    safe_key: str | None = None,
) -> object | None:
    value = getattr(args, attr, None)
    if value is not None and value != "":
        return value
    return safe_inputs.get(safe_key or attr)


def _append_option(argv: list[str], option: str, value: object | None) -> None:
    if value is None:
        return
    rendered = str(value)
    if not rendered.strip():
        return
    argv.extend([option, rendered])


def _write_run_record(run: RunRecord) -> None:
    sys.stdout.write(f"Run ID: {run.run_id}\n")
    sys.stdout.write(f"Command: {run.command}\n")
    sys.stdout.write(f"Status: {run.status}\n")
    sys.stdout.write(f"Output: {run.out_dir}\n")
    sys.stdout.write(f"Finished: {run.finished_at}\n")
    if run.target_role:
        sys.stdout.write(f"Target role: {run.target_role}\n")
    if run.time_budget:
        sys.stdout.write(f"Time budget: {run.time_budget}\n")
    if run.provider:
        sys.stdout.write(f"LLM: {run.provider}/{run.model}\n")
    if run.judge_provider:
        sys.stdout.write(f"Judge: {run.judge_provider}/{run.judge_model}\n")
    if run.error:
        sys.stdout.write(f"Error: {run.error}\n")
    if run.artifacts:
        sys.stdout.write("Artifacts:\n")
        for artifact in run.artifacts:
            sys.stdout.write(f"- {artifact.path}\n")


def _value_or_default(
    value: str | None, default: str, label: str, assumptions: list[str]
) -> str:
    if value:
        return value
    assumptions.append(f"{label}={default}")
    return default


def _prompt_if_missing(value: str | None, label: str, interactive: bool) -> str | None:
    if value or not interactive:
        return value
    entered = input(f"Enter {label} text or file path (blank for default): ").strip()
    return entered or None


def _ensure_required_inputs(
    args: argparse.Namespace,
    jd_arg: str | None,
    resume_arg: str | None,
) -> None:
    if getattr(args, "allow_default_inputs", False):
        return
    if _needs_jd(args) and not jd_arg:
        raise InputReadError(
            "缺少 JD：请传入 --jd <文件路径或文本>，或显式加 --allow-default-inputs 使用内置演示假设。"
        )
    if _needs_resume(args) and not resume_arg:
        raise InputReadError(
            "缺少 resume：请传入 --resume <文件路径或文本>，或显式加 --allow-default-inputs 使用内置演示假设。"
        )


def _needs_jd(args: argparse.Namespace) -> bool:
    return args.command in {"project", "all"} or (
        args.command == "interview" and not args.topic
    )


def _needs_resume(args: argparse.Namespace) -> bool:
    return args.command in {"project", "profile", "all"}


if __name__ == "__main__":
    raise SystemExit(main())
