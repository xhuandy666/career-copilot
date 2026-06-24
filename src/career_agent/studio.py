"""LangGraph Studio entrypoints for Career Copilot."""

from __future__ import annotations

import os
from typing import Any, TypedDict

from pydantic import BaseModel, Field

from career_agent.defaults import (
    DEFAULT_COMPANY_SCOPE,
    DEFAULT_GITHUB_ENRICH_MAX_REPOS,
    DEFAULT_GITHUB_MAX_RESULTS,
    DEFAULT_GITHUB_SEARCH_TIMEOUT,
    DEFAULT_JD,
    DEFAULT_LLM_PROVIDER,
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
    build_interview_outputs,
    build_job_readiness_plan_output,
    build_profile_outputs,
    build_project_outputs,
    build_resume_experience_rewrite_output,
    build_resume_project_analysis_output,
    enrich_project_evidence,
    evaluate_project_repository_fit,
    generate_interview_analysis,
    plan_project_search,
    rank_project_outputs,
    render_interview_outputs,
    search_project_repositories,
    validate_interview_analysis,
)
from career_agent.github_search import GitHubRepo
from career_agent.io import redact_contact_info
from career_agent.llm import LLMConfig


class StudioConfiguration(BaseModel):
    """Configuration shown in LangGraph Studio."""

    target_role: str = Field(default=DEFAULT_TARGET_ROLE, title="Target Role")
    time_budget: str = Field(default=DEFAULT_TIME_BUDGET, title="Time Budget")
    run_depth: str = Field(default=DEFAULT_RUN_DEPTH, title="Run Depth")
    taste: str = Field(default=DEFAULT_TASTE, title="Taste")
    company_scope: str = Field(default=DEFAULT_COMPANY_SCOPE, title="Company Scope")
    question_count: int = Field(default=DEFAULT_QUESTIONS, title="Question Count")
    llm_provider: str = Field(default=DEFAULT_LLM_PROVIDER, title="LLM Provider")
    model: str = Field(default="", title="Model")
    base_url: str = Field(default="", title="Base URL")
    redact_pii: bool = Field(default=True, title="Redact PII")
    search_provider: str = Field(default="duckduckgo", title="Search Provider")
    github_token: str = Field(default="", title="GitHub Token")
    github_max_results: int = Field(default=DEFAULT_GITHUB_MAX_RESULTS, title="GitHub Max Results")
    github_enrich_max_repos: int = Field(
        default=DEFAULT_GITHUB_ENRICH_MAX_REPOS,
        title="GitHub Enrich Max Repos",
    )
    github_search_timeout: float = Field(
        default=DEFAULT_GITHUB_SEARCH_TIMEOUT,
        title="GitHub Search Timeout",
    )


class CareerState(TypedDict, total=False):
    """Studio graph state."""

    jd: str
    resume_text: str
    topic: str
    profile_mode: str
    experience_text: str
    status: str
    error: str
    report: str
    data: dict[str, Any]
    workflow_steps: list[str]
    taste: dict[str, Any]
    deterministic_github_queries: list[str]
    github_query_plan: dict[str, Any]
    github_search_queries: list[str]
    github_repos: list[dict[str, Any]]
    github_search_results: list[dict[str, Any]]
    github_project_evidence: list[dict[str, Any]]
    repository_profiles: list[dict[str, Any]]
    project_fit_evaluations: list[dict[str, Any]]
    repository_fit_llm_meta: dict[str, Any]
    job_readiness_plan: dict[str, Any]
    job_readiness_plan_markdown: str
    resume_experience_rewrite: dict[str, Any]
    resume_experience_rewrite_markdown: str
    resume_project_analysis: dict[str, Any]
    resume_project_analysis_markdown: str
    profile_llm_meta: dict[str, Any]
    interview_analysis: dict[str, Any]
    interview_question_count: int
    interview_questions: list[dict[str, Any]]
    interview_concept_sections: list[dict[str, Any]]


