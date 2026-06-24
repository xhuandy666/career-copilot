import { ApiClientError } from "./api-client";
import type {
  ApiEnvelope,
  CreateRunRequest,
  FeedbackCategory,
  FeedbackRequest,
  GlobalContext,
  InterviewReportData,
  PrivacyConfig,
  ProfileReportData,
  ProjectCandidate,
  ProjectFitEvaluation,
  ProjectReportData,
  RepositoryProfile,
  RunStatus,
  UpdateContextRequest,
  UploadedFileSummary,
  WorkflowStep,
} from "./types";

export type ProfileMode = "readiness" | "rewrite" | "projects";
export type TaskRunState = "idle" | ApiEnvelope<unknown>["status"];
export type UploadState = "idle" | "dragging" | "uploading" | "uploaded" | "failed" | "removed";
export type ModuleRunKey =
  | "project"
  | "profileReadiness"
  | "profileRewrite"
  | "profileProjects"
  | "interviewKnowledge"
  | "interviewMock";
export type UploadedInputState = {
  fileId: string;
  filename: string;
  sizeBytes: number;
};
export type FeedbackFormState = {
  category: FeedbackCategory;
  message: string;
  contact: string;
};
export type ConversationTurn = {
  user: string;
  assistant: string;
};
export type ProjectDisplayCard = {
  candidate: ProjectCandidate;
  profile: RepositoryProfile | null;
  fit: ProjectFitEvaluation | null;
  isMain: boolean;
};

const MAX_CONVERSATION_TURNS = 6;
const MAX_CONVERSATION_FIELD_CHARS = 1200;

export function uploadStatusText(
  upload: UploadedInputState | null,
  uploadState: UploadState,
): { title: string; detail: string; action: string } {
  if (uploadState === "dragging") {
    return {
      title: "松开即可上传",
      detail: "文件会先保存到本地上传目录，再作为本次运行输入引用。",
      action: "松开上传",
    };
  }
  if (uploadState === "uploading") {
    return {
      title: "正在处理文件",
      detail: "上传或删除进行中，请等待当前操作结束。",
      action: "处理中",
    };
  }
  if (uploadState === "failed") {
    return {
      title: upload?.filename ?? "上传失败",
      detail: "请检查文件格式、大小和后端服务状态后重试。",
      action: upload ? "重新上传" : "选择文件",
    };
  }
  if (uploadState === "removed") {
    return {
      title: "本地引用已移除",
      detail: "文件已从本次设置引用中移除；如需使用，请重新选择。",
      action: "选择文件",
    };
  }
  if (upload) {
    return {
      title: upload.filename,
      detail: `${Math.ceil(upload.sizeBytes / 1024)} KB · ${upload.fileId}`,
      action: "重新上传",
    };
  }
  return {
    title: "上传文件",
    detail: "最大 5MB，本地保存为 0600 权限。",
    action: "选择文件",
  };
}

export function uploadedFileMetaText(file: UploadedFileSummary): string {
  const sizeKb = Math.max(1, Math.ceil(file.size_bytes / 1024));
  const updated = file.updated_at ? ` · ${new Date(file.updated_at).toLocaleString("zh-CN")}` : "";
  return `${sizeKb} KB · ${file.file_id}${updated}`;
}

export function uploadedFileToInputState(file: UploadedFileSummary): UploadedInputState {
  return {
    fileId: file.file_id,
    filename: file.filename,
    sizeBytes: file.size_bytes,
  };
}

export function uploadedFileUsageLabels(
  file: UploadedFileSummary,
  settings: { jdUpload: UploadedInputState | null; resumeUpload: UploadedInputState | null },
): string[] {
  const labels: string[] = [];
  if (settings.jdUpload?.fileId === file.file_id) labels.push("当前 JD");
  if (settings.resumeUpload?.fileId === file.file_id) labels.push("当前简历");
  return labels;
}

