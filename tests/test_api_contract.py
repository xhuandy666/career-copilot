"""Contract tests for the V0.2 FastAPI skeleton."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from time import monotonic, sleep, time
from typing import Any
from urllib.parse import quote

from career_copilot_api.main import create_app
from career_copilot_api.schemas.common import ApiEnvelope
from career_copilot_api.schemas.context import GlobalContext
from career_copilot_api.schemas.runs import CreateRunRequest
from career_copilot_api.services.artifact_service import ArtifactService
from career_copilot_api.services.context_service import ContextService
from career_copilot_api.services.feedback_service import (
    FeedbackNotConfiguredError,
    FeedbackService,
)
from career_copilot_api.services.file_service import FileService
from career_copilot_api.services.redis_runtime import (
    RedisRunConcurrencyLimiter,
    RedisRunQueue,
    RedisRunStateStore,
    RedisRuntimeConfig,
)
from career_copilot_api.services.run_payload_store import RunPayloadStore
from career_copilot_api.services.run_service import (
    RunConcurrencyConfig,
    RunConcurrencyLimiter,
    RunService,
)
from career_copilot_api.services.run_store import WebRunStore
from career_copilot_api.services.runner_service import ModuleRunner
from career_copilot_api.services.runtime_factory import RunRuntime
from career_copilot_api.services.secret_service import SecretService
from career_copilot_api.services.session_service import SessionServiceRegistry
from fastapi.testclient import TestClient

from career_agent.engine import CareerAgentLLMError
from career_agent.io import MAX_INPUT_FILE_BYTES
from career_agent.llm import LLMConfig


def _client(
    tmp_path: Path,
    *,
    concurrency_config: RunConcurrencyConfig | None = None,
) -> TestClient:
    app = create_app()
    concurrency_config = concurrency_config or RunConcurrencyConfig()
    run_executor = ThreadPoolExecutor(max_workers=concurrency_config.workers)
    run_limiter = RunConcurrencyLimiter(concurrency_config)
    app.state.run_concurrency_config = concurrency_config
    app.state.run_executor = run_executor
    app.state.run_concurrency_limiter = run_limiter
    app.state.run_runtime = RunRuntime(
        backend_config=RedisRuntimeConfig(backend="threadpool"),
        concurrency_config=concurrency_config,
        limiter=run_limiter,
    )
    context_service = ContextService(tmp_path / "web-context.json")
    app.state.context_service = context_service
    file_service = FileService(tmp_path / "uploads")
    app.state.file_service = file_service
    secret_service = SecretService(tmp_path / "web-secrets.json")
    app.state.secret_service = secret_service
    app.state.run_service = RunService(
        context_service,
        ModuleRunner(tmp_path / "reports", file_service=file_service, secret_service=secret_service),
        executor=run_executor,
        store=WebRunStore(tmp_path / "web-runs.sqlite3"),
        concurrency_limiter=run_limiter,
    )
    app.state.artifact_service = ArtifactService(app.state.run_service)
    app.state.session_service_registry = SessionServiceRegistry(
        root=tmp_path / "sessions",
        reports_root=tmp_path / "reports",
        executor=run_executor,
        runtime=app.state.run_runtime,
    )
    return TestClient(app)


class FakeRedis:
    """Small Redis subset for API contract tests."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.sets: dict[str, set[str]] = {}
        self.hashes: dict[str, dict[str, str]] = {}
        self.lists: dict[str, list[str]] = {}

    def ping(self) -> bool:
        return True

    def setex(self, key: str, ttl: int, value: str) -> None:
        del ttl
        self.values[key] = value

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def exists(self, key: str) -> int:
        return 1 if key in self.values else 0

    def delete(self, *keys: str) -> None:
        for key in keys:
            self.values.pop(key, None)
            self.sets.pop(key, None)
            self.hashes.pop(key, None)
            self.lists.pop(key, None)

    def lpush(self, key: str, value: str) -> None:
        self.lists.setdefault(key, []).insert(0, value)

    def brpop(self, key: str, timeout: int = 0) -> tuple[str, str] | None:
        del timeout
        items = self.lists.get(key) or []
        if not items:
            return None
        return key, items.pop()

    def scard(self, key: str) -> int:
        return len(self.sets.get(key, set()))

    def sadd(self, key: str, value: str) -> None:
        self.sets.setdefault(key, set()).add(value)

    def srem(self, key: str, value: str) -> None:
        self.sets.setdefault(key, set()).discard(value)

    def hset(
        self,
        key: str,
        name: str | None = None,
        value: str | None = None,
        mapping: dict[str, str] | None = None,
    ) -> None:
        if mapping is not None:
            self.hashes.setdefault(key, {}).update(mapping)
        elif name is not None and value is not None:
            self.hashes.setdefault(key, {})[name] = value

    def hget(self, key: str, field: str) -> str | None:
        return self.hashes.get(key, {}).get(field)

    def expire(self, key: str, ttl: int) -> None:
        del key, ttl

    def pipeline(self) -> "FakeRedis":
        return self

    def execute(self) -> list[object]:
        return []


def _redis_client(tmp_path: Path, fake: FakeRedis, *, concurrency_config: RunConcurrencyConfig | None = None) -> TestClient:
    app = create_app()
    concurrency_config = concurrency_config or RunConcurrencyConfig()
    backend_config = RedisRuntimeConfig(
        backend="redis",
        url="redis://fake",
        key_prefix="test",
        queue_name="runs",
    )
    runtime = RunRuntime(
        backend_config=backend_config,
        concurrency_config=concurrency_config,
        limiter=RedisRunConcurrencyLimiter(fake, concurrency_config, backend_config),
        redis_client=fake,
        state_store=RedisRunStateStore(fake, backend_config),
        queue=RedisRunQueue(fake, backend_config),
        payload_store=RunPayloadStore(tmp_path / "run-payloads"),
    )
    app.state.run_runtime = runtime
    app.state.run_concurrency_config = concurrency_config
    app.state.run_concurrency_limiter = runtime.limiter
    context_service = ContextService(tmp_path / "web-context.json")
    app.state.context_service = context_service
    file_service = FileService(tmp_path / "uploads")
    app.state.file_service = file_service
    secret_service = SecretService(tmp_path / "web-secrets.json")
    app.state.secret_service = secret_service
    from career_copilot_api.services.runtime_factory import create_run_service

    app.state.run_service = create_run_service(
        context_service=context_service,
        runner=ModuleRunner(tmp_path / "reports", file_service=file_service, secret_service=secret_service),
        runtime=runtime,
        store=WebRunStore(tmp_path / "web-runs.sqlite3"),
        session_id="legacy",
    )
    app.state.artifact_service = ArtifactService(app.state.run_service)
    app.state.session_service_registry = SessionServiceRegistry(
        root=tmp_path / "sessions",
        reports_root=tmp_path / "reports",
        runtime=runtime,
    )
    return TestClient(app)


def _fake_profile_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
    del inputs
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "resume_experience_rewrite.md").write_text("改写后的经历", encoding="utf-8")
    (out_dir / "resume_experience_rewrite.json").write_text(
        '{"rewritten_bullets": ["改写后的经历"]}',
        encoding="utf-8",
    )
    return {
        "profile_mode": "rewrite",
        "resume_experience_rewrite.md": "改写后的经历",
        "resume_experience_rewrite.json": {"rewritten_bullets": ["改写后的经历"]},
        "llm_meta": {"resume_experience_rewrite": {"used": True}},
    }


def _fake_profile_project_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
    del inputs
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "resume_project_analysis.md").write_text("已有项目分析", encoding="utf-8")
    (out_dir / "resume_project_analysis.json").write_text(
        '{"recommended_order": ["Career Copilot Agent"], "project_cards": [], "overall_risks": []}',
        encoding="utf-8",
    )
    return {
        "profile_mode": "projects",
        "resume_project_analysis.md": "已有项目分析",
        "resume_project_analysis.json": {
            "recommended_order": ["Career Copilot Agent"],
            "project_cards": [],
            "overall_risks": [],
        },
        "llm_meta": {"resume_project_analysis": {"used": True}},
    }


def _fake_interview_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
    del inputs
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "concept_explainer.md").write_text("讲义", encoding="utf-8")
    (out_dir / "interview_questions.json").write_text("[]", encoding="utf-8")
    (out_dir / "answer_checklist.md").write_text("- 先讲事实\n- 再讲取舍", encoding="utf-8")
    return {
        "concept_sections": [
            {
                "title": "Memory",
                "summary": "区分短期上下文和长期偏好。",
                "details": ["上下文不等于记忆。"],
                "engineering_notes": ["敏感信息默认不持久化。"],
            }
        ],
        "concept_explainer.md": "讲义",
        "questions": [],
        "answer_checklist.md": "- 先讲事实\n- 再讲取舍",
    }


def _minimal_docx(path: Path, text: str) -> None:
    import zipfile

    xml_text = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>"
        f"{text}"
        "</w:t></w:r></w:p></w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "")
        archive.writestr("word/document.xml", xml_text)


def _fake_project_outputs(out_dir: Path, *, main_project: str = "demo") -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "candidate_projects.md").write_text("候选项目", encoding="utf-8")
    (out_dir / "resume_project_bullets.md").write_text("简历 bullet", encoding="utf-8")
    (out_dir / "project_interview_qa.md").write_text("项目问答", encoding="utf-8")
    (out_dir / "github_search_results.json").write_text("[]", encoding="utf-8")
    (out_dir / "github_project_evidence.json").write_text("[]", encoding="utf-8")
    (out_dir / "repository_profiles.json").write_text("[]", encoding="utf-8")
    (out_dir / "project_fit_evaluations.json").write_text("[]", encoding="utf-8")
    (out_dir / "ranking.json").write_text(
        f'{{"main_project": "{main_project}", "candidates": []}}',
        encoding="utf-8",
    )
    return {
        "candidate_projects.md": "候选项目",
        "resume_project_bullets.md": "简历 bullet",
        "project_interview_qa.md": "项目问答",
        "github_search_results.json": [],
        "github_project_evidence.json": [],
        "ranking.json": {"main_project": main_project, "candidates": []},
        "repository_profiles.json": [],
        "project_fit_evaluations.json": [],
    }


def _clear_llm_env(monkeypatch: Any) -> None:
    for key in (
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "DEEPSEEK_API_KEY",
        "DASHSCOPE_API_KEY",
        "MOONSHOT_API_KEY",
        "OPENROUTER_API_KEY",
        "CUSTOM_LLM_API_KEY",
        "LLM_PROVIDER",
        "MODEL",
    ):
        monkeypatch.delenv(key, raising=False)