def project_node(state: CareerState, runtime: Any = None) -> CareerState:
    """Run the project research Studio graph node."""
    inputs = _inputs_from_state(state, runtime)
    try:
        outputs = build_project_outputs(inputs)
        return {
            "status": "success",
            "report": outputs["candidate_projects.md"],
            "data": outputs["ranking.json"],
        }
    except CareerAgentLLMError as exc:
        return {"status": "failed", "error": str(exc), "report": str(exc), "data": {"error": str(exc)}}


def project_plan_search_node(state: CareerState, runtime: Any = None) -> CareerState:
    """Plan Project GitHub discovery queries."""
    try:
        plan = plan_project_search(_inputs_from_state(state, runtime))
    except CareerAgentLLMError as exc:
        return _failed_project_state(exc, state, "plan_search")
    return {
        **state,
        "workflow_steps": _append_workflow_step(state, "plan_search"),
        "taste": plan["taste"],
        "deterministic_github_queries": plan["deterministic_github_queries"],
        "github_query_plan": plan["github_query_plan"],
        "github_search_queries": plan["github_search_queries"],
    }


def project_search_github_node(state: CareerState, runtime: Any = None) -> CareerState:
    """Search GitHub repositories from planned queries."""
    try:
        search = search_project_repositories(
            _inputs_from_state(state, runtime),
            state.get("github_search_queries", []),
        )
    except CareerAgentLLMError as exc:
        return _failed_project_state(exc, state, "search_github")
    search_results = search["github_search_results.json"]
    return {
        **state,
        "workflow_steps": _append_workflow_step(state, "search_github"),
        "github_repos": search_results,
        "github_search_results": search_results,
    }


def project_enrich_evidence_node(state: CareerState, runtime: Any = None) -> CareerState:
    """Build Project evidence from GitHub README and commit data."""
    try:
        evidence = enrich_project_evidence(
            _inputs_from_state(state, runtime),
            _github_repos_from_state(state),
        )
    except CareerAgentLLMError as exc:
        return _failed_project_state(exc, state, "enrich_evidence")
    return {
        **state,
        "workflow_steps": _append_workflow_step(state, "enrich_evidence"),
        "github_project_evidence": evidence["github_project_evidence.json"],
    }


def project_profile_repositories_node(state: CareerState, runtime: Any = None) -> CareerState:
    """Profile Project evidence before user-fit evaluation."""
    try:
        evaluation = evaluate_project_repository_fit(
            _inputs_from_state(state, runtime),
            taste=state.get("taste", {}),
            github_query_plan=state.get("github_query_plan", {}),
            github_search_queries=state.get("github_search_queries", []),
            github_project_evidence=state.get("github_project_evidence", []),
        )
    except CareerAgentLLMError as exc:
        return _failed_project_state(exc, state, "profile_repositories")
    return {
        **state,
        "workflow_steps": _append_workflow_step(state, "profile_repositories"),
        "repository_profiles": evaluation["repository_profiles.json"],
        "project_fit_evaluations": evaluation["project_fit_evaluations.json"],
        "repository_fit_llm_meta": evaluation["repository_fit_llm_meta"],
    }


def project_evaluate_fit_node(state: CareerState, runtime: Any = None) -> CareerState:
    """Expose Project fit evaluation as a separate Studio workflow step."""
    del runtime
    return {
        **state,
        "workflow_steps": _append_workflow_step(state, "evaluate_fit"),
    }