export function buildProjectDisplayCards(data: ProjectReportData): ProjectDisplayCard[] {
  const candidates = data.ranking?.candidates ?? [];
  const mainProjectName = normalizedProjectName(data.ranking?.main_project);
  const profilesByRepo = new Map(
    (data.repository_profiles ?? []).map((profile) => [normalizedRepoUrl(profile.repo_url), profile]),
  );
  const fitsByRepo = new Map(
    (data.project_fit_evaluations ?? []).map((fit) => [normalizedRepoUrl(fit.repo_url), fit]),
  );
  return candidates.map((candidate) => ({
    candidate,
    profile: profilesByRepo.get(normalizedRepoUrl(candidate.repo_url)) ?? null,
    fit: fitsByRepo.get(normalizedRepoUrl(candidate.repo_url)) ?? null,
    isMain: normalizedProjectName(candidate.name) === mainProjectName,
  }));
}

function normalizedRepoUrl(value: string): string {
  return value.trim().replace(/\/+$/, "");
}

function normalizedProjectName(value?: string): string {
  return (value ?? "").trim().toLocaleLowerCase();
}

export function feedbackFormToPayload(
  feedback: FeedbackFormState,
  pageUrl: string | null,
): FeedbackRequest | null {
  const message = feedback.message.trim();
  if (message.length < 10) return null;
  const contact = feedback.contact.trim();
  return {
    category: feedback.category,
    message,
    contact: contact || null,
    page_url: pageUrl,
  };
}

export function notionMarkdownFilename(runId: string): string {
  return `${runId}-notion-import.md`;
}

export function notionMarkdownContent(markdown: string, runId: string): string {
  const cleaned = markdown.trim();
  return [
    `# Career Copilot Run ${runId}`,
    "",
    "> Imported from the local Career Copilot workbench. Review sensitive content before sharing.",
    "",
    cleaned,
    "",
  ].join("\n");
}

export function printableMarkdownHtml(markdown: string, title: string): string {
  return `<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <title>${escapeHtml(title)}</title>
  <style>
    body {
      color: #111827;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      line-height: 1.65;
      margin: 32px;
    }
    pre {
      font: inherit;
      white-space: pre-wrap;
      word-break: break-word;
    }
    @page {
      margin: 18mm;
    }
  </style>
</head>
<body>
  <pre>${escapeHtml(markdown)}</pre>
</body>
</html>`;
}

export function isActiveRunStatus(status: RunStatus | TaskRunState): boolean {
  return status === "queued" || status === "running" || status === "cancelling";
}

export function optimisticCancellingEnvelope<T>(envelope: ApiEnvelope<T>): ApiEnvelope<T> {
  if (!isActiveRunStatus(envelope.status)) return envelope;
  return {
    ...envelope,
    status: "cancelling",
    workflow_steps: envelope.workflow_steps.map((step) =>
      step.status === "running"
        ? {
            ...step,
            detail: "已请求取消运行，后端会尽快释放执行位并保持已取消终态。",
          }
        : step,
    ),
  };
}

export function workflowProgress(steps: WorkflowStep[]): {
  completed: number;
  total: number;
  percent: number;
  activeLabel: string;
} {
  const total = steps.length;
  if (total === 0) {
    return {
      completed: 0,
      total: 0,
      percent: 0,
      activeLabel: "等待后端返回阶段状态",
    };
  }
  const completed = steps.filter((step) => step.status === "succeeded").length;
  const active = steps.find((step) => step.status === "running");
  const failed = steps.find((step) => step.status === "failed");
  const activeIndex = active ? steps.indexOf(active) : failed ? steps.indexOf(failed) : completed;
  const activeCredit = active || failed ? 0.5 : 0;
  const progressUnits = Math.min(total, Math.max(0, completed + activeCredit));
  return {
    completed,
    total,
    percent: Math.round((progressUnits / total) * 100),
    activeLabel: active?.label ?? failed?.label ?? steps[Math.min(activeIndex, total - 1)]?.label ?? "等待开始",
  };
}

export type SettingsFormState = {
  targetRole: string;
  companyScope: string;
  timeBudget: string;
  runDepth: string;
  tastePrefer: string;
  tasteAvoid: string;
  jdText: string;
  resumeText: string;
  jdUpload: UploadedInputState | null;
  resumeUpload: UploadedInputState | null;
  interviewTopic: string;
  interviewQuestions: string;
  provider: string;
  model: string;
  baseUrl: string;
  llmTimeout: string;
  apiKey: string;
  localSecretProviders: string[];
  redactPii: boolean;
  persistRawInputs: boolean;
  requireRerunConfirmation: boolean;
};

