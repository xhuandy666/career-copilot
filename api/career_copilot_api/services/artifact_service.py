"""Artifact browsing service for completed local runs."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from career_copilot_api.schemas.common import ApiEnvelope, ApiError, ArtifactRef
from career_copilot_api.services.run_service import RunService


class ArtifactService:
    """Read artifacts that were indexed on a run envelope."""

    def __init__(self, run_service: RunService):
        """Create a service that resolves artifacts through the run registry."""
        self.run_service = run_service

    def list_artifacts(self, run_id: str) -> ApiEnvelope:
        """Return artifact refs for one run."""
        run = self.run_service.get_run(run_id)
        if run.error and run.error.code == "run_not_found":
            return _artifact_error(run_id, "run_not_found", f"Run '{run_id}' was not found.")
        return ApiEnvelope(
            request_id=f"req_{uuid4().hex[:12]}",
            run_id=run_id,
            status=run.status,
            module=run.module,
            mode=run.mode,
            data={"artifact_count": len(run.artifacts)},
            workflow_steps=run.workflow_steps,
            artifacts=run.artifacts,
            error=run.error,
            meta=run.meta,
        )

    def read_artifact(self, run_id: str, artifact_name: str) -> ApiEnvelope:
        """Return UTF-8 artifact content for one artifact indexed by the run."""
        run = self.run_service.get_run(run_id)
        if run.error and run.error.code == "run_not_found":
            return _artifact_error(run_id, "run_not_found", f"Run '{run_id}' was not found.")
        artifact = _find_artifact(run.artifacts, artifact_name)
        if artifact is None:
            return _artifact_error(
                run_id,
                "artifact_not_found",
                f"Artifact '{artifact_name}' was not found for run '{run_id}'.",
            )
        path = Path(artifact.path)
        if not path.is_file():
            return _artifact_error(
                run_id,
                "artifact_not_found",
                f"Artifact '{artifact.name}' is no longer available on disk.",
            )
        content = path.read_text(encoding="utf-8")
        return ApiEnvelope(
            request_id=f"req_{uuid4().hex[:12]}",
            run_id=run_id,
            status=run.status,
            module=run.module,
            mode=run.mode,
            data={
                "artifact": artifact.model_dump(mode="json"),
                "content": content,
                "download_filename": artifact.name,
            },
            workflow_steps=run.workflow_steps,
            artifacts=run.artifacts,
            error=run.error,
            meta=run.meta,
        )

    def export_markdown(self, run_id: str) -> ApiEnvelope:
        """Return a single Markdown document composed from run Markdown artifacts."""
        run = self.run_service.get_run(run_id)
        if run.error and run.error.code == "run_not_found":
            return _artifact_error(run_id, "run_not_found", f"Run '{run_id}' was not found.")
        markdown_artifacts = [artifact for artifact in run.artifacts if artifact.kind == "markdown"]
        sections: list[str] = []
        for artifact in markdown_artifacts:
            path = Path(artifact.path)
            if not path.is_file():
                return _artifact_error(
                    run_id,
                    "artifact_not_found",
                    f"Artifact '{artifact.name}' is no longer available on disk.",
                )
            content = path.read_text(encoding="utf-8").strip()
            sections.append(f"## {artifact.name}\n\n{content}")
        if not sections:
            return _artifact_error(
                run_id,
                "artifact_not_found",
                f"Run '{run_id}' does not have Markdown artifacts to export.",
            )
        document = f"# Career Copilot Run Export\n\nRun: `{run_id}`\n\n" + "\n\n---\n\n".join(sections) + "\n"
        return ApiEnvelope(
            request_id=f"req_{uuid4().hex[:12]}",
            run_id=run_id,
            status=run.status,
            module=run.module,
            mode=run.mode,
            data={
                "content": document,
                "download_filename": f"{run_id}-artifacts.md",
                "format": "markdown",
                "artifact_count": len(markdown_artifacts),
            },
            workflow_steps=run.workflow_steps,
            artifacts=run.artifacts,
            error=run.error,
            meta=run.meta,
        )


def _find_artifact(artifacts: list[ArtifactRef], artifact_name: str) -> ArtifactRef | None:
    if Path(artifact_name).name != artifact_name:
        return None
    for artifact in artifacts:
        if artifact.name == artifact_name:
            return artifact
    return None


def _artifact_error(run_id: str, code: str, message: str) -> ApiEnvelope:
    return ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        run_id=run_id,
        status="failed",
        error=ApiError(
            code=code,
            message=message,
            retryable=False,
            safe_to_show=True,
            next_action="请确认 run_id 与 artifact 名称来自当前运行结果。",
        ),
    )
