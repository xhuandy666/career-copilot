"""Module runner that connects the V0.2 API to the Career Copilot engine."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, replace
from inspect import signature
from pathlib import Path
from typing import Any, Callable

from career_agent.defaults import (
    DEFAULT_COMPANY_SCOPE,
    DEFAULT_GITHUB_ENRICH_MAX_REPOS,
    DEFAULT_GITHUB_MAX_RESULTS,
    DEFAULT_GITHUB_SEARCH_TIMEOUT,
    DEFAULT_JD,
    DEFAULT_QUESTIONS,
    DEFAULT_RUN_DEPTH,
    DEFAULT_TARGET_ROLE,
    DEFAULT_TASTE,
    DEFAULT_TIME_BUDGET,
)
from career_agent.engine import (
    CareerInputs,
    write_interview_outputs,
    write_profile_outputs,
    write_project_outputs,
)
from career_agent.io import redact_contact_info
from career_agent.llm import LLMConfig
from career_copilot_api.schemas.common import ArtifactKind, ArtifactRef
from career_copilot_api.schemas.context import (
    GlobalContext,
    LLMSettings,
    SourceRef,
    TasteConfig,
)
from career_copilot_api.schemas.runs import CreateRunRequest, LLMConfigRef
from career_copilot_api.services.file_service import FileService
from career_copilot_api.services.secret_service import SecretService

REPORTS_ROOT = Path("reports/web")
MOCK_INTERVIEW_TOPIC = "__career_copilot_mock_interview__"


@dataclass(frozen=True)
class RunExecution:
    """Completed module execution details."""

    data: dict[str, Any]
    artifacts: list[ArtifactRef]
    provider: str
    model: str | None
    output_dir: Path


class SourceResolutionError(ValueError):
    """Raised when a SourceRef cannot be resolved by the local API skeleton."""


class RunCancellationRequested(RuntimeError):
    """Raised when a cooperative cancellation check stops local run publishing."""


class ModuleRunner:
    """Resolve web inputs, call the existing engine, and index artifacts."""

    def __init__(
        self,
        reports_root: Path | str = REPORTS_ROOT,
        file_service: FileService | None = None,
        secret_service: SecretService | None = None,
    ):
        """Create a runner that writes report artifacts under reports_root."""
        self.reports_root = Path(reports_root)
        self.file_service = file_service or FileService()
        self.secret_service = secret_service or SecretService()

    def run(
        self,
        request: CreateRunRequest,
        context: GlobalContext,
        run_id: str,
        cancel_requested: Callable[[], bool] | None = None,
        progress_callback: Callable[[str], None] | None = None,
    ) -> RunExecution:
        """Execute one module run synchronously."""
        _raise_if_cancelled(cancel_requested)
        inputs = self._career_inputs(request, context)
        _raise_if_cancelled(cancel_requested)
        out_dir = self.reports_root / run_id
        if request.module == "project":
            outputs = _write_project_outputs(inputs, out_dir, progress_callback)
            data = _project_data(outputs)
        elif request.module == "profile":
            outputs = write_profile_outputs(inputs, out_dir)
            data = _profile_data(outputs)
        else:
            outputs = write_interview_outputs(inputs, out_dir)
            data = _interview_data(outputs)
        _raise_if_cancelled(cancel_requested, out_dir)
        artifacts = _artifact_refs(out_dir)
        _raise_if_cancelled(cancel_requested, out_dir)
        return RunExecution(
            data={**data, "output_dir": str(out_dir)},
            artifacts=artifacts,
            provider=inputs.llm_config.provider,
            model=inputs.llm_config.model,
            output_dir=out_dir,
        )

    def _career_inputs(self, request: CreateRunRequest, context: GlobalContext) -> CareerInputs:
        assumptions: list[str] = []
        is_profile_rewrite = request.module == "profile" and request.mode == "rewrite"
        jd = self._resolve_source_text(
            request.inputs.jd_source,
            context.jd_source,
            DEFAULT_JD,
            "JD",
            assumptions,
            rich_text=True,
        )
        resume_text = self._resolve_source_text(
            request.inputs.resume_source,
            None if is_profile_rewrite else context.resume_source,
            "",
            "简历",
            assumptions,
            required=not is_profile_rewrite,
            rich_text=True,
        )
        experience_text = self._resolve_source_text(
            request.inputs.experience_source,
            None,
            "",
            "待改写经历",
            assumptions,
            required=False,
        )
        if request.privacy.redact_pii:
            jd = _redact_if_changed(jd, "JD", assumptions)
            resume_text = _redact_if_changed(resume_text, "简历", assumptions)
            experience_text = _redact_if_changed(experience_text, "经历文本", assumptions)
        conversation_context = _clean_text(request.inputs.conversation_context) or ""
        if request.privacy.redact_pii and conversation_context:
            conversation_context = _redact_if_changed(
                conversation_context,
                "面试追问上下文",
                assumptions,
            )

        target_role = _first_text(
            request.inputs.target_role,
            context.target_role,
            DEFAULT_TARGET_ROLE,
            "target role",
            assumptions,
        )
        questions = request.inputs.questions or context.interview.questions or DEFAULT_QUESTIONS
        topic = request.inputs.topic or context.interview.topic
        follow_up = _clean_text(request.inputs.follow_up)
        if is_profile_rewrite and not resume_text:
            resume_text = experience_text
            assumptions.append("简历经历优化仅使用本次显式提供的待改写经历")
        if request.module == "interview" and request.mode == "knowledge_qa" and follow_up:
            jd = _knowledge_follow_up_context(
                jd=jd,
                base_topic=topic,
                follow_up=follow_up,
                conversation_context=conversation_context,
                has_custom_jd=_has_custom_jd(request, context),
            )
            topic = follow_up
        if request.module == "interview" and request.mode == "mock_interview":
            topic = MOCK_INTERVIEW_TOPIC
            jd = _mock_interview_context(
                target_role=target_role,
                jd=jd,
                resume_text=resume_text,
                has_custom_jd=_has_custom_jd(request, context),
                follow_up=follow_up,
                conversation_context=conversation_context,
            )

        return CareerInputs(
            jd=jd,
            resume_text=resume_text,
            topic=topic,
            target_role=target_role,
            time_budget=_first_text(
                None,
                context.time_budget,
                DEFAULT_TIME_BUDGET,
                "time budget",
                assumptions,
            ),
            run_depth=_first_text(
                None,
                context.run_depth,
                DEFAULT_RUN_DEPTH,
                "run depth",
                assumptions,
            ),
            taste=_taste_payload(context.taste),
            company_scope=_first_text(
                None,
                context.company_scope,
                DEFAULT_COMPANY_SCOPE,
                "company scope",
                assumptions,
            ),
            questions=questions,
            profile_mode=_profile_mode(request),
            experience_text=experience_text,
            llm_config=_llm_config(
                request.llm,
                context.llm,
                self.secret_service,
                disable_max_tokens=request.module in {"profile", "interview"},
            ),
            github_token=os.getenv("GITHUB_TOKEN"),
            github_max_results=request.overrides.github_max_results or DEFAULT_GITHUB_MAX_RESULTS,
            github_enrich_max_repos=(
                request.overrides.github_enrich_max_repos or DEFAULT_GITHUB_ENRICH_MAX_REPOS
            ),
            github_search_timeout=(
                request.overrides.github_search_timeout or DEFAULT_GITHUB_SEARCH_TIMEOUT
            ),
            assumptions=assumptions,
        )

    def _resolve_source_text(
        self,
        source: SourceRef | None,
        saved_source: SourceRef | None,
        default: str,
        label: str,
        assumptions: list[str],
        *,
        required: bool = True,
        rich_text: bool = False,
    ) -> str:
        resolved = self._resolve_source_ref(source, saved_source, rich_text=rich_text)
        if resolved is not None:
            return resolved
        if required:
            assumptions.append(f"{label} 未提供，使用默认假设")
        return default

    def _resolve_source_ref(
        self,
        source: SourceRef | None,
        saved_source: SourceRef | None,
        *,
        rich_text: bool = False,
    ) -> str | None:
        if source is None:
            return self._resolve_direct_source(saved_source, rich_text=rich_text)
        if source.kind == "saved_context":
            return self._resolve_direct_source(saved_source, rich_text=rich_text)
        return self._resolve_direct_source(source, rich_text=rich_text)

    def _resolve_direct_source(self, source: SourceRef | None, *, rich_text: bool = False) -> str | None:
        if source is None:
            return None
        if source.kind == "text":
            return _clean_text(source.text)
        if source.kind == "uploaded_file":
            if not source.file_id:
                return None
            return (
                self.file_service.read_resume_text(source.file_id)
                if rich_text
                else self.file_service.read_text(source.file_id)
            )
        raise SourceResolutionError(
            f"Source kind '{source.kind}' is reserved in the API contract but is not implemented yet."
        )


def _write_project_outputs(
    inputs: CareerInputs,
    out_dir: Path,
    progress_callback: Callable[[str], None] | None,
) -> dict[str, Any]:
    parameters = signature(write_project_outputs).parameters
    if "progress_callback" in parameters:
        return write_project_outputs(inputs, out_dir, progress_callback=progress_callback)
    return write_project_outputs(inputs, out_dir)


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _raise_if_cancelled(cancel_requested: Callable[[], bool] | None, output_dir: Path | None = None) -> None:
    if cancel_requested and cancel_requested():
        if output_dir is not None:
            shutil.rmtree(output_dir, ignore_errors=True)
        raise RunCancellationRequested("Run cancellation was requested.")


def _redact_if_changed(text: str, label: str, assumptions: list[str]) -> str:
    redacted = redact_contact_info(text)
    if redacted != text:
        assumptions.append(f"{label}联系方式已在发送给 LLM 前默认脱敏")
    return redacted


def _first_text(
    per_run: str | None,
    saved: str | None,
    default: str,
    label: str,
    assumptions: list[str],
) -> str:
    for value in (per_run, saved):
        cleaned = _clean_text(value)
        if cleaned:
            return cleaned
    assumptions.append(f"{label}={default}")
    return default


def _taste_payload(taste: TasteConfig) -> dict[str, object]:
    prefer = [item.strip() for item in taste.prefer if item.strip()]
    avoid = [item.strip() for item in taste.avoid if item.strip()]
    taste_text = ", ".join([*prefer, *(f"避免 {item}" for item in avoid)])
    return {
        "taste_text": taste_text or DEFAULT_TASTE,
        "prefer_tags": prefer,
        "avoid_tags": avoid,
    }


def _profile_mode(request: CreateRunRequest) -> str:
    if request.module != "profile":
        return "all"
    return request.mode or "readiness"


def _llm_config(
    config: LLMConfigRef,
    saved_settings: LLMSettings,
    secret_service: SecretService,
    *,
    disable_max_tokens: bool = False,
) -> LLMConfig:
    return resolve_llm_config(
        config,
        saved_settings,
        secret_service,
        disable_max_tokens=disable_max_tokens,
    )


def resolve_llm_config(
    config: LLMConfigRef,
    saved_settings: LLMSettings,
    secret_service: SecretService,
    *,
    disable_max_tokens: bool = False,
) -> LLMConfig:
    """Resolve a web LLM config without logging or persisting the secret."""
    provider = config.provider or saved_settings.provider
    api_key = None
    if config.api_key_source.kind == "session_secret":
        api_key = config.api_key_source.value
    if config.api_key_source.kind == "local_secret_store":
        api_key = secret_service.get_secret(provider)
        if not api_key:
            raise SourceResolutionError(
                f"local_secret_store does not have an API key for provider '{provider or 'default'}'."
            )
    resolved = LLMConfig.from_values(
        provider=provider,
        model=config.model or saved_settings.model,
        api_key=api_key,
        base_url=config.base_url or saved_settings.base_url,
        temperature=config.temperature,
        max_tokens=config.max_tokens,
        json_mode=config.json_mode,
        timeout=config.timeout or saved_settings.timeout,
        fallback_provider=config.fallback_provider,
    )
    if disable_max_tokens and resolved.provider != "anthropic":
        return replace(resolved, max_tokens=None)
    return resolved


def _has_custom_jd(request: CreateRunRequest, context: GlobalContext) -> bool:
    source = request.inputs.jd_source or context.jd_source
    if source is None:
        return False
    if source.kind == "saved_context":
        return context.jd_source is not None
    if source.kind == "text":
        return bool(_clean_text(source.text))
    if source.kind == "uploaded_file":
        return bool(source.file_id)
    return False


def _mock_interview_context(
    *,
    target_role: str,
    jd: str,
    resume_text: str,
    has_custom_jd: bool,
    follow_up: str | None = None,
    conversation_context: str | None = None,
) -> str:
    jd_section = f"目标 JD：\n{jd}\n\n" if has_custom_jd else ""
    history_section = (
        f"\n\n此前对话上下文：\n{conversation_context}\n"
        if conversation_context
        else ""
    )
    follow_up_section = f"\n\n用户继续追问：\n{follow_up}\n" if follow_up else ""
    return (
        f"目标岗位：{target_role}\n\n"
        f"{jd_section}"
        "候选人简历：\n"
        f"{resume_text}\n\n"
        "任务：请基于候选人简历和目标岗位，从面试官角度设计可能追问的问题、参考回答、常见坑和回答复盘。"
        f"{history_section}"
        f"{follow_up_section}"
        "如果存在此前对话上下文，请把本轮追问当作连续面试对话处理，避免重复上一轮已充分回答的内容。"
    )


def _knowledge_follow_up_context(
    *,
    jd: str,
    base_topic: str | None,
    follow_up: str,
    conversation_context: str | None,
    has_custom_jd: bool,
) -> str:
    jd_section = f"可选 JD / 背景：\n{jd}\n\n" if has_custom_jd else ""
    topic_section = f"上一轮主题：{base_topic}\n\n" if _clean_text(base_topic) else ""
    history_section = (
        f"此前对话上下文：\n{conversation_context}\n\n"
        if conversation_context
        else ""
    )
    return (
        f"{jd_section}"
        f"{topic_section}"
        f"{history_section}"
        f"用户继续追问：\n{follow_up}\n\n"
        "任务：请直接回答这次追问，并在需要时回到上一轮主题或 JD 背景；"
        "如果存在此前对话上下文，请把本轮追问当作连续对话处理，承接已经讲过的概念、例子和用户关注点；"
        "不要忽略用户追问，也不要改回默认示例主题。"
    )


def _project_data(outputs: dict[str, Any]) -> dict[str, Any]:
    evidence = outputs.get("github_project_evidence.json") or []
    return {
        "ranking": outputs.get("ranking.json"),
        "repository_profiles": outputs.get("repository_profiles.json", []),
        "project_fit_evaluations": outputs.get("project_fit_evaluations.json", []),
        "evidence_count": len(evidence) if isinstance(evidence, list) else 0,
    }


def _profile_data(outputs: dict[str, Any]) -> dict[str, Any]:
    data: dict[str, Any] = {"profile_mode": outputs.get("profile_mode")}
    if "job_readiness_plan.json" in outputs:
        data["readiness_plan"] = outputs["job_readiness_plan.json"]
    if "resume_experience_rewrite.json" in outputs:
        data["experience_rewrite"] = outputs["resume_experience_rewrite.json"]
    if "resume_project_analysis.json" in outputs:
        data["project_analysis"] = outputs["resume_project_analysis.json"]
    return data


def _interview_data(outputs: dict[str, Any]) -> dict[str, Any]:
    return {
        "concept_sections": outputs.get("concept_sections", []),
        "concept_explainer_markdown": outputs.get("concept_explainer.md", ""),
        "questions": outputs.get("questions", []),
        "answer_checklist": _markdown_bullets(outputs.get("answer_checklist.md", "")),
    }


def _artifact_refs(out_dir: Path) -> list[ArtifactRef]:
    if not out_dir.exists():
        return []
    artifacts = []
    for path in sorted(item for item in out_dir.iterdir() if item.is_file()):
        artifacts.append(
            ArtifactRef(
                name=path.name,
                kind=_artifact_kind(path),
                path=str(path),
            )
        )
    return artifacts


def _artifact_kind(path: Path) -> ArtifactKind:
    if path.suffix == ".json":
        return "json"
    if path.suffix == ".md":
        return "markdown"
    if path.suffix == ".pdf":
        return "pdf"
    return "text"


def _markdown_bullets(markdown: object) -> list[str]:
    if not isinstance(markdown, str):
        return []
    items: list[str] = []
    for line in markdown.splitlines():
        stripped = line.strip()
        if stripped.startswith(("- ", "* ")):
            item = stripped[2:].strip()
            if item:
                items.append(item)
    return items