def _wait_for_terminal_run(
    client: TestClient,
    run_id: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 2.0,
) -> dict[str, Any]:
    deadline = monotonic() + timeout
    latest: dict[str, Any] | None = None
    while monotonic() < deadline:
        response = client.get(f"/api/runs/{run_id}", headers=headers)
        assert response.status_code == 200
        latest = response.json()
        if latest["status"] not in {"queued", "running", "cancelling"}:
            return latest
        sleep(0.01)
    raise AssertionError(f"Run {run_id} did not finish in time; latest={latest}")


def _project_run_payload(
    *,
    jd_text: str = "Per-run JD",
    resume_text: str = "Per-run Resume",
    session_key: str | None = None,
) -> dict[str, Any]:
    llm: dict[str, Any] = {"provider": "qwen", "model": "qwen-plus"}
    if session_key is not None:
        llm["api_key_source"] = {"kind": "session_secret", "value": session_key}
    return {
        "module": "project",
        "mode": None,
        "context_id": "ctx_local_default",
        "inputs": {
            "jd_source": {"kind": "text", "text": jd_text},
            "resume_source": {"kind": "text", "text": resume_text},
        },
        "llm": llm,
        "privacy": {"redact_pii": True, "persist_raw_inputs": False},
    }


def test_run_concurrency_config_reads_env_with_safe_defaults(monkeypatch: Any) -> None:
    monkeypatch.setenv("CAREER_COPILOT_RUN_WORKERS", "4")
    monkeypatch.setenv("CAREER_COPILOT_MAX_ACTIVE_RUNS", "20")
    monkeypatch.setenv("CAREER_COPILOT_MAX_SESSION_ACTIVE_RUNS", "2")
    monkeypatch.setenv("CAREER_COPILOT_MAX_SESSION_RUNNING_RUNS", "1")

    config = RunConcurrencyConfig.from_env()

    assert config.workers == 4
    assert config.max_active_runs == 20
    assert config.max_session_active_runs == 2
    assert config.max_session_running_runs == 1

    monkeypatch.setenv("CAREER_COPILOT_RUN_WORKERS", "not-a-number")
    monkeypatch.setenv("CAREER_COPILOT_MAX_ACTIVE_RUNS", "0")
    monkeypatch.setenv("CAREER_COPILOT_MAX_SESSION_ACTIVE_RUNS", "-1")
    monkeypatch.setenv("CAREER_COPILOT_MAX_SESSION_RUNNING_RUNS", "")

    config = RunConcurrencyConfig.from_env()

    assert config.workers == 2
    assert config.max_active_runs == 20
    assert config.max_session_active_runs == 2
    assert config.max_session_running_runs == 1


def test_module_runner_maps_web_request_to_career_inputs(tmp_path: Path, monkeypatch: Any) -> None:
    captured: dict[str, Any] = {}

    def fake_profile_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        captured["inputs"] = inputs
        return _fake_profile_outputs(inputs, out_dir)

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        fake_profile_outputs,
    )
    request = CreateRunRequest.model_validate(
        {
            "module": "profile",
            "mode": "rewrite",
            "inputs": {
                "experience_source": {
                    "kind": "text",
                    "text": "参与 Agent 项目，联系方式 13812345678",
                }
            },
            "llm": {
                "provider": "deepseek",
                "model": "deepseek-chat",
                "api_key_source": {"kind": "session_secret", "value": "test-key"},
            },
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        }
    )
    context = GlobalContext.model_validate(
        {
            "target_role": "Agent开发实习生",
            "time_budget": "4天",
            "taste": {"prefer": ["Python"], "avoid": ["多卡训练"]},
            "jd_source": {
                "kind": "text",
                "text": "联系邮箱 hr@example.com，电话 13912345678",
            },
            "resume_source": {
                "kind": "text",
                "text": "候选人邮箱 user@example.com，熟悉 FastAPI",
            },
        }
    )

    result = ModuleRunner(tmp_path).run(request, context, "run_test")

    inputs = captured["inputs"]
    assert inputs.profile_mode == "rewrite"
    assert inputs.target_role == "Agent开发实习生"
    assert inputs.time_budget == "4天"
    assert inputs.taste["prefer_tags"] == ["Python"]
    assert inputs.taste["avoid_tags"] == ["多卡训练"]
    assert "[REDACTED_EMAIL]" in inputs.jd
    assert "[REDACTED_PHONE]" in inputs.jd
    assert inputs.resume_text == inputs.experience_text
    assert "[REDACTED_PHONE]" in inputs.experience_text
    assert inputs.llm_config.provider == "deepseek"
    assert inputs.llm_config.api_key == "test-key"
    assert result.artifacts


