import assert from "node:assert/strict";
import test from "node:test";

import {
  ApiClientError,
  browserSessionId,
  pollRun,
  resetBrowserSessionForTests,
  saveDefaultContext,
  uploadFile,
} from "../lib/api-client";
import type { ApiEnvelope, CreateRunRequest, ProjectReportData } from "../lib/types";
import {
  buildProjectDisplayCards,
  buildInterviewFollowUpRequest,
  buildRunRequest,
  clientFailedEnvelope,
  conversationContextFromTurns,
  feedbackFormToPayload,
  isActiveRunStatus,
  llmValidationPayload,
  mergeSettingsFromContext,
  notionMarkdownContent,
  notionMarkdownFilename,
  optimisticCancellingEnvelope,
  printableMarkdownHtml,
  safeErrorMessage,
  settingsApiKeyStatus,
  settingsToContextPayload,
  sourceUploadState,
  uploadedFileMetaText,
  uploadedFileToInputState,
  uploadedFileUsageLabels,
  uploadStatusText,
  workflowProgress,
  type SettingsFormState,
} from "../lib/workbench-logic";

function settings(overrides: Partial<SettingsFormState> = {}): SettingsFormState {
  return {
    targetRole: "Agent 开发实习生",
    companyScope: "中国互联网/AI",
    timeBudget: "4 天",
    runDepth: "standard",
    tastePrefer: "Python, RAG",
    tasteAvoid: "纯前端",
    jdText: "JD 原文 contact@example.com 13800138000",
    resumeText: "简历原文 resume@example.com 13900139000",
    jdUpload: null,
    resumeUpload: null,
    interviewTopic: "Memory 与 Vector DB",
    interviewQuestions: "5",
    provider: "qwen",
    model: "qwen-plus",
    baseUrl: "",
    llmTimeout: "180",
    apiKey: "",
    localSecretProviders: [],
    redactPii: true,
    persistRawInputs: false,
    requireRerunConfirmation: true,
    ...overrides,
  };
}

test("settings payload does not persist raw JD or resume text by default", () => {
  const payload = settingsToContextPayload(settings());

  assert.equal(payload.jd_source, null);
  assert.equal(payload.resume_source, null);
  assert.equal(payload.privacy.persist_raw_inputs, false);
  assert.deepEqual(payload.taste.prefer, ["Python", "RAG"]);
  assert.deepEqual(payload.taste.avoid, ["纯前端"]);
  assert.equal(payload.llm.provider, "qwen");
  assert.equal(payload.llm.model, "qwen-plus");
  assert.equal(payload.llm.timeout, 180);
});

test("settings merge preserves session pasted JD and resume when backend drops raw inputs", () => {
  const current = settings({
    jdText: "本次粘贴的 JD",
    resumeText: "本次粘贴的简历",
  });

  const merged = mergeSettingsFromContext(
    {
      context_id: "ctx_local_default",
      target_role: "Agent 开发实习生",
      company_scope: "中国互联网/AI",
      time_budget: "4 天",
      run_depth: "standard",
      taste: { prefer: ["Python"], avoid: [] },
      jd_source: null,
      resume_source: null,
      interview: { topic: "Memory", questions: 5 },
      llm: { provider: "qwen", model: "qwen-plus" },
      privacy: { redact_pii: true, persist_raw_inputs: false },
    },
    current,
  );

  assert.equal(merged.jdText, "本次粘贴的 JD");
  assert.equal(merged.resumeText, "本次粘贴的简历");
  assert.equal(merged.persistRawInputs, false);
});

test("settings payload keeps uploaded file refs without persisting raw text", () => {
  const payload = settingsToContextPayload(
    settings({
      jdUpload: { fileId: "file_jd", filename: "jd.md", sizeBytes: 42 },
      resumeUpload: { fileId: "file_resume", filename: "resume.pdf", sizeBytes: 2048 },
    }),
  );

  assert.deepEqual(payload.jd_source, { kind: "uploaded_file", file_id: "file_jd" });
  assert.deepEqual(payload.resume_source, { kind: "uploaded_file", file_id: "file_resume" });
  assert.equal(JSON.stringify(payload).includes("contact@example.com"), false);
  assert.equal(JSON.stringify(payload).includes("resume@example.com"), false);
});

