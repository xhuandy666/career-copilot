"""Local secret store API schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field

from career_copilot_api.schemas.runs import LLMConfigRef


class LocalSecretUpsertRequest(BaseModel):
    """Request body for saving one provider secret locally."""

    value: str = Field(min_length=1)


class LocalSecretSummary(BaseModel):
    """Non-sensitive metadata for one locally saved provider secret."""

    provider: str
    has_secret: bool
    source_kind: str = "local_secret_store"
    updated_at: str | None = None


class LocalSecretList(BaseModel):
    """List response for local provider secrets."""

    secrets: list[LocalSecretSummary]
    count: int


class LocalSecretMutationResult(BaseModel):
    """Result returned after saving or deleting a local secret."""

    provider: str
    has_secret: bool
    source_kind: str = "local_secret_store"
    updated_at: str | None = None
    deleted: bool = False


class LLMValidationRequest(BaseModel):
    """Request body for a minimal provider round-trip validation."""

    llm: LLMConfigRef = Field(default_factory=LLMConfigRef)


class LLMValidationResult(BaseModel):
    """Non-sensitive result for a minimal provider validation."""

    ok: bool
    provider: str
    model: str | None = None
    sample: str