def project_rank_node(state: CareerState, runtime: Any = None) -> CareerState:
    """Rank Project evidence and render Studio output."""
    try:
        ranking_outputs = rank_project_outputs(
            _inputs_from_state(state, runtime),
            taste=state.get("taste", {}),
            github_query_plan=state.get("github_query_plan", {}),
            github_search_queries=state.get("github_search_queries", []),
            github_search_results=state.get("github_search_results", []),
            github_project_evidence=state.get("github_project_evidence", []),
            repository_profiles=state.get("repository_profiles", []),
            project_fit_evaluations=state.get("project_fit_evaluations", []),
        )
    except CareerAgentLLMError as exc:
        return _failed_project_state(exc, state, "rank_projects")
    workflow_steps = _append_workflow_step(state, "rank_projects")
    outputs = {
        "taste": state.get("taste", {}),
        "deterministic_github_queries": state.get("deterministic_github_queries", []),
        "github_query_plan": state.get("github_query_plan", {}),
        "github_search_queries": state.get("github_search_queries", []),
        "github_search_results.json": state.get("github_search_results", []),
        "github_project_evidence.json": state.get("github_project_evidence", []),
        "repository_profiles.json": state.get("repository_profiles", []),
        "project_fit_evaluations.json": state.get("project_fit_evaluations", []),
        "repository_fit_llm_meta": state.get("repository_fit_llm_meta", {}),
        **ranking_outputs,
    }
    return {
        **state,
        "workflow_steps": workflow_steps,
        "status": "success",
        "report": str(outputs["candidate_projects.md"]),
        "data": _project_studio_data(outputs, workflow_steps),
    }


def profile_node(state: CareerState, runtime: Any = None) -> CareerState:
    """Run the profile targeting Studio graph node."""
    inputs = _inputs_from_state(state, runtime)
    try:
        outputs = build_profile_outputs(inputs)
        return {
            "status": "success",
            "report": outputs.get("job_readiness_plan.md")
            or outputs.get("resume_experience_rewrite.md")
            or outputs.get("resume_project_analysis.md", ""),
            "data": {
                "job_readiness_plan": outputs.get("job_readiness_plan.json"),
                "resume_experience_rewrite": outputs.get("resume_experience_rewrite.json"),
                "resume_project_analysis": outputs.get("resume_project_analysis.json"),
            },
        }
    except CareerAgentLLMError as exc:
        return {"status": "failed", "error": str(exc), "report": str(exc), "data": {"error": str(exc)}}


def profile_readiness_node(state: CareerState, runtime: Any = None) -> CareerState:
    """Run the Profile job readiness sub-task."""
    try:
        outputs = build_job_readiness_plan_output(_inputs_from_state(state, runtime))
    except CareerAgentLLMError as exc:
        return _failed_workflow_state(exc, state, "job_readiness_plan")
    return {
        **state,
        "workflow_steps": _append_workflow_step(state, "job_readiness_plan"),
        "job_readiness_plan": outputs["job_readiness_plan.json"],
        "job_readiness_plan_markdown": str(outputs["job_readiness_plan.md"]),
        "profile_llm_meta": {"job_readiness_plan": outputs["llm_meta"]},
    }


def profile_rewrite_node(state: CareerState, runtime: Any = None) -> CareerState:
    """Run the Profile resume experience rewrite sub-task."""
    try:
        outputs = build_resume_experience_rewrite_output(_inputs_from_state(state, runtime))
    except CareerAgentLLMError as exc:
        return _failed_workflow_state(exc, state, "resume_experience_rewrite")
    return {
        **state,
        "workflow_steps": _append_workflow_step(state, "resume_experience_rewrite"),
        "resume_experience_rewrite": outputs["resume_experience_rewrite.json"],
        "resume_experience_rewrite_markdown": str(outputs["resume_experience_rewrite.md"]),
        "profile_llm_meta": {
            **state.get("profile_llm_meta", {}),
            "resume_experience_rewrite": outputs["llm_meta"],
        },
    }


def profile_project_analysis_node(state: CareerState, runtime: Any = None) -> CareerState:
    """Run the Profile existing-project analysis sub-task and render Studio data."""
    try:
        outputs = build_resume_project_analysis_output(_inputs_from_state(state, runtime))
    except CareerAgentLLMError as exc:
        return _failed_workflow_state(exc, state, "resume_project_analysis")
    workflow_steps = _append_workflow_step(state, "resume_project_analysis")
    profile_llm_meta = {
        **state.get("profile_llm_meta", {}),
        "resume_project_analysis": outputs["llm_meta"],
    }
    data = {
        "workflow_steps": workflow_steps,
        "job_readiness_plan": state.get("job_readiness_plan"),
        "resume_experience_rewrite": state.get("resume_experience_rewrite"),
        "resume_project_analysis": outputs["resume_project_analysis.json"],
        "llm_meta": profile_llm_meta,
    }
    return {
        **state,
        "workflow_steps": workflow_steps,
        "resume_project_analysis": outputs["resume_project_analysis.json"],
        "resume_project_analysis_markdown": str(outputs["resume_project_analysis.md"]),
        "profile_llm_meta": profile_llm_meta,
        "status": "success",
        "report": state.get("job_readiness_plan_markdown", ""),
        "data": data,
    }