test("settings payload only includes raw sources when explicitly enabled", () => {
  const payload = settingsToContextPayload(settings({ persistRawInputs: true }));

  assert.deepEqual(payload.jd_source, {
    kind: "text",
    text: "JD 原文 contact@example.com 13800138000",
  });
  assert.deepEqual(payload.resume_source, {
    kind: "text",
    text: "简历原文 resume@example.com 13900139000",
  });
});

test("project run request sends JD and resume sources plus session API key", () => {
  const request = buildRunRequest(
    "project",
    settings({
      apiKey: "session-key",
      jdUpload: { fileId: "file_jd", filename: "jd.md", sizeBytes: 42 },
    }),
    "",
  );

  assert.equal(request.module, "project");
  assert.equal(request.mode, null);
  assert.deepEqual(request.inputs?.jd_source, { kind: "uploaded_file", file_id: "file_jd" });
  assert.deepEqual(request.inputs?.resume_source, {
    kind: "text",
    text: "简历原文 resume@example.com 13900139000",
  });
  assert.deepEqual(request.llm?.api_key_source, { kind: "session_secret", value: "session-key" });
  assert.equal(request.privacy?.redact_pii, true);
  assert.equal(request.privacy?.persist_raw_inputs, false);
});

test("project display cards merge ranking, repository profile, and fit evaluation by repo", () => {
  const data: ProjectReportData = {
    ranking: {
      main_project: " repo a ",
      candidates: [
        {
          name: "Repo A",
          repo_url: "https://github.com/demo/repo-a",
          score: 88,
          rationale: "主推理由",
          risk: "主推风险",
          evidence_summary: "主推证据",
          recommended_modification: "主推改造",
        },
        {
          name: "Repo B",
          repo_url: "https://github.com/demo/repo-b",
          score: 70,
          rationale: "备选理由",
          risk: "备选风险",
          evidence_summary: "备选证据",
          recommended_modification: "备选改造",
        },
      ],
    },
    repository_profiles: [
      {
        repo_url: "https://github.com/demo/repo-b",
        project_purpose: "Repo B 画像",
        domain: "backend",
        core_capabilities: ["API"],
        implementation_surface: "service",
        evidence_strength: "medium",
        evidence_refs: ["readme"],
        evidence_gaps: ["缺少 commit"],
        prompt_injection_risk: "low",
      },
      {
        repo_url: "https://github.com/demo/repo-a/",
        project_purpose: "Repo A 画像",
        domain: "llm",
        core_capabilities: ["DPO"],
        implementation_surface: "training",
        evidence_strength: "strong",
        evidence_refs: ["readme"],
        evidence_gaps: [],
        prompt_injection_risk: "low",
      },
    ],
    project_fit_evaluations: [
      {
        repo_url: "https://github.com/demo/repo-a/",
        role_fit_score: 90,
        resume_gap_coverage_score: 85,
        interview_story_score: 80,
        time_feasibility_score: 75,
        overall_fit_score: 83,
        recommended_modification: "做轻量改造",
        resume_positioning: "简历定位",
        interview_talk_track: "面试讲法",
        risk_flags: ["风险提示"],
        decision: "recommend",
        rationale: "评估理由",
      },
    ],
  };

  const cards = buildProjectDisplayCards(data);

  assert.equal(cards.length, 2);
  assert.equal(cards[0].candidate.name, "Repo A");
  assert.equal(cards[0].profile?.project_purpose, "Repo A 画像");
  assert.equal(cards[0].fit?.decision, "recommend");
  assert.equal(cards[0].isMain, true);
  assert.equal(cards[1].candidate.name, "Repo B");
  assert.equal(cards[1].profile?.project_purpose, "Repo B 画像");
  assert.equal(cards[1].fit, null);
  assert.equal(cards[1].isMain, false);
});

test("run request falls back to environment key source when session API key is empty", () => {
  const request = buildRunRequest("project", settings({ apiKey: "   " }), "");

  assert.deepEqual(request.llm?.api_key_source, { kind: "environment" });
});

