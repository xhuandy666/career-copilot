import type {
  ApiEnvelope,
  Artifact,
  ArtifactContentData,
  CreateRunRequest,
  FeedbackRequest,
  FeedbackResultData,
  GlobalContext,
  HealthData,
  HistoryExportData,
  HistoryListData,
  LLMConfigRef,
  LLMValidationData,
  LocalSecretListData,
  LocalSecretMutationData,
  MarkdownExportData,
  UploadCleanupData,
  UploadedFileListData,
  UpdateContextRequest,
  UploadedFileRef,
} from "@/lib/types";

const API_BASE_URL = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000").replace(
  /\/$/,
  "",
);
const SESSION_HEADER = "X-Career-Session-Id";
const SESSION_STORAGE_KEY = "career-copilot-session-id";
let memorySessionId: string | null = null;

export class ApiClientError extends Error {
  status: number;
  payload: unknown;
  envelope: ApiEnvelope<unknown> | null;

  constructor(message: string, status: number, payload: unknown) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.payload = payload;
    this.envelope = apiEnvelopeFromPayload(payload);
  }
}

export async function getDefaultContext(): Promise<GlobalContext> {
  return requestJson<GlobalContext>("/api/context/default");
}

export async function getHealth(): Promise<HealthData> {
  return requestJson<HealthData>("/api/health");
}