def interview_node(state: CareerState, runtime: Any = None) -> CareerState:
    """Run the interview preparation Studio graph node."""
    inputs = _inputs_from_state(state, runtime)
    try:
        outputs = build_interview_outputs(inputs)
        return {
            "status": "success",
            "report": outputs["senior_interviewer_questions.md"],
            "data": {"questions": outputs["questions"]},
        }
    except CareerAgentLLMError as exc:
        return {"status": "failed", "error": str(exc), "report": str(exc), "data": {"error": str(exc)}}


def interview_generate_node(state: CareerState, runtime: Any = None) -> CareerState:
    """Generate raw Interview LLM analysis."""
    try:
        generated = generate_interview_analysis(_inputs_from_state(state, runtime))
    except CareerAgentLLMError as exc:
        return _failed_workflow_state(exc, state, "generate_interview")
    return {
        **state,
        "workflow_steps": _append_workflow_step(state, "generate_interview"),
        "interview_analysis": generated["analysis"],
        "interview_question_count": generated["question_count"],
    }


def interview_validate_node(state: CareerState, runtime: Any = None) -> CareerState:
    """Validate Interview analysis before rendering."""
    del runtime
    try:
        validated = validate_interview_analysis(
            state.get("interview_analysis", {}),
            int(state.get("interview_question_count", DEFAULT_QUESTIONS)),
        )
    except CareerAgentLLMError as exc:
        return _failed_workflow_state(exc, state, "validate_interview")
    return {
        **state,
        "workflow_steps": _append_workflow_step(state, "validate_interview"),
        "interview_questions": validated["questions"],
        "interview_concept_sections": validated["concept_sections"],
    }


def interview_render_node(state: CareerState, runtime: Any = None) -> CareerState:
    """Render validated Interview outputs for Studio."""
    try:
        outputs = render_interview_outputs(
            _inputs_from_state(state, runtime),
            analysis=state.get("interview_analysis", {}),
            questions=state.get("interview_questions", []),
            concept_sections=state.get("interview_concept_sections", []),
        )
    except CareerAgentLLMError as exc:
        return _failed_workflow_state(exc, state, "render_interview")
    workflow_steps = _append_workflow_step(state, "render_interview")
    questions = outputs["questions"]
    return {
        **state,
        "workflow_steps": workflow_steps,
        "status": "success",
        "report": outputs["senior_interviewer_questions.md"],
        "data": {
            "workflow_steps": workflow_steps,
            "questions": questions,
            "question_count": len(questions),
            "concept_section_count": len(state.get("interview_concept_sections", [])),
            "llm_meta": outputs["llm_meta"],
        },
    }


