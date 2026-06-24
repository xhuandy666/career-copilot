"""FastAPI application for the V0.2 Career Copilot web API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from career_copilot_api.routes import (
    artifacts,
    context,
    feedback,
    files,
    health,
    llm,
    runs,
    secrets,
)
from career_copilot_api.schemas.common import ApiEnvelope, ApiError
from career_copilot_api.services.artifact_service import ArtifactService
from career_copilot_api.services.context_service import ContextService
from career_copilot_api.services.feedback_service import FeedbackService
from career_copilot_api.services.file_service import FileService
from career_copilot_api.services.run_service import (
    RunConcurrencyConfig,
)
from career_copilot_api.services.runner_service import ModuleRunner
from career_copilot_api.services.runtime_factory import (
    create_run_runtime,
    create_run_service,
)
from career_copilot_api.services.secret_service import SecretService
from career_copilot_api.services.session_service import (
    InvalidSessionIdError,
    SessionServiceRegistry,
)


def create_app() -> FastAPI:
    """Create the FastAPI application with local services."""
    app = FastAPI(title="Career Copilot API", version="0.2-local")
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^http://(127\.0\.0\.1|localhost):\d+$",
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )
    app.state.context_service = ContextService()
    app.state.feedback_service = FeedbackService()
    app.state.file_service = FileService()
    app.state.secret_service = SecretService()
    app.state.run_concurrency_config = RunConcurrencyConfig.from_env()
    app.state.run_runtime = create_run_runtime(concurrency_config=app.state.run_concurrency_config)
    app.state.run_concurrency_limiter = app.state.run_runtime.limiter
    app.state.run_executor = ThreadPoolExecutor(max_workers=app.state.run_concurrency_config.workers)
    app.state.session_service_registry = SessionServiceRegistry(
        executor=app.state.run_executor,
        runtime=app.state.run_runtime,
    )
    app.state.run_service = create_run_service(
        context_service=app.state.context_service,
        runner=ModuleRunner(
            file_service=app.state.file_service,
            secret_service=app.state.secret_service,
        ),
        runtime=app.state.run_runtime,
        executor=app.state.run_executor,
        session_id="legacy",
    )
    app.state.artifact_service = ArtifactService(app.state.run_service)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(InvalidSessionIdError, invalid_session_error_handler)
    app.include_router(health.router)
    app.include_router(context.router)
    app.include_router(feedback.router)
    app.include_router(files.router)
    app.include_router(secrets.router)
    app.include_router(llm.router)
    app.include_router(runs.router)
    app.include_router(artifacts.router)
    return app


async def validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Return FastAPI request validation errors with the API envelope shape."""
    del request
    error_count = len(exc.errors()) if isinstance(exc, RequestValidationError) else 1
    envelope = ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        status="needs_input",
        error=ApiError(
            code="request_validation_failed",
            message="Request payload does not match the API contract.",
            retryable=True,
            safe_to_show=True,
            details={"errors": str(error_count)},
            next_action="请检查请求字段、module/mode 组合和数值范围后重试。",
        ),
    )
    return JSONResponse(status_code=422, content=envelope.model_dump(mode="json"))


async def invalid_session_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Return a safe envelope for invalid anonymous session headers."""
    del request, exc
    envelope = ApiEnvelope(
        request_id=f"req_{uuid4().hex[:12]}",
        status="failed",
        error=ApiError(
            code="invalid_session_id",
            message="Invalid browser session id.",
            retryable=True,
            safe_to_show=True,
            next_action="请刷新页面重新建立匿名会话后再试。",
        ),
    )
    return JSONResponse(status_code=400, content=envelope.model_dump(mode="json"))


app = create_app()
