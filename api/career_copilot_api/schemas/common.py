"""Shared API schema primitives."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

RunStatus = Literal["queued", "running", "cancelling", "needs_input", "succeeded", "failed", "cancelled"]
WorkflowStatus = Literal["pending", "running", "succeeded", "failed", "skipped"]
ModuleKey = Literal["project", "profile", "interview"]
ModuleMode = Literal["readiness", "rewrite", "projects", "knowledge_qa", "mock_interview"] | None
ArtifactKind = Literal["json", "markdown", "pdf", "text"]


class ApiError(BaseModel):
    """Structured error returned by API endpoints."""

    code: str
    message: str
    retryable: bool = False
    safe_to_show: bool = True
    details: dict[str, str] = Field(default_factory=dict)
    next_action: str = ""


class ArtifactRef(BaseModel):
    """One report artifact visible to the web UI."""

    name: str
    kind: ArtifactKind
    path: str


class WorkflowStep(BaseModel):
    """One workflow step for debug or advanced status views."""

    id: str
    label: str
    status: WorkflowStatus
    detail: str = ""


class RunMeta(BaseModel):
    """Non-sensitive metadata for a module run."""

    provider: str | None = None
    model: str | None = None
    target_role: str | None = None
    raw_inputs_saved: bool = False
    created_at: str | None = None
    updated_at: str | None = None
    queued_at: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    queue_wait_ms: int | None = None
    run_duration_ms: int | None = None


class HistoryRun(BaseModel):
    """Non-sensitive summary for the web history table."""

    run_id: str
    module: ModuleKey
    mode: ModuleMode = None
    status: RunStatus
    target_role: str
    provider: str
    model: str
    created_at: str
    updated_at: str | None = None
    artifacts: int = 0
    raw_inputs_saved: bool = False


class ApiEnvelope(BaseModel):
    """Unified response envelope for V0.2 API calls."""

    request_id: str
    run_id: str | None = None
    status: RunStatus
    module: ModuleKey | None = None
    mode: ModuleMode = None
    data: dict[str, Any] | None = None
    workflow_steps: list[WorkflowStep] = Field(default_factory=list)
    artifacts: list[ArtifactRef] = Field(default_factory=list)
    error: ApiError | None = None
    meta: RunMeta = Field(default_factory=RunMeta)