def _inputs_from_state(state: CareerState, runtime: Any) -> CareerInputs:
    configurable = _configurable_from_runtime(runtime)
    provider = configurable.get("llm_provider") or DEFAULT_LLM_PROVIDER
    model = configurable.get("model") or None
    base_url = configurable.get("base_url") or None
    resume_text = state.get("resume_text") or DEFAULT_RESUME
    if configurable.get("redact_pii", True):
        resume_text = redact_contact_info(resume_text)
    return CareerInputs(
        jd=state.get("jd") or DEFAULT_JD,
        resume_text=resume_text,
        topic=state.get("topic"),
        target_role=configurable.get("target_role") or DEFAULT_TARGET_ROLE,
        time_budget=configurable.get("time_budget") or DEFAULT_TIME_BUDGET,
        run_depth=configurable.get("run_depth") or DEFAULT_RUN_DEPTH,
        taste=configurable.get("taste") or DEFAULT_TASTE,
        company_scope=configurable.get("company_scope") or DEFAULT_COMPANY_SCOPE,
        questions=int(configurable.get("question_count") or DEFAULT_QUESTIONS),
        profile_mode=state.get("profile_mode") or "all",
        experience_text=state.get("experience_text") or "",
        llm_config=LLMConfig.from_values(provider=provider, model=model, base_url=base_url),
        github_token=configurable.get("github_token") or os.getenv("GITHUB_TOKEN"),
        github_max_results=int(
            configurable.get("github_max_results") or DEFAULT_GITHUB_MAX_RESULTS
        ),
        github_enrich_max_repos=int(
            configurable.get("github_enrich_max_repos") or DEFAULT_GITHUB_ENRICH_MAX_REPOS
        ),
        github_search_timeout=float(
            configurable.get("github_search_timeout") or DEFAULT_GITHUB_SEARCH_TIMEOUT
        ),
    )


def _build_graph(node):
    try:
        from langgraph.graph import END, START, StateGraph

        builder = StateGraph(
            CareerState,
            context_schema=StudioConfiguration,
        )
        builder.add_node("run", node)
        builder.add_edge(START, "run")
        builder.add_edge("run", END)
        return builder.compile()
    except Exception:
        return _CallableGraph(node)


def _build_project_graph():
    try:
        from langgraph.graph import END, START, StateGraph

        builder = StateGraph(
            CareerState,
            context_schema=StudioConfiguration,
        )
        builder.add_node("plan_search", project_plan_search_node)
        builder.add_node("search_github", project_search_github_node)
        builder.add_node("enrich_evidence", project_enrich_evidence_node)
        builder.add_node("profile_repositories", project_profile_repositories_node)
        builder.add_node("evaluate_fit", project_evaluate_fit_node)
        builder.add_node("rank_projects", project_rank_node)
        builder.add_edge(START, "plan_search")
        builder.add_conditional_edges(
            "plan_search",
            _project_graph_route,
            {"ok": "search_github", "failed": END},
        )
        builder.add_conditional_edges(
            "search_github",
            _project_graph_route,
            {"ok": "enrich_evidence", "failed": END},
        )
        builder.add_conditional_edges(
            "enrich_evidence",
            _project_graph_route,
            {"ok": "profile_repositories", "failed": END},
        )
        builder.add_conditional_edges(
            "profile_repositories",
            _project_graph_route,
            {"ok": "evaluate_fit", "failed": END},
        )
        builder.add_edge("evaluate_fit", "rank_projects")
        builder.add_edge("rank_projects", END)
        return builder.compile()
    except Exception:
        return _CallableGraph(project_node)


def _build_profile_graph():
    try:
        from langgraph.graph import END, START, StateGraph

        builder = StateGraph(
            CareerState,
            context_schema=StudioConfiguration,
        )
        builder.add_node("job_readiness_plan", profile_readiness_node)
        builder.add_node("resume_experience_rewrite", profile_rewrite_node)
        builder.add_node("resume_project_analysis", profile_project_analysis_node)
        builder.add_edge(START, "job_readiness_plan")
        builder.add_conditional_edges(
            "job_readiness_plan",
            _project_graph_route,
            {"ok": "resume_experience_rewrite", "failed": END},
        )
        builder.add_conditional_edges(
            "resume_experience_rewrite",
            _project_graph_route,
            {"ok": "resume_project_analysis", "failed": END},
        )
        builder.add_edge("resume_project_analysis", END)
        return builder.compile()
    except Exception:
        return _CallableGraph(profile_node)


