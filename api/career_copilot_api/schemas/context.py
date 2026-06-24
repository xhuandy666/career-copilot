"""Settings and global context API schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SourceRef(BaseModel):
    """Reference to text, saved context, uploaded file, or artifact input."""

    kind: Literal["text", "saved_context", "uploaded_file", "artifact"]
    text: str | None = None
    file_id: str | None = None
    artifact_id: str | None = None


class TasteConfig(BaseModel):
    """User taste preferences for project and profile workflows."""

    prefer: list[str] = Field(default_factory=list)
    avoid: list[str] = Field(default_factory=list)


class PrivacyConfig(BaseModel):
    """Privacy defaults for sensitive user materials."""

    redact_pii: bool = True
    persist_raw_inputs: bool = False


class InterviewSettings(BaseModel):
    """Global interview settings."""

    topic: str | None = None
    questions: int = Field(default=5, ge=1, le=50)


class LLMSettings(BaseModel):
    """Non-secret provider settings persisted by the web workbench."""

    provider: str | None = None
    model: str | None = None
    base_url: str | None = None
    timeout: float | None = Field(default=None, gt=0)


class GlobalContext(BaseModel):
    """Default settings context saved by the web workbench."""

    context_id: str = "ctx_local_default"
    target_role: str = ""
    company_scope: str = ""
    time_budget: str = ""
    run_depth: str = "standard"
    taste: TasteConfig = Field(default_factory=TasteConfig)
    jd_source: SourceRef | None = None
    resume_source: SourceRef | None = None
    interview: InterviewSettings = Field(default_factory=InterviewSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    privacy: PrivacyConfig = Field(default_factory=PrivacyConfig)
    updated_at: str | None = None


class UpdateContextRequest(BaseModel):
    """Request body for updating the local default context."""

    target_role: str = ""
    company_scope: str = ""
    time_budget: str = ""
    run_depth: str = "standard"
    taste: TasteConfig = Field(default_factory=TasteConfig)
    jd_source: SourceRef | None = None
    resume_source: SourceRef | None = None
    interview: InterviewSettings = Field(default_factory=InterviewSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    privacy: PrivacyConfig = Field(default_factory=PrivacyConfig)
