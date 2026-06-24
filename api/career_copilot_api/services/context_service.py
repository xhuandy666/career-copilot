"""Local settings context service."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

from career_copilot_api.schemas.context import (
    GlobalContext,
    SourceRef,
    UpdateContextRequest,
)

DEFAULT_CONTEXT_PATH = Path(".career-agent/web-context.json")


class ContextService:
    """Read and write the local default web context."""

    def __init__(self, path: Path | str = DEFAULT_CONTEXT_PATH):
        """Create a context service backed by one local JSON file."""
        self.path = Path(path)

    def get_default_context(self) -> GlobalContext:
        """Return the local default context, creating an empty one if needed."""
        if not self.path.exists():
            return GlobalContext(updated_at=_now())
        with self.path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        return GlobalContext.model_validate(payload)

    def update_default_context(self, request: UpdateContextRequest) -> GlobalContext:
        """Persist a new local default context without triggering workflows."""
        context = GlobalContext(**request.model_dump(), updated_at=_now())
        if not context.privacy.persist_raw_inputs:
            context = context.model_copy(
                update={
                    "jd_source": _drop_raw_text_source(context.jd_source),
                    "resume_source": _drop_raw_text_source(context.resume_source),
                }
            )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("w", encoding="utf-8") as handle:
            json.dump(context.model_dump(mode="json"), handle, ensure_ascii=False, indent=2)
        os.chmod(self.path, 0o600)
        return context


def _drop_raw_text_source(source: SourceRef | None) -> SourceRef | None:
    if source is not None and source.kind == "text":
        return None
    return source


def _now() -> str:
    return datetime.now(UTC).isoformat()
