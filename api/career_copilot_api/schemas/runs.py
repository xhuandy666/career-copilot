"""Run creation and status schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from career_copilot_api.schemas.common import ModuleKey, ModuleMode
from career_copilot_api.schemas.context import PrivacyConfig, SourceRef


class ApiKeySource(BaseModel):
    """How the API should resolve the provider secret."""

    kind: Literal["environment", "session_secret", "local_secret_store"] = "environment"
    value: str | None = None


class LLMConfigRef(BaseModel):
    """Web-facing LLM configuration without secret echoing."""

    provider: str | None = None
    model: str | None = None
    base_url: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    timeout: float | None = None
    json_mode: bool = True
    fallback_provider: str | None = None
    api_key_source: ApiKeySource = Field(default_factory=ApiKeySource)


class RunOverrides(BaseModel):
    """Optional per-run overrides not stored as global settings."""

    github_max_results: int | None = Field(default=None, ge=1, le=100)
    github_enrich_max_repos: int | None = Field(default=None, ge=1, le=50)
    github_search_timeout: float | None = Field(default=None, gt=0)


class RunInputs(BaseModel):
    """Inputs that are specific to one run and not global settings."""

    experience_source: SourceRef | None = None
    resume_source: SourceRef | None = None
    jd_source: SourceRef | None = None
    topic: str | None = None
    follow_up: str | None = None
    conversation_context: str | None = Field(default=None, max_length=12000)
    target_role: str | None = None
    questions: int | None = Field(default=None, ge=1, le=50)


class CreateRunRequest(BaseModel):
    """Create one module run from the web workbench."""

    module: ModuleKey
    mode: ModuleMode = None
    context_id: str = "ctx_local_default"
    inputs: RunInputs = Field(default_factory=RunInputs)
    overrides: RunOverrides = Field(default_factory=RunOverrides)
    llm: LLMConfigRef = Field(default_factory=LLMConfigRef)
    privacy: PrivacyConfig = Field(default_factory=PrivacyConfig)

    @model_validator(mode="after")
    def _mode_matches_module(self) -> CreateRunRequest:
        if self.module == "project" and self.mode is not None:
            raise ValueError("project does not accept a mode")
        if self.module == "profile" and self.mode not in {"readiness", "rewrite", "projects"}:
            raise ValueError("profile mode must be readiness, rewrite, or projects")
        if self.module == "interview" and self.mode not in {"knowledge_qa", "mock_interview"}:
            raise ValueError("interview mode must be knowledge_qa or mock_interview")
        return self