type ModuleRunEnvelope =
  | ApiEnvelope<ProjectReportData>
  | ApiEnvelope<ProfileReportData>
  | ApiEnvelope<InterviewReportData>;

export function settingsToContextPayload(settings: SettingsFormState): UpdateContextRequest {
  const shouldPersistRawInputs = settings.persistRawInputs;
  return {
    target_role: settings.targetRole,
    company_scope: settings.companyScope,
    time_budget: settings.timeBudget,
    run_depth: settings.runDepth || "standard",
    taste: {
      prefer: splitInputList(settings.tastePrefer),
      avoid: splitInputList(settings.tasteAvoid),
    },
    jd_source: contextSourceFromUploadOrText(settings.jdUpload, settings.jdText, shouldPersistRawInputs),
    resume_source: contextSourceFromUploadOrText(
      settings.resumeUpload,
      settings.resumeText,
      shouldPersistRawInputs,
    ),
    interview: {
      topic: settings.interviewTopic.trim() || null,
      questions: parseQuestionCount(settings.interviewQuestions),
    },
    llm: {
      provider: settings.provider.trim() || null,
      model: settings.model.trim() || null,
      base_url: settings.baseUrl.trim() || null,
      timeout: parsePositiveNumber(settings.llmTimeout),
    },
    privacy: privacyPayload(settings),
  };
}

export function buildRunRequest(
  key: ModuleRunKey,
  settings: SettingsFormState,
  profileExperienceText: string,
): CreateRunRequest {
  const base = baseRunRequest(settings);
  if (key === "project") {
    return {
      ...base,
      module: "project",
      mode: null,
      inputs: {
        jd_source: sourceFromUploadOrText(settings.jdUpload, settings.jdText),
        resume_source: sourceFromUploadOrText(settings.resumeUpload, settings.resumeText),
      },
    };
  }
  if (key === "profileReadiness") {
    return {
      ...base,
      module: "profile",
      mode: "readiness",
      inputs: {
        resume_source: sourceFromUploadOrText(settings.resumeUpload, settings.resumeText),
      },
    };
  }
  if (key === "profileRewrite") {
    return {
      ...base,
      module: "profile",
      mode: "rewrite",
      inputs: {
        experience_source: textSourceOrNull(profileExperienceText),
      },
    };
  }
  if (key === "profileProjects") {
    return {
      ...base,
      module: "profile",
      mode: "projects",
      inputs: {
        resume_source: sourceFromUploadOrText(settings.resumeUpload, settings.resumeText),
      },
    };
  }
  if (key === "interviewKnowledge") {
    return {
      ...base,
      module: "interview",
      mode: "knowledge_qa",
      inputs: {
        topic: settings.interviewTopic.trim() || null,
        questions: parseQuestionCount(settings.interviewQuestions),
      },
    };
  }
  return {
    ...base,
    module: "interview",
    mode: "mock_interview",
    inputs: {
      jd_source: sourceFromUploadOrText(settings.jdUpload, settings.jdText),
      resume_source: sourceFromUploadOrText(settings.resumeUpload, settings.resumeText),
      target_role: settings.targetRole.trim() || null,
      questions: parseQuestionCount(settings.interviewQuestions),
    },
  };
}

type BaseRunRequest = {
  context_id: string;
  llm: NonNullable<CreateRunRequest["llm"]>;
  privacy: PrivacyConfig;
};

function baseRunRequest(settings: SettingsFormState): BaseRunRequest {
  return {
    context_id: "ctx_local_default",
    llm: {
      provider: settings.provider.trim() || null,
      model: settings.model.trim() || null,
      base_url: settings.baseUrl.trim() || null,
      timeout: parsePositiveNumber(settings.llmTimeout),
      api_key_source: apiKeySourcePayload(settings),
    },
    privacy: privacyPayload(settings),
  };
}