export async function submitFeedback(payload: FeedbackRequest): Promise<ApiEnvelope<FeedbackResultData>> {
  return requestJson<ApiEnvelope<FeedbackResultData>>("/api/feedback", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function saveDefaultContext(payload: UpdateContextRequest): Promise<GlobalContext> {
  return requestJson<GlobalContext>("/api/context/default", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export async function listLocalSecrets(): Promise<ApiEnvelope<LocalSecretListData>> {
  return requestJson<ApiEnvelope<LocalSecretListData>>("/api/secrets");
}

export async function saveLocalSecret(
  provider: string,
  value: string,
): Promise<ApiEnvelope<LocalSecretMutationData>> {
  return requestJson<ApiEnvelope<LocalSecretMutationData>>(
    `/api/secrets/${encodeURIComponent(provider)}`,
    {
      method: "PUT",
      body: JSON.stringify({ value }),
    },
  );
}

export async function deleteLocalSecret(provider: string): Promise<ApiEnvelope<LocalSecretMutationData>> {
  return requestJson<ApiEnvelope<LocalSecretMutationData>>(
    `/api/secrets/${encodeURIComponent(provider)}`,
    { method: "DELETE" },
  );
}

export async function validateLlm(payload: LLMConfigRef): Promise<ApiEnvelope<LLMValidationData>> {
  return requestJson<ApiEnvelope<LLMValidationData>>("/api/llm/validate", {
    method: "POST",
    body: JSON.stringify({ llm: payload }),
  });
}

export async function createRun<T>(payload: CreateRunRequest): Promise<ApiEnvelope<T>> {
  return requestJson<ApiEnvelope<T>>("/api/runs", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function getRun<T>(runId: string): Promise<ApiEnvelope<T>> {
  return requestJson<ApiEnvelope<T>>(`/api/runs/${encodeURIComponent(runId)}`);
}

export async function listRuns(limit = 10): Promise<ApiEnvelope<HistoryListData>> {
  return requestJson<ApiEnvelope<HistoryListData>>(`/api/runs?limit=${encodeURIComponent(String(limit))}`);
}

export async function exportRuns(): Promise<ApiEnvelope<HistoryExportData>> {
  return requestJson<ApiEnvelope<HistoryExportData>>("/api/runs/export");
}

export async function cancelRun<T>(runId: string): Promise<ApiEnvelope<T>> {
  return requestJson<ApiEnvelope<T>>(`/api/runs/${encodeURIComponent(runId)}/cancel`, {
    method: "POST",
  });
}

export async function rerunRun<T>(runId: string): Promise<ApiEnvelope<T>> {
  return requestJson<ApiEnvelope<T>>(`/api/runs/${encodeURIComponent(runId)}/rerun`, {
    method: "POST",
  });
}

export async function deleteRun(runId: string): Promise<ApiEnvelope<{ deleted: boolean; run_id: string }>> {
  return requestJson<ApiEnvelope<{ deleted: boolean; run_id: string }>>(
    `/api/runs/${encodeURIComponent(runId)}`,
    { method: "DELETE" },
  );
}

export async function uploadFile(file: File): Promise<ApiEnvelope<UploadedFileRef>> {
  return requestJson<ApiEnvelope<UploadedFileRef>>("/api/files", {
    method: "POST",
    headers: {
      "Content-Type": file.type || "application/octet-stream",
      "X-Filename": encodeURIComponent(file.name),
    },
    body: file,
  });
}

export async function listUploadedFiles(): Promise<ApiEnvelope<UploadedFileListData>> {
  return requestJson<ApiEnvelope<UploadedFileListData>>("/api/files");
}

export async function deleteUploadedFile(fileId: string): Promise<ApiEnvelope<{ deleted: boolean; file_id: string }>> {
  return requestJson<ApiEnvelope<{ deleted: boolean; file_id: string }>>(
    `/api/files/${encodeURIComponent(fileId)}`,
    { method: "DELETE" },
  );
}

export async function cleanupUploadedFiles(olderThanHours = 24): Promise<ApiEnvelope<UploadCleanupData>> {
  return requestJson<ApiEnvelope<UploadCleanupData>>(
    `/api/files?older_than_hours=${encodeURIComponent(String(olderThanHours))}`,
    { method: "DELETE" },
  );
}

export async function listArtifacts(runId: string): Promise<ApiEnvelope<{ artifact_count: number }>> {
  return requestJson<ApiEnvelope<{ artifact_count: number }>>(
    `/api/runs/${encodeURIComponent(runId)}/artifacts`,
  );
}

export async function readArtifact(
  runId: string,
  artifact: Artifact,
): Promise<ApiEnvelope<ArtifactContentData>> {
  return requestJson<ApiEnvelope<ArtifactContentData>>(
    `/api/runs/${encodeURIComponent(runId)}/artifacts/${encodeURIComponent(artifact.name)}`,
  );
}

export async function exportMarkdownArtifacts(runId: string): Promise<ApiEnvelope<MarkdownExportData>> {
  return requestJson<ApiEnvelope<MarkdownExportData>>(
    `/api/runs/${encodeURIComponent(runId)}/artifacts/export/markdown`,
  );
}

export async function pollRun<T>(
  initial: ApiEnvelope<T>,
  options: {
    intervalMs?: number;
    timeoutMs?: number;
    onUpdate?: (envelope: ApiEnvelope<T>) => void;
  } = {},
): Promise<ApiEnvelope<T>> {
  const intervalMs = options.intervalMs ?? 1200;
  const timeoutMs = options.timeoutMs ?? 600000;
  const startedAt = Date.now();
  let current = initial;
  while (current.run_id && isPendingRun(current.status)) {
    if (Date.now() - startedAt > timeoutMs) {
      throw new ApiClientError("任务仍在运行，轮询已超时。", 408, current);
    }
    await sleep(intervalMs);
    current = await getRun<T>(current.run_id);
    options.onUpdate?.(current);
  }
  return current;
}

async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
      [SESSION_HEADER]: browserSessionId(),
      ...init.headers,
    },
  });
  const payload = await readPayload(response);
  if (!response.ok) {
    throw new ApiClientError(apiErrorMessage(payload, response.statusText), response.status, payload);
  }
  return payload as T;
}

async function readPayload(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return text;
  }
}

function apiErrorMessage(payload: unknown, fallback: string): string {
  const envelope = apiEnvelopeFromPayload(payload);
  if (envelope?.error) {
    return envelope.error.safe_to_show
      ? envelope.error.message
      : "请求失败。后端返回了不可直接展示的错误详情。";
  }
  if (payload && typeof payload === "object" && "detail" in payload) {
    const detail = (payload as { detail?: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return "请求字段不符合 API contract。";
  }
  return fallback || "API request failed.";
}

function apiEnvelopeFromPayload(payload: unknown): ApiEnvelope<unknown> | null {
  if (!payload || typeof payload !== "object") return null;
  const candidate = payload as Partial<ApiEnvelope<unknown>>;
  if (
    typeof candidate.request_id === "string" &&
    typeof candidate.status === "string" &&
    "error" in candidate &&
    "artifacts" in candidate
  ) {
    return candidate as ApiEnvelope<unknown>;
  }
  return null;
}

function isPendingRun(status: string): boolean {
  return status === "queued" || status === "running" || status === "cancelling";
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => globalThis.setTimeout(resolve, ms));
}

export function browserSessionId(): string {
  if (memorySessionId) return memorySessionId;
  const storage = safeLocalStorage();
  const existing = storage?.getItem(SESSION_STORAGE_KEY);
  if (existing && isValidSessionId(existing)) {
    memorySessionId = existing;
    return existing;
  }
  const generated = `ccs_${randomSessionToken()}`;
  memorySessionId = generated;
  try {
    storage?.setItem(SESSION_STORAGE_KEY, generated);
  } catch {
    // Private browsing or restricted storage can reject writes; in-memory
    // isolation still protects this tab for the current page lifetime.
  }
  return generated;
}

function safeLocalStorage(): Storage | null {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
}

function randomSessionToken(): string {
  const crypto = globalThis.crypto;
  if (crypto?.getRandomValues) {
    const bytes = new Uint8Array(24);
    crypto.getRandomValues(bytes);
    return Array.from(bytes, (byte) => byte.toString(36).padStart(2, "0")).join("");
  }
  return `${Date.now().toString(36)}${Math.random().toString(36).slice(2).padEnd(24, "0")}`;
}

function isValidSessionId(value: string): boolean {
  return /^ccs_[A-Za-z0-9_-]{24,96}$/.test(value);
}

export function resetBrowserSessionForTests(): void {
  memorySessionId = null;
}