def _build_interview_graph():
    try:
        from langgraph.graph import END, START, StateGraph

        builder = StateGraph(
            CareerState,
            context_schema=StudioConfiguration,
        )
        builder.add_node("generate_interview", interview_generate_node)
        builder.add_node("validate_interview", interview_validate_node)
        builder.add_node("render_interview", interview_render_node)
        builder.add_edge(START, "generate_interview")
        builder.add_conditional_edges(
            "generate_interview",
            _project_graph_route,
            {"ok": "validate_interview", "failed": END},
        )
        builder.add_conditional_edges(
            "validate_interview",
            _project_graph_route,
            {"ok": "render_interview", "failed": END},
        )
        builder.add_edge("render_interview", END)
        return builder.compile()
    except Exception:
        return _CallableGraph(interview_node)


class _CallableGraph:
    """Fallback for tests when langgraph is not installed."""

    def __init__(self, node):
        self.node = node

    def invoke(
        self,
        state: CareerState,
        config: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> CareerState:
        return self.node(state, kwargs.get("context") or config)


def _project_graph_route(state: CareerState) -> str:
    return "failed" if state.get("status") == "failed" else "ok"


def _project_studio_data(outputs: dict[str, Any], workflow_steps: list[str]) -> dict[str, Any]:
    data = dict(outputs["ranking.json"])
    data["workflow_steps"] = workflow_steps
    data["github_query_plan"] = outputs["github_query_plan"]
    data["github_search_queries"] = outputs["github_search_queries"]
    data["github_search_result_count"] = len(outputs["github_search_results.json"])
    data["github_project_evidence_count"] = len(outputs["github_project_evidence.json"])
    data["repository_profile_count"] = len(outputs.get("repository_profiles.json", []))
    data["project_fit_evaluation_count"] = len(outputs.get("project_fit_evaluations.json", []))
    data["repository_profiles"] = outputs.get("repository_profiles.json", [])
    data["project_fit_evaluations"] = outputs.get("project_fit_evaluations.json", [])
    return data


def _failed_project_state(
    exc: CareerAgentLLMError,
    state: CareerState,
    step: str,
) -> CareerState:
    return _failed_workflow_state(exc, state, step)


def _failed_workflow_state(
    exc: CareerAgentLLMError,
    state: CareerState,
    step: str,
) -> CareerState:
    message = str(exc)
    workflow_steps = _append_workflow_step(state, step)
    return {
        **state,
        "status": "failed",
        "error": message,
        "report": message,
        "workflow_steps": workflow_steps,
        "data": {"error": message, "workflow_steps": workflow_steps},
    }


def _append_workflow_step(state: CareerState, step: str) -> list[str]:
    workflow_steps = _workflow_steps(state)
    if workflow_steps and workflow_steps[-1] == step:
        return workflow_steps
    return [*workflow_steps, step]


def _workflow_steps(state: CareerState) -> list[str]:
    value = state.get("workflow_steps", [])
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if item]


def _github_repos_from_state(state: CareerState) -> list[GitHubRepo]:
    repos: list[GitHubRepo] = []
    for item in state.get("github_repos", []):
        if not isinstance(item, dict):
            continue
        repos.append(
            GitHubRepo(
                name=str(item.get("name") or ""),
                full_name=str(item.get("full_name") or ""),
                html_url=str(item.get("html_url") or ""),
                description=str(item.get("description") or ""),
                language=str(item.get("language")) if item.get("language") is not None else None,
                stars=int(item.get("stars") or 0),
                forks=int(item.get("forks") or 0),
                updated_at=str(item.get("updated_at") or ""),
                topics=[str(topic) for topic in item.get("topics", [])]
                if isinstance(item.get("topics"), list)
                else [],
            )
        )
    return repos


def _configurable_from_runtime(runtime: Any) -> dict[str, Any]:
    if runtime is None:
        return {}
    if isinstance(runtime, dict):
        return runtime.get("configurable", runtime)
    context = getattr(runtime, "context", None)
    if context is None:
        return {}
    if isinstance(context, dict):
        return context
    if hasattr(context, "model_dump"):
        return context.model_dump()
    return {
        key: getattr(context, key)
        for key in dir(context)
        if not key.startswith("_") and not callable(getattr(context, key))
    }


project_research_graph = _build_project_graph()
profile_targeting_graph = _build_profile_graph()
interview_prep_graph = _build_interview_graph()