test("run request uses local secret store when provider has saved key", () => {
  const request = buildRunRequest(
    "project",
    settings({ provider: "qwen", apiKey: "", localSecretProviders: ["qwen"] }),
    "",
  );

  assert.deepEqual(request.llm?.api_key_source, { kind: "local_secret_store" });
});

test("session API key takes precedence over local secret store", () => {
  const request = buildRunRequest(
    "project",
    settings({ provider: "qwen", apiKey: "session-key", localSecretProviders: ["qwen"] }),
    "",
  );

  assert.deepEqual(request.llm?.api_key_source, { kind: "session_secret", value: "session-key" });
});

test("settings API key status distinguishes session secret from environment fallback", () => {
  assert.deepEqual(settingsApiKeyStatus(settings({ apiKey: "session-key" })), {
    label: "会话 key 已填写",
    detail: "运行时会随本次请求发送，不写入设置、history 或 context 文件。",
    hasSessionKey: true,
    hasLocalSecret: false,
  });
  assert.deepEqual(settingsApiKeyStatus(settings({ provider: "qwen", localSecretProviders: ["qwen"] })), {
    label: "使用本地 key",
    detail: "运行时会从本地 secret store 读取当前 provider 的 key；响应和最近运行记录不会回显明文。",
    hasSessionKey: false,
    hasLocalSecret: true,
  });
  assert.deepEqual(settingsApiKeyStatus(settings({ apiKey: "" })), {
    label: "使用后端环境变量",
    detail: "未填写会话 key 且未保存本地 key 时，后端会按 provider 从环境变量或本地模型配置读取。",
    hasSessionKey: false,
    hasLocalSecret: false,
  });
});

test("upload status text covers empty, dragging, uploaded, failed, and removed states", () => {
  assert.deepEqual(uploadStatusText(null, "idle"), {
    title: "上传文件",
    detail: "最大 5MB，本地保存为 0600 权限。",
    action: "选择文件",
  });
  assert.deepEqual(uploadStatusText(null, "dragging"), {
    title: "松开即可上传",
    detail: "文件会先保存到本地上传目录，再作为本次运行输入引用。",
    action: "松开上传",
  });
  assert.deepEqual(
    uploadStatusText(
      {
        fileId: "file_demo",
        filename: "resume.md",
        sizeBytes: 2049,
      },
      "uploaded",
    ),
    {
      title: "resume.md",
      detail: "3 KB · file_demo",
      action: "重新上传",
    },
  );
  assert.deepEqual(uploadStatusText(null, "failed"), {
    title: "上传失败",
    detail: "请检查文件格式、大小和后端服务状态后重试。",
    action: "选择文件",
  });
  assert.deepEqual(uploadStatusText(null, "removed"), {
    title: "本地引用已移除",
    detail: "文件已从本次设置引用中移除；如需使用，请重新选择。",
    action: "选择文件",
  });
});

test("uploaded file metadata text does not include local paths or file contents", () => {
  assert.equal(
    uploadedFileMetaText({
      file_id: "file_demo",
      filename: "resume.md",
      size_bytes: 2049,
      source_kind: "uploaded_file",
    }),
    "3 KB · file_demo",
  );
});

test("uploaded file summary can be reused as a JD or resume input reference", () => {
  assert.deepEqual(
    uploadedFileToInputState({
      file_id: "file_reuse",
      filename: "jd.md",
      size_bytes: 512,
      source_kind: "uploaded_file",
      updated_at: "2026-06-17T00:00:00+00:00",
    }),
    {
      fileId: "file_reuse",
      filename: "jd.md",
      sizeBytes: 512,
    },
  );
});

test("uploaded file source refs can restore Settings upload state", () => {
  assert.deepEqual(sourceUploadState({ kind: "uploaded_file", file_id: "file_saved" }), {
    fileId: "file_saved",
    filename: "file_saved",
    sizeBytes: 0,
  });
  assert.equal(sourceUploadState({ kind: "text", text: "JD" }), null);
  assert.equal(sourceUploadState(null), null);
});