export function buildInterviewFollowUpRequest(
  key: Extract<ModuleRunKey, "interviewKnowledge" | "interviewMock">,
  settings: SettingsFormState,
  question: string,
  conversationContext?: string | null,
): CreateRunRequest {
  const base = baseRunRequest(settings);
  const followUp = question.trim();
  const context = conversationContext?.trim() || null;
  if (key === "interviewKnowledge") {
    return {
      ...base,
      module: "interview",
      mode: "knowledge_qa",
      inputs: {
        topic: followUp,
        follow_up: followUp,
        conversation_context: context,
        questions: 1,
      },
    };
  }
  return {
    ...base,
    module: "interview",
    mode: "mock_interview",
    inputs: {
      jd_source: sourceFromUploadOrText(settings.jdUpload, settings.jdText),
      resume_source: sourceFromUploadOrText(settings.resumeUpload, settings.resumeText),
      target_role: settings.targetRole.trim() || null,
      follow_up: followUp,
      conversation_context: context,
      questions: 1,
    },
  };
}

export function conversationContextFromTurns(turns: ConversationTurn[]): string | null {
  const boundedTurns = turns
    .map((turn) => ({
      user: truncateForConversationContext(turn.user.trim()),
      assistant: truncateForConversationContext(turn.assistant.trim()),
    }))
    .filter((turn) => turn.user || turn.assistant)
    .slice(-MAX_CONVERSATION_TURNS);
  if (!boundedTurns.length) return null;
  return boundedTurns
    .map((turn, index) => {
      const parts = [`第 ${index + 1} 轮`];
      if (turn.user) parts.push(`用户：${turn.user}`);
      if (turn.assistant) parts.push(`助手：${turn.assistant}`);
      return parts.join("\n");
    })
    .join("\n\n");
}

export function llmValidationPayload(settings: SettingsFormState): NonNullable<CreateRunRequest["llm"]> {
  return baseRunRequest(settings).llm;
}

export function clientFailedEnvelope(request: CreateRunRequest, error: unknown): ModuleRunEnvelope {
  if (error instanceof ApiClientError && error.envelope) {
    return error.envelope as ModuleRunEnvelope;
  }
  return {
    request_id: "req_frontend_failed",
    run_id: null,
    status: "failed",
    module: request.module,
    mode: request.mode ?? null,
    data: null,
    workflow_steps: [],
    artifacts: [],
    error: {
      code: "frontend_request_failed",
      message: errorMessage(error),
      retryable: true,
      safe_to_show: true,
      details: { module: request.module },
      next_action: "请确认 FastAPI 后端已在 127.0.0.1:8000 启动，或设置 NEXT_PUBLIC_API_BASE_URL 后重试。",
    },
    meta: {
      provider: request.llm?.provider ?? null,
      model: request.llm?.model ?? null,
      raw_inputs_saved: request.privacy?.persist_raw_inputs ?? false,
    },
  };
}

export function safeErrorMessage(
  error: { code?: string; message: string; safe_to_show?: boolean } | null | undefined,
): string {
  if (!error) return "请求失败。";
  if (error.code === "run_queue_full" || error.code === "session_run_limit_exceeded") {
    return "当前使用人数较多，请稍后重试。";
  }
  return error.safe_to_show === false
    ? "本次操作失败。后端返回的详细错误不适合直接展示，请检查日志或联系维护者。"
    : error.message;
}

export function settingsProviderLabel(settings: SettingsFormState): string {
  const provider = settings.provider.trim();
  const model = settings.model.trim();
  if (!provider && !model) return "provider 未配置";
  return [provider || "provider", model].filter(Boolean).join(" / ");
}

export function settingsApiKeyStatus(settings: SettingsFormState): {
  label: string;
  detail: string;
  hasSessionKey: boolean;
  hasLocalSecret: boolean;
} {
  if (settings.apiKey.trim()) {
    return {
      label: "会话 key 已填写",
      detail: "运行时会随本次请求发送，不写入设置、history 或 context 文件。",
      hasSessionKey: true,
      hasLocalSecret: hasLocalSecretForProvider(settings),
    };
  }
  if (hasLocalSecretForProvider(settings)) {
    return {
      label: "使用本地 key",
      detail: "运行时会从本地 secret store 读取当前 provider 的 key；响应和最近运行记录不会回显明文。",
      hasSessionKey: false,
      hasLocalSecret: true,
    };
  }
  return {
    label: "使用后端环境变量",
    detail: "未填写会话 key 且未保存本地 key 时，后端会按 provider 从环境变量或本地模型配置读取。",
    hasSessionKey: false,
    hasLocalSecret: false,
  };
}

