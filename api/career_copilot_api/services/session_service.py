"""Anonymous browser-session isolation for the no-login demo API."""

from __future__ import annotations

import os
import re
from concurrent.futures import Executor
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Any

from career_copilot_api.services.artifact_service import ArtifactService
from career_copilot_api.services.context_service import ContextService
from career_copilot_api.services.file_service import FileService
from career_copilot_api.services.run_service import RunService
from career_copilot_api.services.run_store import WebRunStore
from career_copilot_api.services.runner_service import ModuleRunner
from career_copilot_api.services.runtime_factory import RunRuntime, create_run_service
from career_copilot_api.services.secret_service import SecretService

SESSION_HEADER = "X-Career-Session-Id"
DEFAULT_SESSION_ROOT = Path(".career-agent/sessions")
SESSION_ROOT_ENV = "CAREER_COPILOT_SESSION_ROOT"
SESSION_ID_RE = re.compile(r"ccs_[A-Za-z0-9_-]{24,96}")


@dataclass(frozen=True)
class SessionServices:
    """Services scoped to one anonymous browser session."""

    context_service: ContextService
    file_service: FileService
    secret_service: SecretService
    run_service: RunService
    artifact_service: ArtifactService


class InvalidSessionIdError(ValueError):
    """Raised when a browser session id cannot be used for local storage."""


class SessionServiceRegistry:
    """Create and cache local services for anonymous session IDs.

    Requests without a session id keep using the legacy app-scoped services so
    local development clients and existing tests remain backward compatible.
    """

    def __init__(
        self,
        *,
        root: Path | str | None = None,
        reports_root: Path | str = Path("reports/web"),
        executor: Executor | None = None,
        runtime: RunRuntime | None = None,
        concurrency_limiter: Any | None = None,
    ):
        """Create a registry rooted at the local anonymous-session directory."""
        self.root = _resolve_session_root(root)
        self.reports_root = Path(reports_root)
        self.executor = executor
        self.runtime = runtime
        self.concurrency_limiter = concurrency_limiter
        self._services: dict[str, SessionServices] = {}
        self._lock = Lock()

    def services_for(self, session_id: str) -> SessionServices:
        """Return per-session services for a validated browser session id."""
        validated = validate_session_id(session_id)
        with self._lock:
            existing = self._services.get(validated)
            if existing is not None:
                return existing
            session_root = self.root / validated
            context_service = ContextService(session_root / "web-context.json")
            file_service = FileService(session_root / "uploads")
            secret_service = SecretService(session_root / "web-secrets.json")
            runner = ModuleRunner(
                self.reports_root / "sessions" / validated,
                file_service=file_service,
                secret_service=secret_service,
            )
            if self.runtime is None:
                run_service = RunService(
                    context_service,
                    runner,
                    executor=self.executor,
                    store=WebRunStore(session_root / "web-runs.sqlite3"),
                    concurrency_limiter=self.concurrency_limiter,
                    session_id=validated,
                )
            else:
                run_service = create_run_service(
                    context_service=context_service,
                    runner=runner,
                    runtime=self.runtime,
                    executor=self.executor,
                    store=WebRunStore(session_root / "web-runs.sqlite3"),
                    session_id=validated,
                )
            services = SessionServices(
                context_service=context_service,
                file_service=file_service,
                secret_service=secret_service,
                run_service=run_service,
                artifact_service=ArtifactService(run_service),
            )
            self._services[validated] = services
            return services


def validate_session_id(value: str) -> str:
    """Validate the anonymous browser session id used for storage isolation."""
    session_id = value.strip()
    if not SESSION_ID_RE.fullmatch(session_id):
        raise InvalidSessionIdError("Invalid Career Copilot session id.")
    return session_id


def _resolve_session_root(root: Path | str | None) -> Path:
    if root is not None:
        return Path(root)
    configured = os.getenv(SESSION_ROOT_ENV)
    if configured:
        return Path(configured)
    return DEFAULT_SESSION_ROOT