def test_health_reports_local_api() -> None:
    client = _client(Path("/tmp/career-copilot-api-test-health"))

    response = client.get("/api/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["version"] == "0.2-local"
    assert "qwen" in payload["llm_providers"]


def test_llm_validate_uses_current_config_without_echoing_api_key(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    captured: dict[str, Any] = {}

    def fake_generate(self: object, prompt: str, system: str | None = None) -> str:
        del system
        config: LLMConfig = self.config  # type: ignore[attr-defined]
        captured["prompt"] = prompt
        captured["api_key"] = config.api_key
        captured["max_tokens"] = config.max_tokens
        captured["json_mode"] = config.json_mode
        return "可用"

    monkeypatch.setattr("career_copilot_api.routes.llm.LLMClient.generate", fake_generate)
    client = _client(tmp_path)

    response = client.post(
        "/api/llm/validate",
        json={
            "llm": {
                "provider": "qwen",
                "model": "qwen-plus",
                "timeout": 180,
                "api_key_source": {"kind": "session_secret", "value": "secret-key"},
            }
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "succeeded"
    assert payload["data"]["ok"] is True
    assert payload["data"]["provider"] == "qwen"
    assert payload["data"]["sample"] == "可用"
    assert "secret-key" not in str(payload)
    assert captured["api_key"] == "secret-key"
    assert captured["max_tokens"] == 16
    assert captured["json_mode"] is False


def test_local_secret_store_saves_metadata_without_echoing_secret(tmp_path: Path) -> None:
    client = _client(tmp_path)

    save_response = client.put("/api/secrets/qwen", json={"value": "dashscope-secret"})
    list_response = client.get("/api/secrets")
    secret_path = tmp_path / "web-secrets.json"
    rendered_list = str(list_response.json())

    assert save_response.status_code == 200
    assert save_response.json()["data"]["provider"] == "qwen"
    assert save_response.json()["data"]["has_secret"] is True
    assert "dashscope-secret" not in str(save_response.json())
    assert list_response.status_code == 200
    assert list_response.json()["data"]["count"] == 1
    assert list_response.json()["data"]["secrets"][0]["source_kind"] == "local_secret_store"
    assert "dashscope-secret" not in rendered_list
    assert secret_path.stat().st_mode & 0o777 == 0o600

    delete_response = client.delete("/api/secrets/qwen")
    after_delete = client.get("/api/secrets")

    assert delete_response.status_code == 200
    assert delete_response.json()["data"]["deleted"] is True
    assert after_delete.json()["data"]["count"] == 0


def test_local_secret_store_rejects_unsupported_provider(tmp_path: Path) -> None:
    client = _client(tmp_path)

    response = client.put("/api/secrets/not-a-provider", json={"value": "secret"})

    assert response.status_code == 422
    payload = response.json()
    assert payload["status"] == "failed"
    assert payload["error"]["code"] == "secret_store_failed"
    assert "value" not in str(payload)


def test_feedback_endpoint_sends_email_without_echoing_message(tmp_path: Path) -> None:
    class FakeFeedbackService(FeedbackService):
        def __init__(self) -> None:
            self.sent: list[dict[str, str | None]] = []

        def send(self, feedback: object, *, session_id: str | None = None) -> None:
            self.sent.append(
                {
                    "message": getattr(feedback, "message"),
                    "contact": getattr(feedback, "contact"),
                    "session_id": session_id,
                }
            )

    client = _client(tmp_path)
    fake_service = FakeFeedbackService()
    client.app.state.feedback_service = fake_service

    response = client.post(
        "/api/feedback",
        headers={"X-Career-Session-Id": "ccs_FEEDBACKSESSION00000001"},
        json={
            "category": "bug",
            "message": "项目研究运行时点击取消后没有反馈，希望能看到取消中。",
            "contact": "tester@example.com",
            "page_url": "https://demo.example.com/project",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "succeeded"
    assert payload["data"] == {"sent": True}
    assert "项目研究运行时点击取消后没有反馈" not in str(payload)
    assert fake_service.sent == [
        {
            "message": "项目研究运行时点击取消后没有反馈，希望能看到取消中。",
            "contact": "tester@example.com",
            "session_id": "ccs_FEEDBACKSESSION00000001",
        }
    ]


def test_feedback_endpoint_returns_safe_error_when_email_not_configured(tmp_path: Path) -> None:
    class FakeFeedbackService(FeedbackService):
        def send(self, feedback: object, *, session_id: str | None = None) -> None:
            del feedback, session_id
            raise FeedbackNotConfiguredError("Feedback email is not configured.")

    client = _client(tmp_path)
    client.app.state.feedback_service = FakeFeedbackService()

    response = client.post(
        "/api/feedback",
        json={
            "category": "suggestion",
            "message": "希望增加一个可以提交产品建议的小窗口。",
        },
    )

    assert response.status_code == 409
    payload = response.json()
    assert payload["status"] == "failed"
    assert payload["error"]["code"] == "feedback_not_configured"
    assert payload["error"]["safe_to_show"] is True
    assert "希望增加一个可以提交产品建议的小窗口" not in str(payload)


def test_run_uses_local_secret_store_api_key(tmp_path: Path, monkeypatch: Any) -> None:
    captured: dict[str, Any] = {}

    def fake_profile_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        captured["api_key"] = getattr(getattr(inputs, "llm_config", None), "api_key", None)
        return _fake_profile_outputs(inputs, out_dir)

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        fake_profile_outputs,
    )
    client = _client(tmp_path)
    client.put("/api/secrets/qwen", json={"value": "local-qwen-key"})

    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {"kind": "text", "text": "Resume"},
                "experience_source": {"kind": "text", "text": "经历"},
            },
            "llm": {
                "provider": "qwen",
                "model": "qwen-plus",
                "api_key_source": {"kind": "local_secret_store"},
            },
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )
    final_payload = _wait_for_terminal_run(client, response.json()["run_id"])

    assert response.status_code == 200
    assert final_payload["status"] == "succeeded"
    assert captured["api_key"] == "local-qwen-key"
    assert "local-qwen-key" not in str(final_payload)


def test_run_reports_missing_local_secret_store_key(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        _fake_profile_outputs,
    )
    client = _client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {"kind": "text", "text": "Resume"},
                "experience_source": {"kind": "text", "text": "经历"},
            },
            "llm": {
                "provider": "qwen",
                "model": "qwen-plus",
                "api_key_source": {"kind": "local_secret_store"},
            },
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )
    final_payload = _wait_for_terminal_run(client, response.json()["run_id"])

    assert response.status_code == 200
    assert final_payload["status"] == "failed"
    assert final_payload["error"]["code"] == "local_secret_missing"


def test_context_update_does_not_create_run(tmp_path: Path) -> None:
    client = _client(tmp_path)

    response = client.put(
        "/api/context/default",
        json={
            "target_role": "Agent开发实习生",
            "company_scope": "中国互联网/AI",
            "time_budget": "4天",
            "run_depth": "standard",
            "taste": {"prefer": ["Python"], "avoid": []},
            "jd_source": {"kind": "text", "text": "JD"},
            "resume_source": {"kind": "text", "text": "Resume"},
            "interview": {"topic": "Memory", "questions": 3},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["context_id"] == "ctx_local_default"
    assert payload["target_role"] == "Agent开发实习生"
    assert not hasattr(client.app.state, "latest_run_id")


def test_browser_sessions_isolate_context_uploads_secrets_runs_and_artifacts(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        _fake_profile_outputs,
    )
    client = _client(tmp_path)
    session_a = {"X-Career-Session-Id": "ccs_AAAAAAAAAAAAAAAAAAAAAAAA"}
    session_b = {"X-Career-Session-Id": "ccs_BBBBBBBBBBBBBBBBBBBBBBBB"}

    context_response = client.put(
        "/api/context/default",
        headers=session_a,
        json={
            "target_role": "A 用户目标岗位",
            "resume_source": {"kind": "text", "text": "A resume"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )
    upload_response = client.post(
        "/api/files",
        headers={**session_a, "X-Filename": "a-resume.txt", "Content-Type": "text/plain"},
        content=b"A resume file",
    )
    secret_response = client.put(
        "/api/secrets/qwen",
        headers=session_a,
        json={"value": "session-a-secret"},
    )
    run_response = client.post(
        "/api/runs",
        headers=session_a,
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {"kind": "text", "text": "A per-run resume"},
                "experience_source": {"kind": "text", "text": "A experience"},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )
    run_id = run_response.json()["run_id"]
    final_payload = _wait_for_terminal_run(client, run_id, headers=session_a)

    assert context_response.status_code == 200
    assert upload_response.status_code == 200
    assert secret_response.status_code == 200
    assert final_payload["status"] == "succeeded"

    b_context = client.get("/api/context/default", headers=session_b)
    b_files = client.get("/api/files", headers=session_b)
    b_secrets = client.get("/api/secrets", headers=session_b)
    b_history = client.get("/api/runs?limit=10", headers=session_b)
    b_run = client.get(f"/api/runs/{run_id}", headers=session_b)
    b_artifact = client.get(
        f"/api/runs/{run_id}/artifacts/resume_experience_rewrite.md",
        headers=session_b,
    )

    assert b_context.status_code == 200
    assert b_context.json()["target_role"] != "A 用户目标岗位"
    assert b_context.json()["resume_source"] is None
    assert b_files.json()["data"] == {"files": [], "count": 0}
    assert b_secrets.json()["data"]["count"] == 0
    assert b_history.json()["data"] == {"runs": [], "count": 0}
    assert b_run.status_code == 404
    assert b_run.json()["error"]["code"] == "run_not_found"
    assert b_artifact.status_code == 404
    assert b_artifact.json()["error"]["code"] == "run_not_found"

    a_history = client.get("/api/runs?limit=10", headers=session_a)
    assert a_history.json()["data"]["runs"][0]["run_id"] == run_id
    assert "session-a-secret" not in str(a_history.json())


def test_invalid_browser_session_header_returns_safe_error(tmp_path: Path) -> None:
    client = _client(tmp_path)

    response = client.get("/api/context/default", headers={"X-Career-Session-Id": "../escape"})

    assert response.status_code == 400
    payload = response.json()
    assert payload["status"] == "failed"
    assert payload["error"]["code"] == "invalid_session_id"


def test_context_update_does_not_persist_raw_inputs_by_default(tmp_path: Path) -> None:
    context_path = tmp_path / "web-context.json"
    app = create_app()
    context_service = ContextService(context_path)
    app.state.context_service = context_service
    app.state.run_service = RunService(
        context_service,
        ModuleRunner(tmp_path / "reports"),
        store=WebRunStore(tmp_path / "web-runs.sqlite3"),
    )
    app.state.artifact_service = ArtifactService(app.state.run_service)
    client = TestClient(app)

    response = client.put(
        "/api/context/default",
        json={
            "target_role": "Agent开发实习生",
            "jd_source": {
                "kind": "text",
                "text": "JD 原文包含 hr@example.com 和 13912345678",
            },
            "resume_source": {
                "kind": "text",
                "text": "简历原文包含 user@example.com 和 13812345678",
            },
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    assert response.json()["jd_source"] is None
    assert response.json()["resume_source"] is None
    saved_text = context_path.read_text(encoding="utf-8")
    assert "JD 原文" not in saved_text
    assert "简历原文" not in saved_text
    assert "hr@example.com" not in saved_text
    assert "user@example.com" not in saved_text
    assert "13912345678" not in saved_text
    assert "13812345678" not in saved_text
    assert context_path.stat().st_mode & 0o777 == 0o600


def test_profile_rewrite_missing_experience_points_to_current_input(tmp_path: Path) -> None:
    client = _client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {"kind": "text", "text": "Resume"},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 422
    payload = response.json()
    assert payload["error"]["code"] == "missing_required_input"
    assert "待改写经历输入框" in payload["error"]["next_action"]
    assert "Settings 中补充待改写经历" not in payload["error"]["next_action"]


def test_context_update_preserves_uploaded_refs_without_raw_inputs(tmp_path: Path) -> None:
    client = _client(tmp_path)
    jd_upload = client.post(
        "/api/files",
        content="JD 原文包含 hr@example.com 和 13912345678".encode("utf-8"),
        headers={"X-Filename": "jd.txt", "Content-Type": "text/plain"},
    )
    resume_upload = client.post(
        "/api/files",
        content="简历原文包含 user@example.com 和 13812345678".encode("utf-8"),
        headers={"X-Filename": "resume.txt", "Content-Type": "text/plain"},
    )
    jd_file_id = jd_upload.json()["data"]["file_id"]
    resume_file_id = resume_upload.json()["data"]["file_id"]

    response = client.put(
        "/api/context/default",
        json={
            "target_role": "Agent开发实习生",
            "jd_source": {"kind": "uploaded_file", "file_id": jd_file_id},
            "resume_source": {"kind": "uploaded_file", "file_id": resume_file_id},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["jd_source"] == {"kind": "uploaded_file", "text": None, "file_id": jd_file_id, "artifact_id": None}
    assert payload["resume_source"] == {
        "kind": "uploaded_file",
        "text": None,
        "file_id": resume_file_id,
        "artifact_id": None,
    }
    saved_text = (tmp_path / "web-context.json").read_text(encoding="utf-8")
    assert jd_file_id in saved_text
    assert resume_file_id in saved_text
    assert "JD 原文" not in saved_text
    assert "简历原文" not in saved_text
    assert "hr@example.com" not in saved_text
    assert "user@example.com" not in saved_text


def test_context_update_can_persist_raw_inputs_when_explicitly_enabled(tmp_path: Path) -> None:
    client = _client(tmp_path)

    response = client.put(
        "/api/context/default",
        json={
            "target_role": "Agent开发实习生",
            "jd_source": {"kind": "text", "text": "JD 可以保存"},
            "resume_source": {"kind": "text", "text": "Resume 可以保存"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": True},
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["jd_source"]["text"] == "JD 可以保存"
    assert payload["resume_source"]["text"] == "Resume 可以保存"


def test_upload_file_stores_local_file_with_private_permissions(tmp_path: Path) -> None:
    client = _client(tmp_path)

    response = client.post(
        "/api/files",
        content="JD 要求熟悉 FastAPI".encode("utf-8"),
        headers={"X-Filename": "jd.txt", "Content-Type": "text/plain"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "succeeded"
    assert payload["data"]["source_kind"] == "uploaded_file"
    file_id = payload["data"]["file_id"]
    upload_dir = tmp_path / "uploads" / file_id
    uploaded = upload_dir / "jd.txt"
    assert uploaded.read_text(encoding="utf-8") == "JD 要求熟悉 FastAPI"
    assert upload_dir.stat().st_mode & 0o777 == 0o700
    assert uploaded.stat().st_mode & 0o777 == 0o600


def test_upload_file_decodes_percent_encoded_chinese_filename(tmp_path: Path) -> None:
    client = _client(tmp_path)
    filename = "简历.md"

    response = client.post(
        "/api/files",
        content="中文简历",
        headers={"X-Filename": quote(filename), "Content-Type": "text/markdown"},
    )

    payload = response.json()
    assert response.status_code == 200
    assert payload["data"]["filename"] == filename
    file_id = payload["data"]["file_id"]
    uploaded = tmp_path / "uploads" / file_id / filename
    assert uploaded.read_text(encoding="utf-8") == "中文简历"


def test_list_uploaded_files_returns_metadata_without_contents(tmp_path: Path) -> None:
    client = _client(tmp_path)
    upload_response = client.post(
        "/api/files",
        content="JD 要求熟悉 FastAPI".encode("utf-8"),
        headers={"X-Filename": "jd.txt", "Content-Type": "text/plain"},
    )
    file_id = upload_response.json()["data"]["file_id"]

    response = client.get("/api/files")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "succeeded"
    assert payload["data"]["count"] == 1
    assert payload["data"]["files"][0]["file_id"] == file_id
    assert payload["data"]["files"][0]["filename"] == "jd.txt"
    assert payload["data"]["files"][0]["size_bytes"] == len("JD 要求熟悉 FastAPI".encode("utf-8"))
    assert payload["data"]["files"][0]["source_kind"] == "uploaded_file"
    assert "path" not in payload["data"]["files"][0]
    assert "JD 要求熟悉 FastAPI" not in response.text
    assert str(tmp_path) not in response.text


def test_upload_file_rejects_sensitive_or_too_large_files(tmp_path: Path) -> None:
    client = _client(tmp_path)

    sensitive_response = client.post(
        "/api/files",
        content=b"SECRET=1",
        headers={"X-Filename": ".env", "Content-Type": "text/plain"},
    )

    assert sensitive_response.status_code == 422
    assert sensitive_response.json()["error"]["code"] == "upload_failed"

    large_response = client.post(
        "/api/files",
        content=b"x" * (MAX_INPUT_FILE_BYTES + 1),
        headers={"X-Filename": "resume.txt", "Content-Type": "text/plain"},
    )

    assert large_response.status_code == 422
    assert large_response.json()["error"]["code"] == "upload_failed"


def test_delete_uploaded_file_removes_local_file(tmp_path: Path) -> None:
    client = _client(tmp_path)
    upload_response = client.post(
        "/api/files",
        content=b"Resume",
        headers={"X-Filename": "resume.txt", "Content-Type": "text/plain"},
    )
    file_id = upload_response.json()["data"]["file_id"]

    response = client.delete(f"/api/files/{file_id}")

    assert response.status_code == 200
    assert response.json()["data"] == {"deleted": True, "file_id": file_id}
    assert not (tmp_path / "uploads" / file_id).exists()


def test_cleanup_uploaded_files_removes_only_old_upload_directories(tmp_path: Path) -> None:
    client = _client(tmp_path)
    old_upload = client.post(
        "/api/files",
        content=b"old resume",
        headers={"X-Filename": "old-resume.txt", "Content-Type": "text/plain"},
    )
    fresh_upload = client.post(
        "/api/files",
        content=b"fresh resume",
        headers={"X-Filename": "fresh-resume.txt", "Content-Type": "text/plain"},
    )
    old_file_id = old_upload.json()["data"]["file_id"]
    fresh_file_id = fresh_upload.json()["data"]["file_id"]
    old_dir = tmp_path / "uploads" / old_file_id
    fresh_dir = tmp_path / "uploads" / fresh_file_id
    unrelated_dir = tmp_path / "uploads" / "scratch"
    unrelated_dir.mkdir()
    old_timestamp = time() - (48 * 60 * 60)
    old_dir.touch()
    for path in (old_dir, old_dir / "old-resume.txt"):
        path.touch()
    # Set the directory mtime last; touching a child updates parent metadata.
    old_dir.touch()
    os.utime(old_dir, (old_timestamp, old_timestamp))

    response = client.delete("/api/files?older_than_hours=24")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "succeeded"
    assert payload["data"]["deleted_count"] == 1
    assert payload["data"]["deleted_file_ids"] == [old_file_id]
    assert not old_dir.exists()
    assert fresh_dir.exists()
    assert unrelated_dir.exists()


def test_context_update_persists_provider_settings_without_api_key(tmp_path: Path) -> None:
    context_path = tmp_path / "web-context.json"
    client = _client(tmp_path)

    response = client.put(
        "/api/context/default",
        json={
            "target_role": "Agent开发实习生",
            "llm": {
                "provider": "qwen",
                "model": "qwen-plus",
                "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                "timeout": 123,
            },
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["llm"]["provider"] == "qwen"
    assert payload["llm"]["model"] == "qwen-plus"
    assert payload["llm"]["base_url"] == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    assert payload["llm"]["timeout"] == 123
    saved_text = context_path.read_text(encoding="utf-8")
    assert "qwen-plus" in saved_text
    assert "123" in saved_text
    assert "api_key" not in saved_text.lower()
    assert "sk-" not in saved_text


def test_run_uses_saved_provider_settings_when_request_omits_llm(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    captured: dict[str, Any] = {}

    def fake_profile_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        captured["inputs"] = inputs
        return _fake_profile_outputs(inputs, out_dir)

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        fake_profile_outputs,
    )
    client = _client(tmp_path)
    client.put(
        "/api/context/default",
        json={
            "target_role": "Agent开发实习生",
            "resume_source": {"kind": "text", "text": "Resume"},
            "llm": {
                "provider": "deepseek",
                "model": "deepseek-chat",
                "base_url": "https://api.deepseek.com",
                "timeout": 77,
            },
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {"kind": "text", "text": "Resume"},
                "experience_source": {"kind": "text", "text": "经历"},
            },
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    final_payload = _wait_for_terminal_run(client, response.json()["run_id"])
    assert final_payload["status"] == "succeeded"
    assert final_payload["meta"]["provider"] == "deepseek"
    assert final_payload["meta"]["model"] == "deepseek-chat"
    inputs = captured["inputs"]
    assert inputs.llm_config.provider == "deepseek"
    assert inputs.llm_config.model == "deepseek-chat"
    assert inputs.llm_config.base_url == "https://api.deepseek.com"
    assert inputs.llm_config.timeout == 77


def test_project_run_requires_jd_and_resume(tmp_path: Path) -> None:
    client = _client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "module": "project",
            "mode": None,
            "context_id": "ctx_local_default",
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 422
    payload = response.json()
    assert payload["status"] == "needs_input"
    assert payload["error"]["code"] == "missing_required_input"
    assert payload["error"]["details"]["module"] == "project"


def test_project_run_missing_resume_does_not_call_engine(tmp_path: Path, monkeypatch: Any) -> None:
    called = False

    def fail_if_called(inputs: object, out_dir: Path) -> dict[str, Any]:
        nonlocal called
        called = True
        raise AssertionError("project engine should not be called without resume")

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_project_outputs",
        fail_if_called,
    )
    client = _client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "module": "project",
            "mode": None,
            "context_id": "ctx_local_default",
            "inputs": {"jd_source": {"kind": "text", "text": "JD"}},
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 422
    payload = response.json()
    assert payload["status"] == "needs_input"
    assert payload["error"]["code"] == "missing_required_input"
    assert "Resume" in payload["error"]["message"] or "简历" in payload["error"]["message"]
    assert called is False


def test_project_run_fails_without_configured_llm(tmp_path: Path, monkeypatch: Any) -> None:
    _clear_llm_env(monkeypatch)
    client = _client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "module": "project",
            "mode": None,
            "context_id": "ctx_local_default",
            "inputs": {
                "jd_source": {"kind": "text", "text": "JD"},
                "resume_source": {"kind": "text", "text": "Resume"},
            },
            "llm": {"provider": "openai", "model": "gpt-test"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "queued"
    assert payload["module"] == "project"
    assert payload["mode"] is None
    assert payload["run_id"].startswith("run_")
    assert payload["error"] is None
    assert payload["workflow_steps"][0]["id"] == "plan_search"
    assert [step["id"] for step in payload["workflow_steps"]] == [
        "plan_search",
        "search_github",
        "enrich_evidence",
        "profile_repositories",
        "evaluate_fit",
        "rank_projects",
    ]
    assert payload["artifacts"] == []

    final_payload = _wait_for_terminal_run(client, payload["run_id"])
    assert final_payload["run_id"] == payload["run_id"]
    assert final_payload["status"] == "failed"
    assert final_payload["error"]["code"] == "llm_not_configured"
    assert final_payload["workflow_steps"][0]["status"] == "failed"
    assert final_payload["workflow_steps"][1]["status"] == "skipped"


def test_run_maps_provider_401_to_auth_error(tmp_path: Path, monkeypatch: Any) -> None:
    def raise_auth_error(inputs: object, out_dir: Path) -> dict[str, Any]:
        del inputs, out_dir
        raise CareerAgentLLMError("llm_failed:LLMUnavailable: HTTP Error 401: Unauthorized")

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        raise_auth_error,
    )
    client = _client(tmp_path)
    client.put(
        "/api/context/default",
        json={
            "target_role": "Agent开发实习生",
            "resume_source": {"kind": "text", "text": "Resume"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "readiness",
            "context_id": "ctx_local_default",
            "inputs": {"resume_source": {"kind": "text", "text": "Resume"}},
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "queued"
    final_payload = _wait_for_terminal_run(client, payload["run_id"])
    assert final_payload["status"] == "failed"
    assert final_payload["error"]["code"] == "llm_auth_failed"
    assert "401" in final_payload["error"]["message"]


def test_run_maps_llm_request_failure_to_502(tmp_path: Path, monkeypatch: Any) -> None:
    def raise_provider_error(inputs: object, out_dir: Path) -> dict[str, Any]:
        del inputs, out_dir
        raise CareerAgentLLMError("llm_failed:LLMUnavailable: provider timeout")

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        raise_provider_error,
    )
    client = _client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "readiness",
            "context_id": "ctx_local_default",
            "inputs": {"resume_source": {"kind": "text", "text": "Resume"}},
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "queued"
    final_payload = _wait_for_terminal_run(client, payload["run_id"])
    assert final_payload["status"] == "failed"
    assert final_payload["error"]["code"] == "llm_request_failed"


def test_run_maps_llm_schema_failure_to_502(tmp_path: Path, monkeypatch: Any) -> None:
    def raise_schema_error(inputs: object, out_dir: Path) -> dict[str, Any]:
        del inputs, out_dir
        raise CareerAgentLLMError("profile readiness 输出 schema 校验失败：missing field")

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        raise_schema_error,
    )
    client = _client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "readiness",
            "context_id": "ctx_local_default",
            "inputs": {"resume_source": {"kind": "text", "text": "Resume"}},
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    final_payload = _wait_for_terminal_run(client, response.json()["run_id"])
    assert final_payload["status"] == "failed"
    assert final_payload["error"]["code"] == "schema_validation_failed"


def test_missing_run_returns_404_envelope(tmp_path: Path) -> None:
    client = _client(tmp_path)

    response = client.get("/api/runs/run_missing")

    assert response.status_code == 404
    payload = response.json()
    assert payload["status"] == "failed"
    assert payload["error"]["code"] == "run_not_found"


def test_request_validation_error_uses_api_envelope(tmp_path: Path) -> None:
    client = _client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "unsupported",
            "context_id": "ctx_local_default",
        },
    )

    assert response.status_code == 422
    payload = response.json()
    assert payload["status"] == "needs_input"
    assert payload["error"]["code"] == "request_validation_failed"
    assert "detail" not in payload


def test_artifact_source_kind_fails_before_runner(tmp_path: Path, monkeypatch: Any) -> None:
    called = False

    def fail_if_called(inputs: object, out_dir: Path) -> dict[str, Any]:
        nonlocal called
        called = True
        raise AssertionError("runner should not resolve unsupported sources")

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_project_outputs",
        fail_if_called,
    )
    client = _client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "module": "project",
            "mode": None,
            "context_id": "ctx_local_default",
            "inputs": {
                "jd_source": {"kind": "artifact", "artifact_id": "artifact_123"},
                "resume_source": {"kind": "text", "text": "Resume"},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 422
    payload = response.json()
    assert payload["status"] == "needs_input"
    assert payload["error"]["code"] == "unsupported_source_kind"
    assert payload["error"]["details"]["kind"] == "artifact"
    assert called is False


def test_project_run_resolves_uploaded_jd_and_resume(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    captured: dict[str, Any] = {}

    def fake_project_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        captured["inputs"] = inputs
        return _fake_project_outputs(out_dir, main_project="upload-demo")

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_project_outputs",
        fake_project_outputs,
    )
    client = _client(tmp_path)
    jd_upload = client.post(
        "/api/files",
        content="JD 联系 hr@example.com，要求 FastAPI".encode("utf-8"),
        headers={"X-Filename": "jd.txt", "Content-Type": "text/plain"},
    )
    resume_upload = client.post(
        "/api/files",
        content="候选人 user@example.com，做过 LangGraph 项目".encode("utf-8"),
        headers={"X-Filename": "resume.md", "Content-Type": "text/markdown"},
    )
    jd_file_id = jd_upload.json()["data"]["file_id"]
    resume_file_id = resume_upload.json()["data"]["file_id"]

    response = client.post(
        "/api/runs",
        json={
            "module": "project",
            "mode": None,
            "context_id": "ctx_local_default",
            "inputs": {
                "jd_source": {"kind": "uploaded_file", "file_id": jd_file_id},
                "resume_source": {"kind": "uploaded_file", "file_id": resume_file_id},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    final_payload = _wait_for_terminal_run(client, response.json()["run_id"])
    assert final_payload["status"] == "succeeded"
    inputs = captured["inputs"]
    assert "FastAPI" in inputs.jd
    assert "[REDACTED_EMAIL]" in inputs.jd
    assert "LangGraph" in inputs.resume_text
    assert "[REDACTED_EMAIL]" in inputs.resume_text


def test_run_with_missing_uploaded_file_returns_not_found(tmp_path: Path) -> None:
    client = _client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "module": "project",
            "mode": None,
            "context_id": "ctx_local_default",
            "inputs": {
                "jd_source": {"kind": "uploaded_file", "file_id": "file_0123456789abcdef"},
                "resume_source": {"kind": "text", "text": "Resume"},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    final_payload = _wait_for_terminal_run(client, response.json()["run_id"])
    assert final_payload["status"] == "failed"
    assert final_payload["error"]["code"] == "uploaded_file_not_found"


def test_project_run_can_use_per_run_jd_without_saving_context(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_project_outputs",
        lambda inputs, out_dir: _fake_project_outputs(out_dir, main_project="demo"),
    )
    client = _client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "module": "project",
            "mode": None,
            "context_id": "ctx_local_default",
            "inputs": {
                "jd_source": {"kind": "text", "text": "Per-run JD"},
                "resume_source": {"kind": "text", "text": "Per-run Resume"},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "queued"
    assert payload["module"] == "project"
    final_payload = _wait_for_terminal_run(client, payload["run_id"])
    assert final_payload["status"] == "succeeded"
    assert final_payload["data"]["ranking"]["main_project"] == "demo"
    assert [step["id"] for step in final_payload["workflow_steps"]] == [
        "plan_search",
        "search_github",
        "enrich_evidence",
        "profile_repositories",
        "evaluate_fit",
        "rank_projects",
    ]
    assert {step["status"] for step in final_payload["workflow_steps"]} == {"succeeded"}


def test_project_runner_reports_progress_callback(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    observed_steps: list[str] = []

    def fake_project_outputs(
        inputs: object,
        out_dir: Path,
        progress_callback: object | None = None,
    ) -> dict[str, Any]:
        del inputs
        if callable(progress_callback):
            progress_callback("plan_search")
            progress_callback("search_github")
            progress_callback("enrich_evidence")
        return _fake_project_outputs(out_dir, main_project="progress-demo")

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_project_outputs",
        fake_project_outputs,
    )
    request = CreateRunRequest.model_validate(
        {
            "module": "project",
            "mode": None,
            "inputs": {
                "jd_source": {"kind": "text", "text": "JD"},
                "resume_source": {"kind": "text", "text": "Resume"},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        }
    )
    context = GlobalContext(
        context_id="ctx_local_default",
        target_role="Agent 开发实习生",
        company_scope="中国互联网/AI",
        time_budget="4 天",
        run_depth="standard",
    )

    execution = ModuleRunner(tmp_path).run(
        request,
        context,
        "run_progress",
        progress_callback=observed_steps.append,
    )

    assert observed_steps == ["plan_search", "search_github", "enrich_evidence"]
    assert execution.data["ranking"]["main_project"] == "progress-demo"


def test_create_run_returns_queued_before_background_runner_finishes(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    release = Event()
    started = Event()

    def slow_project_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        del inputs
        started.set()
        assert release.wait(timeout=1.0)
        return _fake_project_outputs(out_dir, main_project="async-demo")

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_project_outputs",
        slow_project_outputs,
    )
    client = _client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "module": "project",
            "mode": None,
            "context_id": "ctx_local_default",
            "inputs": {
                "jd_source": {"kind": "text", "text": "Per-run JD"},
                "resume_source": {"kind": "text", "text": "Per-run Resume"},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "queued"
    assert started.wait(timeout=1.0)
    running_response = client.get(f"/api/runs/{payload['run_id']}")
    assert running_response.status_code == 200
    assert running_response.json()["status"] in {"queued", "running"}
    assert len(running_response.json()["workflow_steps"]) == 6

    release.set()
    final_payload = _wait_for_terminal_run(client, payload["run_id"])
    assert final_payload["status"] == "succeeded"
    assert final_payload["data"]["ranking"]["main_project"] == "async-demo"


def test_redis_backend_enqueues_without_running_in_api_or_leaking_inputs(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    fake = FakeRedis()
    called = False

    def should_not_run(inputs: object, out_dir: Path) -> dict[str, Any]:
        nonlocal called
        del inputs, out_dir
        called = True
        raise AssertionError("API process should not execute Redis backend runs.")

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_project_outputs",
        should_not_run,
    )
    client = _redis_client(tmp_path, fake)

    response = client.post(
        "/api/runs",
        json=_project_run_payload(
            jd_text="敏感 JD 原文 sentinel_redis_jd",
            resume_text="敏感简历 sentinel_redis_resume",
            session_key="sentinel-redis-secret",
        ),
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "queued"
    assert called is False
    queue_items = next(iter(fake.lists.values()))
    rendered_queue = str(queue_items)
    assert payload["run_id"] in rendered_queue
    assert "legacy" in rendered_queue
    assert "sentinel_redis_jd" not in rendered_queue
    assert "sentinel_redis_resume" not in rendered_queue
    assert "sentinel-redis-secret" not in rendered_queue
    assert (tmp_path / "run-payloads" / "legacy" / f"{payload['run_id']}.json").exists()


def test_redis_backend_reuses_active_run_for_duplicate_request(tmp_path: Path) -> None:
    fake = FakeRedis()
    client = _redis_client(tmp_path, fake)

    first = client.post("/api/runs", json=_project_run_payload())
    second = client.post("/api/runs", json=_project_run_payload())

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["run_id"] == second.json()["run_id"]
    queue_items = next(iter(fake.lists.values()))
    assert len(queue_items) == 1


def test_redis_backend_unavailable_returns_structured_error(tmp_path: Path) -> None:
    app = create_app()
    concurrency_config = RunConcurrencyConfig()
    runtime = RunRuntime(
        backend_config=RedisRuntimeConfig(backend="redis", url="redis://fake"),
        concurrency_config=concurrency_config,
        limiter=RunConcurrencyLimiter(concurrency_config),
        redis_error="Redis is unavailable.",
    )
    context_service = ContextService(tmp_path / "web-context.json")
    file_service = FileService(tmp_path / "uploads")
    secret_service = SecretService(tmp_path / "web-secrets.json")
    from career_copilot_api.services.runtime_factory import create_run_service

    app.state.run_runtime = runtime
    app.state.run_service = create_run_service(
        context_service=context_service,
        runner=ModuleRunner(tmp_path / "reports", file_service=file_service, secret_service=secret_service),
        runtime=runtime,
        store=WebRunStore(tmp_path / "web-runs.sqlite3"),
        session_id="legacy",
    )
    app.state.artifact_service = ArtifactService(app.state.run_service)
    app.state.session_service_registry = SessionServiceRegistry(
        root=tmp_path / "sessions",
        reports_root=tmp_path / "reports",
        runtime=runtime,
    )
    client = TestClient(app)

    response = client.post("/api/runs", json=_project_run_payload())

    assert response.status_code == 502
    payload = response.json()
    assert payload["status"] == "failed"
    assert payload["error"]["code"] == "redis_unavailable"
    assert payload["error"]["safe_to_show"] is True


def test_worker_consumes_redis_job_and_updates_run_status(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    fake = FakeRedis()
    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_project_outputs",
        lambda inputs, out_dir: _fake_project_outputs(out_dir, main_project="worker-redis-demo"),
    )
    client = _redis_client(tmp_path, fake)
    response = client.post("/api/runs", json=_project_run_payload())
    run_id = response.json()["run_id"]
    job = RedisRunQueue(fake, RedisRuntimeConfig(backend="redis", key_prefix="test", queue_name="runs")).dequeue()
    assert job is not None

    from career_copilot_api.worker import _handle_job

    runtime = client.app.state.run_runtime
    _handle_job(job, runtime, runtime.payload_store)

    final_payload = client.get(f"/api/runs/{run_id}").json()
    assert final_payload["status"] == "succeeded"
    assert final_payload["data"]["ranking"]["main_project"] == "worker-redis-demo"
    assert not (tmp_path / "run-payloads" / "legacy" / f"{run_id}.json").exists()


def test_redis_worker_does_not_recreate_deleted_cancelled_run(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    fake = FakeRedis()
    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_project_outputs",
        lambda inputs, out_dir: _fake_project_outputs(out_dir, main_project="deleted-worker-demo"),
    )
    client = _redis_client(tmp_path, fake)
    response = client.post("/api/runs", json=_project_run_payload())
    run_id = response.json()["run_id"]
    job = RedisRunQueue(fake, RedisRuntimeConfig(backend="redis", key_prefix="test", queue_name="runs")).dequeue()
    assert job is not None

    cancel_response = client.post(f"/api/runs/{run_id}/cancel")
    delete_response = client.delete(f"/api/runs/{run_id}")

    from career_copilot_api.worker import _handle_job

    runtime = client.app.state.run_runtime
    _handle_job(job, runtime, runtime.payload_store)
    missing_response = client.get(f"/api/runs/{run_id}")

    assert cancel_response.json()["status"] == "cancelled"
    assert delete_response.status_code == 200
    assert missing_response.status_code == 404
    assert missing_response.json()["error"]["code"] == "run_not_found"


def test_redis_running_run_without_heartbeat_recovers_as_interrupted(tmp_path: Path) -> None:
    fake = FakeRedis()
    client = _redis_client(tmp_path, fake)
    response = client.post("/api/runs", json=_project_run_payload())
    run_id = response.json()["run_id"]
    run = client.get(f"/api/runs/{run_id}").json()
    run["status"] = "running"
    run["workflow_steps"][0]["status"] = "running"
    client.app.state.run_runtime.state_store.put_state(ApiEnvelope.model_validate(run))  # type: ignore[union-attr]

    recovered = client.get(f"/api/runs/{run_id}").json()

    assert recovered["status"] == "cancelled"
    assert recovered["error"]["code"] == "run_interrupted"


def test_run_workers_limit_running_tasks_and_keep_extra_runs_queued(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    releases = [Event(), Event()]
    started_runs: list[str] = []

    def slow_project_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        del inputs
        started_runs.append(out_dir.name)
        release_index = len(started_runs) - 1
        assert releases[release_index].wait(timeout=2.0)
        return _fake_project_outputs(out_dir, main_project=f"worker-demo-{release_index}")

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_project_outputs",
        slow_project_outputs,
    )
    client = _client(
        tmp_path,
        concurrency_config=RunConcurrencyConfig(
            workers=1,
            max_active_runs=3,
            max_session_active_runs=3,
            max_session_running_runs=3,
        ),
    )

    first = client.post("/api/runs", json=_project_run_payload())
    second = client.post("/api/runs", json=_project_run_payload(jd_text="Second JD"))

    assert first.status_code == 200
    assert second.status_code == 200
    first_run_id = first.json()["run_id"]
    second_run_id = second.json()["run_id"]

    deadline = monotonic() + 1.0
    first_status = ""
    second_status = ""
    while monotonic() < deadline:
        first_status = client.get(f"/api/runs/{first_run_id}").json()["status"]
        second_status = client.get(f"/api/runs/{second_run_id}").json()["status"]
        if first_status == "running" and second_status == "queued":
            break
        sleep(0.01)

    assert first_status == "running"
    assert second_status == "queued"
    assert len(started_runs) == 1

    releases[0].set()
    deadline = monotonic() + 1.0
    while monotonic() < deadline:
        second_status = client.get(f"/api/runs/{second_run_id}").json()["status"]
        if second_status == "running":
            break
        sleep(0.01)

    assert second_status == "running"
    releases[1].set()
    assert _wait_for_terminal_run(client, first_run_id)["status"] == "succeeded"
    assert _wait_for_terminal_run(client, second_run_id)["status"] == "succeeded"


def test_system_active_run_limit_returns_429_without_scheduling_or_leaking_inputs(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    release = Event()
    started = Event()
    scheduled_count = 0

    def slow_project_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        nonlocal scheduled_count
        del inputs
        scheduled_count += 1
        started.set()
        assert release.wait(timeout=2.0)
        return _fake_project_outputs(out_dir, main_project="system-limit-demo")

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_project_outputs",
        slow_project_outputs,
    )
    client = _client(
        tmp_path,
        concurrency_config=RunConcurrencyConfig(
            workers=1,
            max_active_runs=1,
            max_session_active_runs=2,
            max_session_running_runs=1,
        ),
    )

    first = client.post("/api/runs", json=_project_run_payload())
    assert first.status_code == 200
    assert started.wait(timeout=1.0)

    second = client.post(
        "/api/runs",
        json=_project_run_payload(
            jd_text="敏感 JD 原文 sentinel_queue_jd",
            resume_text="敏感简历 sentinel_queue_resume",
            session_key="sentinel-secret-key",
        ),
    )

    assert second.status_code == 429
    payload = second.json()
    assert payload["status"] == "failed"
    assert payload["error"]["code"] == "run_queue_full"
    assert payload["error"]["safe_to_show"] is True
    assert payload["error"]["message"] == "当前使用人数较多，请稍后重试。"
    assert "sentinel_queue_jd" not in second.text
    assert "sentinel_queue_resume" not in second.text
    assert "sentinel-secret-key" not in second.text
    assert scheduled_count == 1

    history = client.get("/api/runs").json()["data"]["runs"]
    assert [item["run_id"] for item in history] == [first.json()["run_id"]]

    release.set()
    assert _wait_for_terminal_run(client, first.json()["run_id"])["status"] == "succeeded"


def test_session_active_run_limit_returns_429_for_same_browser_session(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    releases = [Event(), Event()]
    started_count = 0

    def slow_project_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        nonlocal started_count
        del inputs
        index = started_count
        started_count += 1
        assert releases[index].wait(timeout=2.0)
        return _fake_project_outputs(out_dir, main_project=f"session-limit-demo-{index}")

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_project_outputs",
        slow_project_outputs,
    )
    client = _client(
        tmp_path,
        concurrency_config=RunConcurrencyConfig(
            workers=2,
            max_active_runs=10,
            max_session_active_runs=2,
            max_session_running_runs=1,
        ),
    )
    headers = {"X-Career-Session-Id": "ccs_LIMITSESSION000000000001"}

    first = client.post("/api/runs", json=_project_run_payload(), headers=headers)
    second = client.post("/api/runs", json=_project_run_payload(jd_text="Second JD"), headers=headers)
    third = client.post("/api/runs", json=_project_run_payload(jd_text="Third JD"), headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 429
    assert third.json()["error"]["code"] == "session_run_limit_exceeded"
    assert third.json()["error"]["safe_to_show"] is True

    run_ids = [first.json()["run_id"], second.json()["run_id"]]
    deadline = monotonic() + 1.0
    statuses: dict[str, str] = {}
    while monotonic() < deadline:
        statuses = {run_id: client.get(f"/api/runs/{run_id}", headers=headers).json()["status"] for run_id in run_ids}
        if sorted(statuses.values()) == ["queued", "running"]:
            break
        sleep(0.01)

    assert sorted(statuses.values()) == ["queued", "running"]
    assert started_count == 1

    releases[0].set()
    deadline = monotonic() + 1.0
    while monotonic() < deadline:
        statuses = {run_id: client.get(f"/api/runs/{run_id}", headers=headers).json()["status"] for run_id in run_ids}
        if "running" in statuses.values():
            break
        sleep(0.01)

    assert "running" in statuses.values()
    releases[1].set()
    assert _wait_for_terminal_run(client, first.json()["run_id"], headers=headers)["status"] == "succeeded"
    assert _wait_for_terminal_run(client, second.json()["run_id"], headers=headers)["status"] == "succeeded"


def test_cancel_running_run_releases_session_running_slot_immediately(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    releases = [Event(), Event()]
    started_runs: list[str] = []

    def slow_project_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        del inputs
        index = len(started_runs)
        started_runs.append(out_dir.name)
        assert releases[index].wait(timeout=2.0)
        return _fake_project_outputs(out_dir, main_project=f"cancel-release-demo-{index}")

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_project_outputs",
        slow_project_outputs,
    )
    client = _client(
        tmp_path,
        concurrency_config=RunConcurrencyConfig(
            workers=2,
            max_active_runs=3,
            max_session_active_runs=3,
            max_session_running_runs=1,
        ),
    )

    first = client.post("/api/runs", json=_project_run_payload())
    second = client.post("/api/runs", json=_project_run_payload(jd_text="Second JD"))
    first_run_id = first.json()["run_id"]
    second_run_id = second.json()["run_id"]

    deadline = monotonic() + 1.0
    first_status = ""
    second_status = ""
    while monotonic() < deadline:
        first_status = client.get(f"/api/runs/{first_run_id}").json()["status"]
        second_status = client.get(f"/api/runs/{second_run_id}").json()["status"]
        if first_status == "running" and second_status == "queued":
            break
        sleep(0.01)

    assert first_status == "running"
    assert second_status == "queued"
    assert len(started_runs) == 1

    cancel_response = client.post(f"/api/runs/{first_run_id}/cancel")

    assert cancel_response.status_code == 200
    assert cancel_response.json()["status"] == "cancelled"
    assert cancel_response.json()["error"]["code"] == "run_cancelled"

    deadline = monotonic() + 1.0
    while monotonic() < deadline:
        second_status = client.get(f"/api/runs/{second_run_id}").json()["status"]
        if second_status == "running":
            break
        sleep(0.01)

    assert second_status == "running"
    assert len(started_runs) == 2

    releases[0].set()
    releases[1].set()
    assert _wait_for_terminal_run(client, first_run_id)["status"] == "cancelled"
    assert _wait_for_terminal_run(client, second_run_id)["status"] == "succeeded"


def test_cancel_running_run_uses_fresh_executor_for_new_runs(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    first_release = Event()
    started_runs: list[str] = []

    def slow_project_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        del inputs
        started_runs.append(out_dir.name)
        if len(started_runs) == 1:
            assert first_release.wait(timeout=2.0)
        return _fake_project_outputs(out_dir, main_project=f"fresh-executor-demo-{len(started_runs)}")

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_project_outputs",
        slow_project_outputs,
    )
    client = _client(
        tmp_path,
        concurrency_config=RunConcurrencyConfig(
            workers=1,
            max_active_runs=2,
            max_session_active_runs=2,
            max_session_running_runs=1,
        ),
    )

    first = client.post("/api/runs", json=_project_run_payload())
    first_run_id = first.json()["run_id"]
    deadline = monotonic() + 1.0
    first_status = ""
    while monotonic() < deadline:
        first_status = client.get(f"/api/runs/{first_run_id}").json()["status"]
        if first_status == "running":
            break
        sleep(0.01)
    assert first_status == "running"

    cancel_response = client.post(f"/api/runs/{first_run_id}/cancel")
    second = client.post("/api/runs", json=_project_run_payload(jd_text="Second JD"))
    second_run_id = second.json()["run_id"]

    final_second = _wait_for_terminal_run(client, second_run_id)
    first_release.set()

    assert cancel_response.json()["status"] == "cancelled"
    assert final_second["status"] == "succeeded"
    assert final_second["data"]["ranking"]["main_project"] == "fresh-executor-demo-2"


def test_project_run_persists_running_workflow_step_progress(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    release = Event()
    search_started = Event()

    def slow_project_outputs(
        inputs: object,
        out_dir: Path,
        progress_callback: object | None = None,
    ) -> dict[str, Any]:
        del inputs
        assert callable(progress_callback)
        progress_callback("plan_search")
        progress_callback("search_github")
        search_started.set()
        assert release.wait(timeout=1.0)
        progress_callback("enrich_evidence")
        return _fake_project_outputs(out_dir, main_project="progress-demo")

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_project_outputs",
        slow_project_outputs,
    )
    client = _client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "module": "project",
            "mode": None,
            "context_id": "ctx_local_default",
            "inputs": {
                "jd_source": {"kind": "text", "text": "Per-run JD"},
                "resume_source": {"kind": "text", "text": "Per-run Resume"},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )
    run_id = response.json()["run_id"]

    assert search_started.wait(timeout=1.0)
    running_payload = client.get(f"/api/runs/{run_id}").json()
    steps = {step["id"]: step["status"] for step in running_payload["workflow_steps"]}

    assert running_payload["status"] == "running"
    assert steps["plan_search"] == "succeeded"
    assert steps["search_github"] == "running"
    assert steps["enrich_evidence"] == "pending"

    release.set()
    final_payload = _wait_for_terminal_run(client, run_id)
    assert final_payload["status"] == "succeeded"
    assert {step["status"] for step in final_payload["workflow_steps"]} == {"succeeded"}


def test_profile_rewrite_requires_experience_text(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.put(
        "/api/context/default",
        json={
            "target_role": "Agent开发实习生",
            "resume_source": {"kind": "text", "text": "Resume"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {"resume_source": {"kind": "text", "text": "Resume"}},
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 422
    payload = response.json()
    assert payload["status"] == "needs_input"
    assert payload["error"]["code"] == "missing_required_input"
    assert payload["error"]["details"]["mode"] == "rewrite"


def test_profile_rewrite_executes_engine_and_indexes_artifacts(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        _fake_profile_outputs,
    )
    client = _client(tmp_path)
    client.put(
        "/api/context/default",
        json={
            "target_role": "Agent开发实习生",
            "resume_source": {"kind": "text", "text": "Resume"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {"kind": "text", "text": "Resume"},
                "experience_source": {
                    "kind": "text",
                    "text": "负责 RAG demo 的检索与回答链路。",
                }
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "queued"
    final_payload = _wait_for_terminal_run(client, payload["run_id"])
    assert final_payload["status"] == "succeeded"
    assert final_payload["workflow_steps"][0]["id"] == "resume_experience_rewrite"
    assert final_payload["workflow_steps"][0]["status"] == "succeeded"
    assert final_payload["data"]["experience_rewrite"]["rewritten_bullets"] == ["改写后的经历"]
    assert {artifact["name"] for artifact in final_payload["artifacts"]} == {
        "resume_experience_rewrite.md",
        "resume_experience_rewrite.json",
    }

    run_response = client.get(f"/api/runs/{final_payload['run_id']}")
    assert run_response.status_code == 200
    assert run_response.json()["status"] == "succeeded"
    assert all(
        Path(artifact["path"]).is_relative_to(tmp_path / "reports")
        for artifact in run_response.json()["artifacts"]
    )

    artifacts_response = client.get(f"/api/runs/{final_payload['run_id']}/artifacts")
    assert artifacts_response.status_code == 200
    artifacts_payload = artifacts_response.json()
    assert artifacts_payload["status"] == "succeeded"
    assert {artifact["name"] for artifact in artifacts_payload["artifacts"]} == {
        "resume_experience_rewrite.md",
        "resume_experience_rewrite.json",
    }

    markdown_response = client.get(
        f"/api/runs/{final_payload['run_id']}/artifacts/resume_experience_rewrite.md"
    )
    assert markdown_response.status_code == 200
    markdown_payload = markdown_response.json()
    assert markdown_payload["status"] == "succeeded"
    assert markdown_payload["data"]["artifact"]["name"] == "resume_experience_rewrite.md"
    assert markdown_payload["data"]["artifact"]["kind"] == "markdown"
    assert markdown_payload["data"]["content"] == "改写后的经历"
    assert markdown_payload["data"]["download_filename"] == "resume_experience_rewrite.md"

    json_response = client.get(
        f"/api/runs/{final_payload['run_id']}/artifacts/resume_experience_rewrite.json"
    )
    assert json_response.status_code == 200
    json_payload = json_response.json()
    assert json_payload["data"]["artifact"]["kind"] == "json"
    assert json_payload["data"]["content"] == '{"rewritten_bullets": ["改写后的经历"]}'

    export_response = client.get(
        f"/api/runs/{final_payload['run_id']}/artifacts/export/markdown"
    )
    assert export_response.status_code == 200
    export_payload = export_response.json()
    assert export_payload["status"] == "succeeded"
    assert export_payload["data"]["format"] == "markdown"
    assert export_payload["data"]["download_filename"] == f"{final_payload['run_id']}-artifacts.md"
    assert export_payload["data"]["artifact_count"] == 1
    assert "# Career Copilot Run Export" in export_payload["data"]["content"]
    assert "## resume_experience_rewrite.md" in export_payload["data"]["content"]
    assert "改写后的经历" in export_payload["data"]["content"]
    assert "rewritten_bullets" not in export_payload["data"]["content"]


def test_profile_rewrite_does_not_require_saved_resume_when_experience_is_explicit(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    captured: dict[str, Any] = {}

    def fake_profile_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        captured["inputs"] = inputs
        return _fake_profile_outputs(inputs, out_dir)

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        fake_profile_outputs,
    )
    client = _client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "experience_source": {
                    "kind": "text",
                    "text": "独立完成 Career Copilot Agent 的工作流、评测和部署。",
                }
            },
            "llm": {"provider": "qwen", "model": "qwen-plus", "max_tokens": 128},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    final_payload = _wait_for_terminal_run(client, response.json()["run_id"])
    assert final_payload["status"] == "succeeded"
    inputs = captured["inputs"]
    assert inputs.profile_mode == "rewrite"
    assert "Career Copilot Agent" in inputs.experience_text
    assert inputs.resume_text == inputs.experience_text
    assert inputs.llm_config.max_tokens is None


def test_profile_projects_executes_existing_project_analysis_only(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    captured: dict[str, Any] = {}

    def fake_project_analysis_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        captured["inputs"] = inputs
        return _fake_profile_project_outputs(inputs, out_dir)

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        fake_project_analysis_outputs,
    )
    client = _client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "projects",
            "context_id": "ctx_local_default",
            "inputs": {"resume_source": {"kind": "text", "text": "Resume with projects"}},
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    final_payload = _wait_for_terminal_run(client, response.json()["run_id"])
    assert final_payload["status"] == "succeeded"
    assert final_payload["mode"] == "projects"
    assert final_payload["workflow_steps"][0]["id"] == "resume_project_analysis"
    assert final_payload["data"]["profile_mode"] == "projects"
    assert final_payload["data"]["project_analysis"]["recommended_order"] == [
        "Career Copilot Agent"
    ]
    assert {artifact["name"] for artifact in final_payload["artifacts"]} == {
        "resume_project_analysis.md",
        "resume_project_analysis.json",
    }
    assert captured["inputs"].profile_mode == "projects"


def test_runs_list_returns_recent_non_sensitive_history(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        _fake_profile_outputs,
    )
    client = _client(tmp_path)
    client.put(
        "/api/context/default",
        json={
            "target_role": "Agent开发实习生",
            "resume_source": {
                "kind": "text",
                "text": "简历原文 user@example.com 13812345678",
            },
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {
                    "kind": "text",
                    "text": "Per-run resume user@example.com",
                },
                "experience_source": {
                    "kind": "text",
                    "text": "经历包含 13812345678",
                },
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )
    run_id = response.json()["run_id"]
    _wait_for_terminal_run(client, run_id)

    history_response = client.get("/api/runs?limit=10")

    assert history_response.status_code == 200
    payload = history_response.json()
    assert payload["status"] == "succeeded"
    assert payload["data"]["count"] == 1
    run = payload["data"]["runs"][0]
    assert run["run_id"] == run_id
    assert run["module"] == "profile"
    assert run["mode"] == "rewrite"
    assert run["target_role"] == "Agent开发实习生"
    assert run["provider"] == "qwen"
    assert run["model"] == "qwen-plus"
    assert run["artifacts"] == 2
    assert run["raw_inputs_saved"] is False
    serialized = str(payload)
    assert "user@example.com" not in serialized
    assert "13812345678" not in serialized
    assert "Per-run resume" not in serialized


def test_artifact_routes_reject_missing_and_path_traversal(tmp_path: Path) -> None:
    client = _client(tmp_path)

    missing_run_response = client.get("/api/runs/run_missing/artifacts")
    assert missing_run_response.status_code == 404
    assert missing_run_response.json()["error"]["code"] == "run_not_found"

    response = client.get("/api/runs/run_missing/artifacts/../../.env")
    assert response.status_code == 404
    assert response.json()["error"]["code"] in {"run_not_found", "artifact_not_found"}


def test_artifact_routes_reject_unknown_artifact_for_existing_run(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        _fake_profile_outputs,
    )
    client = _client(tmp_path)

    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {"kind": "text", "text": "Resume"},
                "experience_source": {"kind": "text", "text": "经历"},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )
    run_id = response.json()["run_id"]
    _wait_for_terminal_run(client, run_id)

    missing_response = client.get(f"/api/runs/{run_id}/artifacts/missing.md")
    assert missing_response.status_code == 404
    assert missing_response.json()["error"]["code"] == "artifact_not_found"

    traversal_response = client.get(f"/api/runs/{run_id}/artifacts/%2E%2E%2F.env")
    assert traversal_response.status_code == 404
    assert traversal_response.json()["error"]["code"] == "artifact_not_found"


def test_interview_run_returns_conversation_fields(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_interview_outputs",
        _fake_interview_outputs,
    )
    client = _client(tmp_path)
    client.put(
        "/api/context/default",
        json={
            "target_role": "Agent开发实习生",
            "jd_source": {"kind": "text", "text": "JD"},
            "interview": {"topic": "Memory", "questions": 1},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    response = client.post(
        "/api/runs",
        json={
            "module": "interview",
            "mode": "knowledge_qa",
            "context_id": "ctx_local_default",
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "queued"
    final_payload = _wait_for_terminal_run(client, payload["run_id"])
    assert final_payload["status"] == "succeeded"
    assert final_payload["data"]["concept_sections"][0]["title"] == "Memory"
    assert final_payload["data"]["concept_explainer_markdown"] == "讲义"
    assert final_payload["data"]["answer_checklist"] == ["先讲事实", "再讲取舍"]


def test_mock_interview_uses_resume_instead_of_saved_topic(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    captured: dict[str, Any] = {}

    def fake_interview_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        captured["inputs"] = inputs
        return _fake_interview_outputs(inputs, out_dir)

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_interview_outputs",
        fake_interview_outputs,
    )
    client = _client(tmp_path)
    client.put(
        "/api/context/default",
        json={
            "target_role": "Agent开发实习生",
            "jd_source": {"kind": "text", "text": "JD 要求熟悉 Agent workflow"},
            "resume_source": {"kind": "text", "text": "候选人做过 FastAPI + LangGraph 项目"},
            "interview": {"topic": "Memory 与 vector database", "questions": 3},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    response = client.post(
        "/api/runs",
        json={
            "module": "interview",
            "mode": "mock_interview",
            "context_id": "ctx_local_default",
            "inputs": {
                "jd_source": {"kind": "text", "text": "JD 要求熟悉 Agent workflow"},
                "resume_source": {"kind": "text", "text": "候选人做过 FastAPI + LangGraph 项目"},
                "follow_up": "继续追问失败恢复",
                "conversation_context": "第 1 轮\n用户：先问架构\n助手：候选人解释了 LangGraph 节点设计。",
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    _wait_for_terminal_run(client, response.json()["run_id"])
    inputs = captured["inputs"]
    assert inputs.topic == "__career_copilot_mock_interview__"
    assert "Memory 与 vector database" not in inputs.jd
    assert "候选人做过 FastAPI + LangGraph 项目" in inputs.jd
    assert "JD 要求熟悉 Agent workflow" in inputs.jd
    assert "从面试官角度设计可能追问的问题" in inputs.jd
    assert "此前对话上下文" in inputs.jd
    assert "LangGraph 节点设计" in inputs.jd
    assert "继续追问失败恢复" in inputs.jd


def test_interview_follow_up_maps_question_to_topic_and_context(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    captured: dict[str, Any] = {}

    def fake_interview_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        captured["inputs"] = inputs
        return _fake_interview_outputs(inputs, out_dir)

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_interview_outputs",
        fake_interview_outputs,
    )
    client = _client(tmp_path)
    client.put(
        "/api/context/default",
        json={
            "target_role": "LLM 算法工程师",
            "interview": {"topic": "DPO", "questions": 1},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    response = client.post(
        "/api/runs",
        json={
            "module": "interview",
            "mode": "knowledge_qa",
            "context_id": "ctx_local_default",
            "inputs": {
                "follow_up": "介绍一下 RLHF 和 DPO 的区别",
                "conversation_context": (
                    "第 1 轮\n"
                    "用户：DPO 是什么？\n"
                    "助手：DPO 是一种偏好优化方法，联系 user@example.com 或 13812345678。"
                ),
                "questions": 1,
            },
            "llm": {"provider": "qwen", "model": "qwen-plus", "max_tokens": 128},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    _wait_for_terminal_run(client, response.json()["run_id"])
    inputs = captured["inputs"]
    assert inputs.topic == "介绍一下 RLHF 和 DPO 的区别"
    assert "上一轮主题：DPO" in inputs.jd
    assert "此前对话上下文" in inputs.jd
    assert "DPO 是一种偏好优化方法" in inputs.jd
    assert "[REDACTED_EMAIL]" in inputs.jd
    assert "[REDACTED_PHONE]" in inputs.jd
    assert "用户继续追问" in inputs.jd
    assert inputs.llm_config.max_tokens is None


def test_uploaded_docx_can_be_used_as_jd_source(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    captured: dict[str, Any] = {}

    def fake_interview_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        captured["inputs"] = inputs
        return _fake_interview_outputs(inputs, out_dir)

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_interview_outputs",
        fake_interview_outputs,
    )
    docx_path = tmp_path / "jd.docx"
    _minimal_docx(docx_path, "DPO 岗位 JD：熟悉 RLHF")
    client = _client(tmp_path)
    upload_response = client.post(
        "/api/files",
        headers={"X-Filename": quote("岗位说明.docx"), "Content-Type": "application/octet-stream"},
        content=docx_path.read_bytes(),
    )
    file_id = upload_response.json()["data"]["file_id"]

    response = client.post(
        "/api/runs",
        json={
            "module": "interview",
            "mode": "knowledge_qa",
            "context_id": "ctx_local_default",
            "inputs": {"jd_source": {"kind": "uploaded_file", "file_id": file_id}, "questions": 1},
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )

    assert response.status_code == 200
    _wait_for_terminal_run(client, response.json()["run_id"])
    assert "DPO 岗位 JD" in captured["inputs"].jd


def test_run_history_survives_service_recreation(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        _fake_profile_outputs,
    )
    client = _client(tmp_path)
    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {"kind": "text", "text": "Resume"},
                "experience_source": {"kind": "text", "text": "经历"},
                "conversation_context": "上一轮回答包含私密内容 user@example.com",
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )
    run_id = response.json()["run_id"]
    _wait_for_terminal_run(client, run_id)

    recreated = _client(tmp_path)
    run_response = recreated.get(f"/api/runs/{run_id}")
    history_response = recreated.get("/api/runs?limit=10")
    artifact_response = recreated.get(f"/api/runs/{run_id}/artifacts/resume_experience_rewrite.md")

    assert run_response.status_code == 200
    assert run_response.json()["status"] == "succeeded"
    assert history_response.status_code == 200
    assert history_response.json()["data"]["runs"][0]["run_id"] == run_id
    assert artifact_response.status_code == 200
    assert artifact_response.json()["data"]["content"] == "改写后的经历"
    saved_request = recreated.app.state.run_service.store.get_request(run_id)
    assert saved_request is not None
    assert saved_request.inputs.conversation_context is None


def test_service_recreation_marks_active_runs_cancelled(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    release = Event()

    def slow_profile_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        release.wait(timeout=1.0)
        return _fake_profile_outputs(inputs, out_dir)

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        slow_profile_outputs,
    )
    client = _client(tmp_path)
    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {"kind": "text", "text": "Resume"},
                "experience_source": {"kind": "text", "text": "经历"},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )
    run_id = response.json()["run_id"]

    recreated = _client(tmp_path)
    recovered = recreated.get(f"/api/runs/{run_id}").json()
    release.set()

    assert recovered["status"] == "cancelled"
    assert recovered["error"]["code"] == "run_interrupted"


def test_cancel_run_keeps_cancelled_status_after_worker_returns(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    release = Event()
    started = Event()

    def slow_profile_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        started.set()
        assert release.wait(timeout=1.0)
        return _fake_profile_outputs(inputs, out_dir)

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        slow_profile_outputs,
    )
    client = _client(tmp_path)
    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {"kind": "text", "text": "Resume"},
                "experience_source": {"kind": "text", "text": "经历"},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )
    run_id = response.json()["run_id"]
    assert started.wait(timeout=1.0)

    cancel_response = client.post(f"/api/runs/{run_id}/cancel")
    release.set()
    final_payload = _wait_for_terminal_run(client, run_id)

    assert cancel_response.status_code == 200
    assert cancel_response.json()["status"] == "cancelled"
    assert cancel_response.json()["error"]["code"] == "run_cancelled"
    assert final_payload["status"] == "cancelled"
    assert final_payload["error"]["code"] == "run_cancelled"


def test_cancelled_run_does_not_publish_artifacts_after_runner_checkpoint(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    release = Event()
    started = Event()

    def slow_profile_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        started.set()
        assert release.wait(timeout=1.0)
        return _fake_profile_outputs(inputs, out_dir)

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        slow_profile_outputs,
    )
    client = _client(tmp_path)
    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {"kind": "text", "text": "Resume"},
                "experience_source": {"kind": "text", "text": "经历"},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )
    run_id = response.json()["run_id"]
    assert started.wait(timeout=1.0)

    cancel_response = client.post(f"/api/runs/{run_id}/cancel")
    release.set()
    final_payload = _wait_for_terminal_run(client, run_id)

    assert cancel_response.json()["status"] == "cancelled"
    assert final_payload["status"] == "cancelled"
    assert final_payload["data"] is None
    assert final_payload["artifacts"] == []
    assert not (tmp_path / "reports" / run_id).exists()


def test_deleted_cancelled_run_is_not_recreated_when_worker_returns(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    release = Event()
    started = Event()

    def slow_profile_outputs(inputs: object, out_dir: Path) -> dict[str, Any]:
        started.set()
        assert release.wait(timeout=1.0)
        return _fake_profile_outputs(inputs, out_dir)

    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        slow_profile_outputs,
    )
    client = _client(tmp_path)
    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {"kind": "text", "text": "Resume"},
                "experience_source": {"kind": "text", "text": "经历"},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )
    run_id = response.json()["run_id"]
    assert started.wait(timeout=1.0)

    cancel_response = client.post(f"/api/runs/{run_id}/cancel")
    delete_response = client.delete(f"/api/runs/{run_id}")
    release.set()
    sleep(0.05)
    missing_response = client.get(f"/api/runs/{run_id}")

    assert cancel_response.json()["status"] == "cancelled"
    assert delete_response.status_code == 200
    assert missing_response.status_code == 404
    assert missing_response.json()["error"]["code"] == "run_not_found"


def test_delete_run_removes_history_and_artifact_directory(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        _fake_profile_outputs,
    )
    client = _client(tmp_path)
    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {"kind": "text", "text": "Resume"},
                "experience_source": {"kind": "text", "text": "经历"},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )
    run_id = response.json()["run_id"]
    final_payload = _wait_for_terminal_run(client, run_id)
    artifact_path = Path(final_payload["artifacts"][0]["path"])

    delete_response = client.delete(f"/api/runs/{run_id}")
    missing_response = client.get(f"/api/runs/{run_id}")

    assert delete_response.status_code == 200
    assert delete_response.json()["data"] == {"deleted": True, "run_id": run_id}
    assert missing_response.status_code == 404
    assert not artifact_path.parent.exists()


def test_export_runs_omits_raw_inputs_and_session_secret(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        _fake_profile_outputs,
    )
    client = _client(tmp_path)
    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {"kind": "text", "text": "Resume user@example.com"},
                "experience_source": {"kind": "text", "text": "经历 13812345678"},
            },
            "llm": {
                "provider": "qwen",
                "model": "qwen-plus",
                "api_key_source": {"kind": "session_secret", "value": "sk-test-secret"},
            },
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )
    _wait_for_terminal_run(client, response.json()["run_id"])

    export_response = client.get("/api/runs/export")
    rendered = str(export_response.json())

    assert export_response.status_code == 200
    assert export_response.json()["data"]["count"] == 1
    assert "user@example.com" not in rendered
    assert "13812345678" not in rendered
    assert "sk-test-secret" not in rendered
    assert "Resume user" not in rendered


def test_rerun_without_raw_inputs_requires_fresh_materials(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        _fake_profile_outputs,
    )
    client = _client(tmp_path)
    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {"kind": "text", "text": "Resume"},
                "experience_source": {"kind": "text", "text": "经历"},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": False},
        },
    )
    run_id = response.json()["run_id"]
    _wait_for_terminal_run(client, run_id)

    rerun_response = client.post(f"/api/runs/{run_id}/rerun")

    assert rerun_response.status_code == 422
    payload = rerun_response.json()
    assert payload["status"] == "needs_input"
    assert payload["error"]["code"] == "missing_required_input"


def test_rerun_with_uploaded_sources_creates_new_run(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(
        "career_copilot_api.services.runner_service.write_profile_outputs",
        _fake_profile_outputs,
    )
    client = _client(tmp_path)
    resume_upload = client.post(
        "/api/files",
        content=b"Resume",
        headers={"X-Filename": "resume.txt", "Content-Type": "text/plain"},
    )
    file_id = resume_upload.json()["data"]["file_id"]
    response = client.post(
        "/api/runs",
        json={
            "module": "profile",
            "mode": "rewrite",
            "context_id": "ctx_local_default",
            "inputs": {
                "resume_source": {"kind": "uploaded_file", "file_id": file_id},
                "experience_source": {"kind": "text", "text": "经历"},
            },
            "llm": {"provider": "qwen", "model": "qwen-plus"},
            "privacy": {"redact_pii": True, "persist_raw_inputs": True},
        },
    )
    original_run_id = response.json()["run_id"]
    _wait_for_terminal_run(client, original_run_id)

    rerun_response = client.post(f"/api/runs/{original_run_id}/rerun")
    new_run_id = rerun_response.json()["run_id"]
    final_payload = _wait_for_terminal_run(client, new_run_id)

    assert rerun_response.status_code == 200
    assert new_run_id != original_run_id
    assert final_payload["status"] == "succeeded"