test("uploaded file usage labels show whether a local upload is active", () => {
  const file = {
    file_id: "file_active",
    filename: "resume.md",
    size_bytes: 512,
    source_kind: "uploaded_file" as const,
  };

  assert.deepEqual(
    uploadedFileUsageLabels(
      file,
      settings({
        jdUpload: { fileId: "file_active", filename: "resume.md", sizeBytes: 512 },
        resumeUpload: { fileId: "file_active", filename: "resume.md", sizeBytes: 512 },
      }),
    ),
    ["当前 JD", "当前简历"],
  );
  assert.deepEqual(uploadedFileUsageLabels(file, settings()), []);
});

test("feedback form payload trims input and includes page context", () => {
  assert.deepEqual(
    feedbackFormToPayload(
      {
        category: "bug",
        message: "  取消运行没有反馈，希望能看到取消中状态。  ",
        contact: "  tester@example.com  ",
      },
      "https://demo.example.com/project",
    ),
    {
      category: "bug",
      message: "取消运行没有反馈，希望能看到取消中状态。",
      contact: "tester@example.com",
      page_url: "https://demo.example.com/project",
    },
  );
});

test("feedback form payload rejects short messages before API submission", () => {
  assert.equal(
    feedbackFormToPayload(
      {
        category: "suggestion",
        message: "太短",
        contact: "",
      },
      null,
    ),
    null,
  );
});