export function hasLocalSecretForProvider(settings: SettingsFormState): boolean {
  const provider = settings.provider.trim();
  return Boolean(provider && settings.localSecretProviders.includes(provider));
}

export function sourceText(source: GlobalContext["jd_source"]): string {
  return source?.kind === "text" ? source.text : "";
}

export function sourceUploadState(source: GlobalContext["jd_source"]): UploadedInputState | null {
  if (source?.kind !== "uploaded_file") return null;
  return {
    fileId: source.file_id,
    filename: source.file_id,
    sizeBytes: 0,
  };
}

export function mergeSettingsFromContext(
  context: GlobalContext,
  current: SettingsFormState,
): SettingsFormState {
  const jdText = sourceText(context.jd_source);
  const resumeText = sourceText(context.resume_source);
  const jdUpload = sourceUploadState(context.jd_source);
  const resumeUpload = sourceUploadState(context.resume_source);
  return {
    ...current,
    targetRole: context.target_role ?? "",
    companyScope: context.company_scope ?? "",
    timeBudget: context.time_budget ?? "",
    runDepth: context.run_depth || "standard",
    tastePrefer: context.taste?.prefer?.join(", ") ?? "",
    tasteAvoid: context.taste?.avoid?.join(", ") ?? "",
    jdText: jdText || current.jdText,
    resumeText: resumeText || current.resumeText,
    jdUpload: jdUpload ?? current.jdUpload,
    resumeUpload: resumeUpload ?? current.resumeUpload,
    interviewTopic: context.interview?.topic ?? "",
    interviewQuestions: String(context.interview?.questions ?? 5),
    provider: context.llm?.provider ?? current.provider,
    model: context.llm?.model ?? current.model,
    baseUrl: context.llm?.base_url ?? current.baseUrl,
    llmTimeout: context.llm?.timeout ? String(context.llm.timeout) : current.llmTimeout,
    redactPii: context.privacy?.redact_pii ?? true,
    persistRawInputs: context.privacy?.persist_raw_inputs ?? false,
  };
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiClientError) return error.message;
  if (error instanceof Error) return error.message;
  return "请求失败。";
}

function privacyPayload(settings: SettingsFormState): PrivacyConfig {
  return {
    redact_pii: settings.redactPii,
    persist_raw_inputs: settings.persistRawInputs,
  };
}

function apiKeySourcePayload(settings: SettingsFormState) {
  const sessionKey = settings.apiKey.trim();
  if (sessionKey) {
    return { kind: "session_secret" as const, value: sessionKey };
  }
  if (hasLocalSecretForProvider(settings)) {
    return { kind: "local_secret_store" as const };
  }
  return { kind: "environment" as const };
}

function textSourceOrNull(text: string) {
  const cleaned = text.trim();
  return cleaned ? { kind: "text" as const, text: cleaned } : null;
}

function sourceFromUploadOrText(upload: UploadedInputState | null, text: string) {
  if (upload) return { kind: "uploaded_file" as const, file_id: upload.fileId };
  return textSourceOrNull(text);
}

function contextSourceFromUploadOrText(
  upload: UploadedInputState | null,
  text: string,
  shouldPersistRawInputs: boolean,
) {
  if (upload) return { kind: "uploaded_file" as const, file_id: upload.fileId };
  return shouldPersistRawInputs ? textSourceOrNull(text) : null;
}

function truncateForConversationContext(value: string): string {
  if (value.length <= MAX_CONVERSATION_FIELD_CHARS) return value;
  return `${value.slice(0, MAX_CONVERSATION_FIELD_CHARS)}...`;
}

function splitInputList(value: string): string[] {
  return value
    .split(/[,，、\n]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function escapeHtml(value: string): string {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function parseQuestionCount(value: string): number {
  const parsed = Number.parseInt(value, 10);
  if (!Number.isFinite(parsed)) return 5;
  return Math.min(Math.max(parsed, 1), 50);
}

function parsePositiveNumber(value: string): number | null {
  const parsed = Number.parseFloat(value);
  if (!Number.isFinite(parsed) || parsed <= 0) return null;
  return parsed;
}