test("uploadFile percent-encodes chinese filename and sends anonymous session header", async () => {
  const originalFetch = globalThis.fetch;
  const originalLocalStorage = globalThis.localStorage;
  let capturedHeaders: HeadersInit | undefined;
  const localStorageStub = new Map<string, string>();
  Object.defineProperty(globalThis, "localStorage", {
    configurable: true,
    value: {
      getItem: (key: string) => localStorageStub.get(key) ?? null,
      setItem: (key: string, value: string) => localStorageStub.set(key, value),
      removeItem: (key: string) => localStorageStub.delete(key),
      clear: () => localStorageStub.clear(),
      key: (index: number) => Array.from(localStorageStub.keys())[index] ?? null,
      get length() {
        return localStorageStub.size;
      },
    },
  });
  resetBrowserSessionForTests();
  globalThis.fetch = (async (_input: RequestInfo | URL, init?: RequestInit) => {
    capturedHeaders = init?.headers;
    return new Response(
      JSON.stringify({
        request_id: "req_upload",
        status: "succeeded",
        data: {
          file_id: "file_1234567890abcdef",
          filename: "简历.md",
          content_type: "text/markdown",
          size_bytes: 12,
          source_kind: "uploaded_file",
        },
        artifacts: [],
        error: null,
      }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  }) as typeof fetch;

  try {
    await uploadFile(new File(["中文简历"], "简历.md", { type: "text/markdown" }));
  } finally {
    globalThis.fetch = originalFetch;
    Object.defineProperty(globalThis, "localStorage", {
      configurable: true,
      value: originalLocalStorage,
    });
    resetBrowserSessionForTests();
  }

  assert.ok(capturedHeaders && !Array.isArray(capturedHeaders));
  const filenameHeader =
    capturedHeaders instanceof Headers
      ? capturedHeaders.get("X-Filename")
      : (capturedHeaders as Record<string, string>)["X-Filename"];
  const sessionHeader =
    capturedHeaders instanceof Headers
      ? capturedHeaders.get("X-Career-Session-Id")
      : (capturedHeaders as Record<string, string>)["X-Career-Session-Id"];
  assert.equal(filenameHeader, "%E7%AE%80%E5%8E%86.md");
  assert.notEqual(filenameHeader, "简历.md");
  assert.match(sessionHeader ?? "", /^ccs_[A-Za-z0-9_-]{24,96}$/);
});

test("all API requests reuse one browser session id from local storage", async () => {
  const originalFetch = globalThis.fetch;
  const originalLocalStorage = globalThis.localStorage;
  const localStorageStub = new Map<string, string>([
    ["career-copilot-session-id", "ccs_existingBrowserSession001"],
  ]);
  const capturedSessionHeaders: Array<string | undefined> = [];
  Object.defineProperty(globalThis, "localStorage", {
    configurable: true,
    value: {
      getItem: (key: string) => localStorageStub.get(key) ?? null,
      setItem: (key: string, value: string) => localStorageStub.set(key, value),
      removeItem: (key: string) => localStorageStub.delete(key),
      clear: () => localStorageStub.clear(),
      key: (index: number) => Array.from(localStorageStub.keys())[index] ?? null,
      get length() {
        return localStorageStub.size;
      },
    },
  });
  resetBrowserSessionForTests();
  globalThis.fetch = (async (_input: RequestInfo | URL, init?: RequestInit) => {
    const headers = init?.headers;
    capturedSessionHeaders.push(
      headers instanceof Headers
        ? (headers.get("X-Career-Session-Id") ?? undefined)
        : (headers as Record<string, string> | undefined)?.["X-Career-Session-Id"],
    );
    return new Response(
      JSON.stringify({
        context_id: "ctx_local_default",
        target_role: "Agent 开发实习生",
        privacy: { redact_pii: true, persist_raw_inputs: false },
      }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  }) as typeof fetch;

  try {
    const first = browserSessionId();
    await saveDefaultContext(settingsToContextPayload(settings()));
    const second = browserSessionId();

    assert.equal(first, "ccs_existingBrowserSession001");
    assert.equal(second, first);
    assert.deepEqual(capturedSessionHeaders, [first]);
  } finally {
    globalThis.fetch = originalFetch;
    Object.defineProperty(globalThis, "localStorage", {
      configurable: true,
      value: originalLocalStorage,
    });
    resetBrowserSessionForTests();
  }
});

test("profile rewrite request keeps the experience text as the mode-specific input", () => {
  const request = buildRunRequest("profileRewrite", settings(), "负责 RAG pipeline 和评测。");

  assert.equal(request.module, "profile");
  assert.equal(request.mode, "rewrite");
  assert.equal(request.inputs?.resume_source, undefined);
  assert.deepEqual(request.inputs?.experience_source, {
    kind: "text",
    text: "负责 RAG pipeline 和评测。",
  });
  assert.equal(request.llm?.max_tokens, undefined);
});

test("interview requests do not set an output token cap", () => {
  const request = buildRunRequest("interviewKnowledge", settings(), "");

  assert.equal(request.module, "interview");
  assert.equal(request.mode, "knowledge_qa");
  assert.equal(request.llm?.max_tokens, undefined);
});

test("interview follow-up request sends the user question to the backend", () => {
  const context = conversationContextFromTurns([
    {
      user: "DPO 是什么？",
      assistant: "DPO 是一种偏好优化方法。",
    },
  ]);
  const request = buildInterviewFollowUpRequest("interviewKnowledge", settings(), "介绍一下 DPO", context);

  assert.equal(request.module, "interview");
  assert.equal(request.mode, "knowledge_qa");
  assert.equal(request.inputs?.topic, "介绍一下 DPO");
  assert.equal(request.inputs?.follow_up, "介绍一下 DPO");
  assert.match(request.inputs?.conversation_context ?? "", /DPO 是一种偏好优化方法/);
  assert.equal(request.inputs?.questions, 1);
  assert.equal(request.llm?.max_tokens, undefined);
});

test("mock interview follow-up keeps resume and JD context", () => {
  const request = buildInterviewFollowUpRequest(
    "interviewMock",
    settings(),
    "继续追问项目失败恢复",
    "第 1 轮\n用户：先问架构\n助手：回答了 LangGraph 架构",
  );

  assert.equal(request.module, "interview");
  assert.equal(request.mode, "mock_interview");
  assert.equal(request.inputs?.follow_up, "继续追问项目失败恢复");
  assert.match(request.inputs?.conversation_context ?? "", /LangGraph 架构/);
  assert.equal(request.inputs?.questions, 1);
  assert.deepEqual(request.inputs?.jd_source, {
    kind: "text",
    text: "JD 原文 contact@example.com 13800138000",
  });
  assert.deepEqual(request.inputs?.resume_source, {
    kind: "text",
    text: "简历原文 resume@example.com 13900139000",
  });
});

test("conversation context keeps recent turns and truncates oversized answers", () => {
  const turns = Array.from({ length: 8 }, (_, index) => ({
    user: `问题 ${index + 1}`,
    assistant: index === 7 ? "A".repeat(1500) : `回答 ${index + 1}`,
  }));

  const context = conversationContextFromTurns(turns);

  assert.ok(context);
  assert.doesNotMatch(context, /问题 1/);
  assert.match(context, /问题 3/);
  assert.match(context, /问题 8/);
  assert.match(context, /\.\.\./);
  assert.ok(context.length < 9000);
});

test("LLM validation payload uses current provider config without changing privacy settings", () => {
  const payload = llmValidationPayload(settings({ apiKey: "session-key", llmTimeout: "12" }));

  assert.equal(payload.provider, "qwen");
  assert.equal(payload.model, "qwen-plus");
  assert.equal(payload.max_tokens, undefined);
  assert.equal(payload.timeout, 12);
  assert.deepEqual(payload.api_key_source, { kind: "session_secret", value: "session-key" });
});

test("profile projects request maps to the standalone project analysis mode", () => {
  const request = buildRunRequest("profileProjects", settings(), "");

  assert.equal(request.module, "profile");
  assert.equal(request.mode, "projects");
  assert.deepEqual(request.inputs?.resume_source, {
    kind: "text",
    text: "简历原文 resume@example.com 13900139000",
  });
  assert.equal(request.inputs?.experience_source, undefined);
});

test("unsafe API errors are passed through as envelopes without exposing raw message as a frontend fallback", () => {
  const request: CreateRunRequest = {
    module: "profile",
    mode: "readiness",
    llm: { provider: "qwen" },
    privacy: { redact_pii: true, persist_raw_inputs: false },
  };
  const unsafeEnvelope: ApiEnvelope<unknown> = {
    request_id: "req_unsafe",
    run_id: "run_unsafe",
    status: "failed",
    module: "profile",
    mode: "readiness",
    data: null,
    workflow_steps: [],
    artifacts: [],
    error: {
      code: "llm_request_failed",
      message: "provider returned secret stack trace",
      retryable: true,
      safe_to_show: false,
      next_action: "do not show this either",
    },
  };
  const error = new ApiClientError("请求失败。后端返回了不可直接展示的错误详情。", 502, unsafeEnvelope);

  const envelope = clientFailedEnvelope(request, error);

  assert.equal(envelope.error?.safe_to_show, false);
  assert.equal(envelope.error?.message, "provider returned secret stack trace");
  assert.equal(error.message, "请求失败。后端返回了不可直接展示的错误详情。");
});

test("safe error message hides unsafe backend details", () => {
  assert.equal(
    safeErrorMessage({
      message: "provider returned secret stack trace",
      safe_to_show: false,
    }),
    "本次操作失败。后端返回的详细错误不适合直接展示，请检查日志或联系维护者。",
  );
  assert.equal(
    safeErrorMessage({
      message: "请补充简历。",
      safe_to_show: true,
    }),
    "请补充简历。",
  );
  assert.equal(
    safeErrorMessage({
      code: "run_queue_full",
      message: "raw queue full detail",
      safe_to_show: true,
    }),
    "当前使用人数较多，请稍后重试。",
  );
  assert.equal(
    safeErrorMessage({
      code: "session_run_limit_exceeded",
      message: "raw session limit detail",
      safe_to_show: true,
    }),
    "当前使用人数较多，请稍后重试。",
  );
});

test("active run status includes cancelling", () => {
  assert.equal(isActiveRunStatus("queued"), true);
  assert.equal(isActiveRunStatus("running"), true);
  assert.equal(isActiveRunStatus("cancelling"), true);
  assert.equal(isActiveRunStatus("cancelled"), false);
  assert.equal(isActiveRunStatus("succeeded"), false);
});

test("optimistic cancelling envelope gives immediate feedback for active runs", () => {
  const envelope: ApiEnvelope<unknown> = {
    request_id: "req_running",
    run_id: "run_cancel",
    status: "running",
    module: "project",
    mode: null,
    data: null,
    workflow_steps: [
      {
        id: "search_github",
        label: "搜索 GitHub",
        status: "succeeded",
        detail: "已完成搜索。",
      },
      {
        id: "rank_projects",
        label: "生成推荐",
        status: "running",
        detail: "正在调用模型。",
      },
    ],
    artifacts: [],
    error: null,
  };

  const cancelling = optimisticCancellingEnvelope(envelope);

  assert.equal(cancelling.status, "cancelling");
  assert.equal(cancelling.run_id, "run_cancel");
  assert.equal(cancelling.workflow_steps[0]?.detail, "已完成搜索。");
  assert.equal(cancelling.workflow_steps[1]?.detail, "已请求取消运行，后端会尽快释放执行位并保持已取消终态。");
});

test("optimistic cancelling envelope leaves terminal runs unchanged", () => {
  const envelope: ApiEnvelope<unknown> = {
    request_id: "req_done",
    run_id: "run_done",
    status: "succeeded",
    module: "profile",
    mode: "readiness",
    data: {},
    workflow_steps: [],
    artifacts: [],
    error: null,
  };

  assert.equal(optimisticCancellingEnvelope(envelope), envelope);
});

test("workflow progress uses real workflow step status", () => {
  const progress = workflowProgress([
    {
      id: "plan_search",
      label: "规划搜索",
      status: "succeeded",
      detail: "已生成搜索 query。",
    },
    {
      id: "search_github",
      label: "搜索候选仓库",
      status: "running",
      detail: "正在调用 GitHub Search。",
    },
    {
      id: "enrich_evidence",
      label: "补全 GitHub 证据",
      status: "pending",
      detail: "等待抓取 README。",
    },
  ]);

  assert.equal(progress.completed, 1);
  assert.equal(progress.total, 3);
  assert.equal(progress.percent, 50);
  assert.equal(progress.activeLabel, "搜索候选仓库");
});

test("workflow progress handles missing backend steps without fake progress", () => {
  const progress = workflowProgress([]);

  assert.equal(progress.completed, 0);
  assert.equal(progress.total, 0);
  assert.equal(progress.percent, 0);
  assert.equal(progress.activeLabel, "等待后端返回阶段状态");
});

test("notion markdown export wraps run metadata", () => {
  const content = notionMarkdownContent("# Report\n\nhello", "run_abc");

  assert.equal(notionMarkdownFilename("run_abc"), "run_abc-notion-import.md");
  assert.match(content, /^# Career Copilot Run run_abc/);
  assert.match(content, /Imported from the local Career Copilot workbench/);
  assert.match(content, /# Report/);
});

test("printable markdown html escapes markdown content", () => {
  const html = printableMarkdownHtml("# <script>alert(1)</script>", "run <abc>");

  assert.match(html, /run &lt;abc&gt;/);
  assert.match(html, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
  assert.doesNotMatch(html, /<script>alert/);
});

test("pollRun reports intermediate envelopes through onUpdate", async () => {
  const initial: ApiEnvelope<unknown> = {
    request_id: "req_initial",
    run_id: "run_poll",
    status: "queued",
    module: "profile",
    mode: "readiness",
    data: null,
    workflow_steps: [],
    artifacts: [],
    error: null,
  };
  const running: ApiEnvelope<unknown> = {
    ...initial,
    request_id: "req_running",
    status: "running",
  };
  const cancelling: ApiEnvelope<unknown> = {
    ...initial,
    request_id: "req_cancelling",
    status: "cancelling",
  };
  const succeeded: ApiEnvelope<unknown> = {
    ...initial,
    request_id: "req_done",
    status: "succeeded",
    data: {},
  };
  const fetches = [running, cancelling, succeeded];
  const previousFetch = globalThis.fetch;
  globalThis.fetch = (async () => {
    const payload = fetches.shift();
    assert.ok(payload);
    return new Response(JSON.stringify(payload), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  }) as typeof fetch;
  try {
    const updates: string[] = [];
    const finalEnvelope = await pollRun(initial, {
      intervalMs: 0,
      timeoutMs: 1000,
      onUpdate: (envelope) => updates.push(envelope.status),
    });

    assert.equal(finalEnvelope.status, "succeeded");
    assert.deepEqual(updates, ["running", "cancelling", "succeeded"]);
  } finally {
    globalThis.fetch = previousFetch;
  }
});
