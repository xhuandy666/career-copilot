"use client";

import {
  Archive,
  Brain,
  CaretDown,
  CheckCircle,
  ClipboardText,
  ClockCounterClockwise,
  DownloadSimple,
  FileText,
  GearSix,
  GitBranch,
  House,
  LockKey,
  PaperPlaneTilt,
  ChatCircleText,
  ShieldCheck,
  Sparkle,
  WarningCircle,
  X,
} from "@phosphor-icons/react";
import { type CSSProperties, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import {
  interviewEnvelope,
  profileEnvelope,
  projectEnvelope,
} from "@/lib/mock-data";
import {
  cancelRun,
  cleanupUploadedFiles,
  createRun,
  deleteLocalSecret,
  deleteRun,
  deleteUploadedFile,
  exportMarkdownArtifacts,
  exportRuns,
  getDefaultContext,
  getHealth,
  listLocalSecrets,
  listUploadedFiles,
  listRuns,
  listArtifacts,
  pollRun,
  readArtifact,
  rerunRun,
  saveDefaultContext,
  saveLocalSecret,
  submitFeedback,
  uploadFile,
  validateLlm,
} from "@/lib/api-client";
import type {
  ApiEnvelope,
  Artifact,
  ArtifactContentData,
  CreateRunRequest,
  ErrorEnvelope,
  GlobalContext,
  HistoryRun,
  InterviewReportData,
  ModuleKey,
  ProfileReportData,
  ProjectReportData,
  RunStatus,
  UploadedFileSummary,
  WorkflowStatus,
  WorkflowStep,
} from "@/lib/types";
import {
  buildProjectDisplayCards,
  buildRunRequest,
  buildInterviewFollowUpRequest,
  clientFailedEnvelope,
  conversationContextFromTurns,
  errorMessage,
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
  settingsProviderLabel,
  settingsToContextPayload,
  uploadedFileMetaText,
  uploadedFileToInputState,
  uploadedFileUsageLabels,
  uploadStatusText,
  workflowProgress,
  type FeedbackFormState,
  type ModuleRunKey,
  type ProjectDisplayCard,
  type ProfileMode,
  type SettingsFormState,
  type TaskRunState,
  type ConversationTurn,
  type UploadedInputState,
  type UploadState,
} from "@/lib/workbench-logic";
import {
  Field,
  Panel,
  PrimaryButton,
  SectionHeader,
  SecondaryButton,
  StatusBadge,
  TextArea,
  TextInput,
} from "@/components/ui";

type InterviewMode = "knowledge" | "mock";
type DemoModule = "project" | "profile" | "interview";
type ModuleRunEnvelope =
  | ApiEnvelope<ProjectReportData>
  | ApiEnvelope<ProfileReportData>
  | ApiEnvelope<InterviewReportData>;
type RunEnvelopeState = Partial<Record<ModuleRunKey, ModuleRunEnvelope>>;
type FollowUpMessage = {
  id: string;
  mode: InterviewMode;
  conversationId: string;
  question: string;
  status: TaskRunState;
  envelope: ApiEnvelope<InterviewReportData> | null;
  error: string | null;
  createdAt: string;
};
type InterviewConversation = {
  id: string;
  mode: InterviewMode;
  title: string;
  createdAt: string;
};
type SettingsSaveState = "idle" | "loading" | "saving" | "saved" | "failed";
type HistoryLoadState = "idle" | "loading" | "failed";
type HistoryActionState = {
  busyRunId: string | null;
  message: string | null;
  error: string | null;
};
type FeedbackDialogState = "idle" | "sending" | "sent" | "failed";
type RerunConfirmation = {
  run: HistoryRun;
  confirmedFreshInputs: boolean;
  confirmedProvider: boolean;
  confirmedPrivacy: boolean;
};
type UploadField = "jd" | "resume";
type CleanupState = "idle" | "running" | "succeeded" | "failed";
type UploadListState = "idle" | "loading" | "failed";
type SecretActionState = {
  state: "idle" | "loading" | "saving" | "deleting" | "failed";
  message: string | null;
  error: string | null;
};
type LLMValidationState = {
  state: "idle" | "validating" | "succeeded" | "failed";
  message: string | null;
  error: string | null;
};
type ArtifactBrowserState = {
  selectedName: string | null;
  loading: boolean;
  error: string | null;
  content: ArtifactContentData | null;
  copied: boolean;
  exporting: "idle" | "markdown" | "notion" | "pdf";
};
type EvidenceStrength = "strong" | "medium" | "weak";
type ProjectDecision = "recommend" | "backup" | "reject";
const evidenceStrengthLabel: Record<EvidenceStrength, string> = {
  strong: "证据强",
  medium: "证据中等",
  weak: "证据弱",
};

const projectDecisionLabel: Record<ProjectDecision, string> = {
  recommend: "推荐",
  backup: "备选",
  reject: "不推荐",
};

const projectDecisionClass: Record<ProjectDecision, string> = {
  recommend: "border-[oklch(0.74_0.08_155)] bg-[oklch(0.96_0.025_155)] text-[oklch(0.3_0.08_155)]",
  backup: "border-[oklch(0.76_0.11_70)] bg-[oklch(0.96_0.04_70)] text-[oklch(0.38_0.09_70)]",
  reject: "border-[oklch(0.75_0.12_28)] bg-[oklch(0.96_0.03_28)] text-[oklch(0.36_0.13_28)]",
};
const primaryProjectBadgeClass =
  "border-[oklch(0.74_0.08_155)] bg-[oklch(0.96_0.025_155)] text-[oklch(0.3_0.08_155)]";
const backupProjectBadgeClass =
  "border-[oklch(0.76_0.11_70)] bg-[oklch(0.96_0.04_70)] text-[oklch(0.38_0.09_70)]";

const fallbackProviderOptions = [
  "anthropic",
  "custom_openai_compatible",
  "deepseek",
  "kimi",
  "lmstudio",
  "ollama",
  "openai",
  "openrouter",
  "qwen",
];
type MenuPosition = {
  left: number;
  top: number;
  transform: string;
};

type NavItem = {
  key: ModuleKey;
  label: string;
  icon: typeof House;
  children?: Array<{
    label: string;
    description: string;
    icon: typeof House;
    profileMode?: ProfileMode;
    interviewMode?: InterviewMode;
  }>;
};

const navItems: NavItem[] = [
  { key: "dashboard", label: "首页", icon: House },
  { key: "project", label: "项目研究", icon: GitBranch },
  {
    key: "profile",
    label: "求职画像",
    icon: FileText,
    children: [
      {
        label: "诊断计划",
        description: "完成求职准备诊断，并生成 7/14/30 天行动计划。",
        icon: ClipboardText,
        profileMode: "readiness",
      },
      {
        label: "经历改写",
        description: "改写项目经历，输出可粘贴 bullet 和真实性确认清单。",
        icon: FileText,
        profileMode: "rewrite",
      },
      {
        label: "已有项目分析",
        description: "分析简历内项目主推顺序、证据缺口、补强路线和面试讲法。",
        icon: Archive,
        profileMode: "projects",
      },
    ],
  },
  {
    key: "interview",
    label: "面试准备",
    icon: Brain,
    children: [
      {
        label: "知识点问答",
        description: "围绕知识点、JD 或 topic 做详细讲解，并支持继续追问。",
        icon: Brain,
        interviewMode: "knowledge",
      },
      {
        label: "模拟面试",
        description: "读取设置中的简历和目标岗位，站在面试官角度生成追问。",
        icon: ClipboardText,
        interviewMode: "mock",
      },
    ],
  },
  { key: "history", label: "最近运行", icon: ClockCounterClockwise },
  { key: "settings", label: "设置", icon: GearSix },
];

const toolMeta: Record<ModuleKey, { title: string; description: string; cta: string; helper: string }> = {
  dashboard: {
    title: "Career Copilot 求职工作台",
    description: "把 JD、简历、项目经历和面试准备统一到一个证据优先的求职工具台。",
    cta: "选择一个求职工具",
    helper: "先在设置中准备材料，再选择项目研究、求职画像或面试准备。",
  },
  project: {
    title: "项目研究",
    description: "帮您找到最适合的项目。",
    cta: "打开设置",
    helper: "JD、简历、目标岗位、项目偏好和时间预算统一从设置读取。",
  },
  profile: {
    title: "求职画像工作台",
    description: "帮您分析简历、改写经历、生成行动计划和面试讲法。",
    cta: "打开设置",
    helper: "简历和目标岗位在设置统一配置。",
  },
  interview: {
    title: "面试准备",
    description: "帮您讲懂知识点、模拟面试追问和生成面试讲法。",
    cta: "打开设置",
    helper: "知识点问答负责讲懂概念，模拟面试负责基于简历生成面试官追问。",
  },
  history: {
    title: "最近运行",
    description: "查看当前浏览器匿名会话里的最近运行状态和 artifact 索引。",
    cta: "查看最近运行",
    helper: "线上 demo 不提供账号历史或跨设备同步；记录会按 TTL 自动清理。",
  },
  settings: {
    title: "设置",
    description: "集中配置材料、目标、模型和隐私默认值。",
    cta: "检查配置",
    helper: "API key 保存后不明文回显，简历和 JD 默认按敏感数据处理。",
  },
};

function getProfileRunKey(mode: ProfileMode): ModuleRunKey {
  if (mode === "readiness") return "profileReadiness";
  if (mode === "projects") return "profileProjects";
  return "profileRewrite";
}

function getInterviewRunKey(mode: InterviewMode): ModuleRunKey {
  return mode === "knowledge" ? "interviewKnowledge" : "interviewMock";
}

function getActiveRunState(
  active: ModuleKey,
  profileMode: ProfileMode,
  interviewMode: InterviewMode,
  runStates: Record<ModuleRunKey, TaskRunState>,
): TaskRunState {
  if (active === "project") return runStates.project;
  if (active === "profile") return runStates[getProfileRunKey(profileMode)];
  if (active === "interview") return runStates[getInterviewRunKey(interviewMode)];
  return "idle";
}

function statusForRunState(runState: TaskRunState): RunStatus | WorkflowStatus {
  if (runState === "running") return "running";
  if (runState === "cancelling") return "cancelling";
  if (runState === "succeeded") return "succeeded";
  if (runState === "needs_input") return "needs_input";
  if (runState === "failed") return "failed";
  if (runState === "cancelled") return "cancelled";
  if (runState === "queued") return "queued";
  return "pending";
}

function activeRunDetail(runState: TaskRunState): string {
  if (runState === "queued") return "任务已进入队列，正在等待空闲执行位。";
  if (runState === "running") return "任务正在执行，结果会在完成后自动刷新。";
  if (runState === "cancelling") return "正在提交取消请求，后端会释放当前执行位。";
  return "";
}

function createInitialInterviewConversations(): Record<InterviewMode, InterviewConversation[]> {
  return {
    knowledge: [
      {
        id: "knowledge-current",
        mode: "knowledge",
        title: "知识点问答",
        createdAt: new Date(0).toISOString(),
      },
    ],
    mock: [
      {
        id: "mock-current",
        mode: "mock",
        title: "模拟面试",
        createdAt: new Date(0).toISOString(),
      },
    ],
  };
}

function createInterviewConversation(mode: InterviewMode, count: number): InterviewConversation {
  const createdAt = new Date().toISOString();
  return {
    id: `${mode}-${Date.now()}-${count}`,
    mode,
    title: mode === "mock" ? `模拟面试对话 ${count + 1}` : `知识点问答 ${count + 1}`,
    createdAt,
  };
}

function interviewPromptForContext(mode: InterviewMode, data: InterviewReportData): string {
  if (mode === "mock") return "请根据我的简历模拟面试";
  return knowledgePromptFromData(data);
}

function interviewAnswerForContext(mode: InterviewMode, data: InterviewReportData): string {
  if (mode === "mock") return mockInterviewAnswerText(data);
  return knowledgeAnswerText(data);
}

function knowledgeAnswerText(data: InterviewReportData): string {
  const sections = (data.concept_sections ?? []).map((section) =>
    [
      section.title,
      section.summary,
      ...(section.details ?? []),
      ...(section.engineering_notes ?? []),
    ]
      .filter(Boolean)
      .join("\n"),
  );
  const markdown = data.concept_explainer_markdown?.trim();
  return [...sections, markdown].filter(Boolean).join("\n\n");
}

function mockInterviewAnswerText(data: InterviewReportData): string {
  const questions = data.questions.map((question, index) =>
    [
      `第 ${index + 1} 题：${question.question}`,
      `面试官想看：${question.assessment}`,
      `参考回答：${question.answer}`,
      `下一轮追问：${question.follow_up}`,
      `常见坑：${question.pitfall}`,
    ].join("\n"),
  );
  const checklist = data.answer_checklist?.length
    ? [`回答检查清单：${data.answer_checklist.join("；")}`]
    : [];
  return [...questions, ...checklist].filter(Boolean).join("\n\n");
}

const defaultSettingsForm: SettingsFormState = {
  targetRole: "",
  companyScope: "",
  timeBudget: "",
  runDepth: "standard",
  tastePrefer: "",
  tasteAvoid: "",
  jdText: "",
  resumeText: "",
  jdUpload: null,
  resumeUpload: null,
  interviewTopic: "",
  interviewQuestions: "5",
  provider: "",
  model: "",
  baseUrl: "",
  llmTimeout: "180",
  apiKey: "",
  localSecretProviders: [],
  redactPii: true,
  persistRawInputs: false,
  requireRerunConfirmation: true,
};

const defaultFeedbackForm: FeedbackFormState = {
  category: "suggestion",
  message: "",
  contact: "",
};

function settingsFromContext(context: GlobalContext, current: SettingsFormState): SettingsFormState {
  return mergeSettingsFromContext(context, current);
}

function pendingEnvelope(request: CreateRunRequest): ModuleRunEnvelope {
  return {
    request_id: "req_frontend_pending",
    run_id: null,
    status: "queued",
    module: request.module,
    mode: request.mode ?? null,
    data: null,
    workflow_steps: [],
    artifacts: [],
    error: null,
    meta: {
      provider: request.llm?.provider ?? null,
      model: request.llm?.model ?? null,
      raw_inputs_saved: request.privacy?.persist_raw_inputs ?? false,
    },
  };
}

function emptyInterviewEnvelope(mode: InterviewMode): ApiEnvelope<InterviewReportData> {
  return {
    request_id: "req_frontend_empty_interview",
    run_id: null,
    status: "needs_input",
    module: "interview",
    mode: mode === "mock" ? "mock_interview" : "knowledge_qa",
    data: null,
    workflow_steps: [],
    artifacts: [],
    error: null,
  };
}

export function Workbench() {
  const [active, setActive] = useState<ModuleKey>("dashboard");
  const [profileMode, setProfileMode] = useState<ProfileMode>("readiness");
  const [interviewMode, setInterviewMode] = useState<InterviewMode>("knowledge");
  const [demoModule, setDemoModule] = useState<DemoModule | null>(null);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [feedbackForm, setFeedbackForm] = useState<FeedbackFormState>(defaultFeedbackForm);
  const [feedbackState, setFeedbackState] = useState<FeedbackDialogState>("idle");
  const [feedbackError, setFeedbackError] = useState<string | null>(null);
  const [settings, setSettings] = useState<SettingsFormState>(defaultSettingsForm);
  const [settingsSaveState, setSettingsSaveState] = useState<SettingsSaveState>("loading");
  const [settingsError, setSettingsError] = useState<string | null>(null);
  const [uploadStates, setUploadStates] = useState<Record<UploadField, UploadState>>({
    jd: "idle",
    resume: "idle",
  });
  const [uploadErrors, setUploadErrors] = useState<Record<UploadField, string | null>>({
    jd: null,
    resume: null,
  });
  const [cleanupState, setCleanupState] = useState<CleanupState>("idle");
  const [cleanupOlderThanHours, setCleanupOlderThanHours] = useState("24");
  const [cleanupMessage, setCleanupMessage] = useState<string | null>(null);
  const [cleanupError, setCleanupError] = useState<string | null>(null);
  const [uploadListState, setUploadListState] = useState<UploadListState>("idle");
  const [uploadListError, setUploadListError] = useState<string | null>(null);
  const [secretAction, setSecretAction] = useState<SecretActionState>({
    state: "idle",
    message: null,
    error: null,
  });
  const [llmValidation, setLlmValidation] = useState<LLMValidationState>({
    state: "idle",
    message: null,
    error: null,
  });
  const [uploadedFiles, setUploadedFiles] = useState<UploadedFileSummary[]>([]);
  const [historyLoadState, setHistoryLoadState] = useState<HistoryLoadState>("idle");
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [historyRuns, setHistoryRuns] = useState<HistoryRun[]>([]);
  const [historyAction, setHistoryAction] = useState<HistoryActionState>({
    busyRunId: null,
    message: null,
    error: null,
  });
  const [rerunConfirmation, setRerunConfirmation] = useState<RerunConfirmation | null>(null);
  const [profileExperienceText, setProfileExperienceText] = useState("");
  const [interviewFollowUps, setInterviewFollowUps] = useState<FollowUpMessage[]>([]);
  const [interviewConversations, setInterviewConversations] =
    useState<Record<InterviewMode, InterviewConversation[]>>(createInitialInterviewConversations);
  const [activeInterviewConversationIds, setActiveInterviewConversationIds] = useState<
    Record<InterviewMode, string>
  >({
    knowledge: "knowledge-current",
    mock: "mock-current",
  });
  const [interviewRunConversationIds, setInterviewRunConversationIds] = useState<
    Record<InterviewMode, string>
  >({
    knowledge: "knowledge-current",
    mock: "mock-current",
  });
  const [interviewConversationEnvelopes, setInterviewConversationEnvelopes] = useState<
    Record<string, ApiEnvelope<InterviewReportData>>
  >({});
  const [runStates, setRunStates] = useState<Record<ModuleRunKey, TaskRunState>>({
    project: "idle",
    profileReadiness: "idle",
    profileRewrite: "idle",
    profileProjects: "idle",
    interviewKnowledge: "idle",
    interviewMock: "idle",
  });
  const [runEnvelopes, setRunEnvelopes] = useState<RunEnvelopeState>({});
  const cancelRequestedRunIdsRef = useRef(new Set<string>());
  const [providerOptions, setProviderOptions] = useState(fallbackProviderOptions);

  const activeRunState = getActiveRunState(active, profileMode, interviewMode, runStates);
  const apiKeyStatus = settingsApiKeyStatus(settings);
  const activeReport = useMemo(() => {
    if (active === "project") return runEnvelopes.project ?? projectEnvelope;
    if (active === "profile") {
      return runEnvelopes[getProfileRunKey(profileMode)] ?? profileEnvelope;
    }
    if (active === "interview") {
      return runEnvelopes[getInterviewRunKey(interviewMode)] ?? interviewEnvelope;
    }
    return projectEnvelope;
  }, [active, interviewMode, profileMode, runEnvelopes]);
  const activeInterviewConversationId = activeInterviewConversationIds[interviewMode];
  const activeInterviewRunKey = getInterviewRunKey(interviewMode);
  const liveInterviewEnvelope =
    (runEnvelopes[activeInterviewRunKey] as ApiEnvelope<InterviewReportData> | undefined) ??
    interviewEnvelope;
  const storedInterviewEnvelope = interviewConversationEnvelopes[activeInterviewConversationId];
  const isLiveInterviewConversation =
    interviewRunConversationIds[interviewMode] === activeInterviewConversationId;
  const interviewEnvelopeForView =
    storedInterviewEnvelope ??
    (isLiveInterviewConversation ? liveInterviewEnvelope : emptyInterviewEnvelope(interviewMode));
  const interviewRunStateForView = isLiveInterviewConversation
    ? runStates[activeInterviewRunKey]
    : storedInterviewEnvelope
      ? "succeeded"
      : "idle";

  useEffect(() => {
    let alive = true;
    setSettingsSaveState("loading");
    getDefaultContext()
      .then((context) => {
        if (!alive) return;
        setSettings((current) => settingsFromContext(context, current));
        setSettingsSaveState("idle");
        setSettingsError(null);
      })
      .catch((error: unknown) => {
        if (!alive) return;
        setSettingsSaveState("failed");
        setSettingsError(errorMessage(error));
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    (["knowledge", "mock"] as const).forEach((mode) => {
      const runKey = getInterviewRunKey(mode);
      const conversationId = interviewRunConversationIds[mode];
      const envelope = runEnvelopes[runKey] as ApiEnvelope<InterviewReportData> | undefined;
      if (envelope?.status !== "succeeded" || !envelope.data) return;
      setInterviewConversationEnvelopes((current) => {
        const existing = current[conversationId];
        if (existing?.request_id === envelope.request_id && existing?.run_id === envelope.run_id) {
          return current;
        }
        return { ...current, [conversationId]: envelope };
      });
    });
  }, [interviewRunConversationIds, runEnvelopes]);

  useEffect(() => {
    let alive = true;
    getHealth()
      .then((health) => {
        if (!alive || !Array.isArray(health.llm_providers) || health.llm_providers.length === 0) {
          return;
        }
        setProviderOptions(health.llm_providers);
      })
      .catch(() => {
        if (alive) setProviderOptions(fallbackProviderOptions);
      });
    return () => {
      alive = false;
    };
  }, []);

  const handleSaveSettings = async () => {
    setSettingsSaveState("saving");
    setSettingsError(null);
    try {
      const saved = await saveDefaultContext(settingsToContextPayload(settings));
      setSettings((current) => settingsFromContext(saved, current));
      setSettingsSaveState("saved");
    } catch (error) {
      setSettingsSaveState("failed");
      setSettingsError(errorMessage(error));
    }
  };

  const refreshUploadedFiles = async () => {
    setUploadListState("loading");
    setUploadListError(null);
    try {
      const envelope = await listUploadedFiles();
      setUploadedFiles(envelope.data?.files ?? []);
      setUploadListState("idle");
    } catch (error) {
      setUploadListState("failed");
      setUploadListError(errorMessage(error));
    }
  };

  const refreshLocalSecrets = async () => {
    setSecretAction((current) => ({ ...current, state: "loading", error: null }));
    try {
      const envelope = await listLocalSecrets();
      const providers = (envelope.data?.secrets ?? [])
        .filter((secret) => secret.has_secret)
        .map((secret) => secret.provider);
      setSettings((current) => ({ ...current, localSecretProviders: providers }));
      setSecretAction((current) => ({ ...current, state: "idle", error: null }));
    } catch (error) {
      setSecretAction({ state: "failed", message: null, error: errorMessage(error) });
    }
  };

  const handleSaveLocalSecret = async () => {
    const provider = settings.provider.trim();
    const apiKey = settings.apiKey.trim();
    if (!provider || !apiKey) {
      setSecretAction({
        state: "failed",
        message: null,
        error: "请先选择 provider 并填写本次会话 API key。",
      });
      return;
    }
    setSecretAction({ state: "saving", message: null, error: null });
    try {
      await saveLocalSecret(provider, apiKey);
      setSettings((current) => ({
        ...current,
        apiKey: "",
        localSecretProviders: Array.from(new Set([...current.localSecretProviders, provider])),
      }));
      setSecretAction({
        state: "idle",
        message: `已保存 ${provider} 的本地 key；明文不会在 API 响应或设置上下文中回显。`,
        error: null,
      });
    } catch (error) {
      setSecretAction({ state: "failed", message: null, error: errorMessage(error) });
    }
  };

  const handleDeleteLocalSecret = async () => {
    const provider = settings.provider.trim();
    if (!provider) {
      setSecretAction({ state: "failed", message: null, error: "请先选择 provider。" });
      return;
    }
    setSecretAction({ state: "deleting", message: null, error: null });
    try {
      await deleteLocalSecret(provider);
      setSettings((current) => ({
        ...current,
        localSecretProviders: current.localSecretProviders.filter((item) => item !== provider),
      }));
      setSecretAction({ state: "idle", message: `已清除 ${provider} 的本地 key。`, error: null });
    } catch (error) {
      setSecretAction({ state: "failed", message: null, error: errorMessage(error) });
    }
  };

  const handleValidateLlm = async () => {
    setLlmValidation({ state: "validating", message: null, error: null });
    try {
      const envelope = await validateLlm(llmValidationPayload(settings));
      const data = envelope.data;
      setLlmValidation({
        state: "succeeded",
        message: data
          ? `${data.provider}${data.model ? ` / ${data.model}` : ""} 已通过最小输入输出验证。`
          : "当前模型配置已通过最小输入输出验证。",
        error: null,
      });
    } catch (error) {
      setLlmValidation({ state: "failed", message: null, error: errorMessage(error) });
    }
  };

  const handleUploadFile = async (field: UploadField, file: File | null) => {
    if (!file) return;
    setUploadStates((current) => ({ ...current, [field]: "uploading" }));
    setUploadErrors((current) => ({ ...current, [field]: null }));
    try {
      const envelope = await uploadFile(file);
      const uploaded = envelope.data;
      if (!uploaded) throw new Error("上传接口没有返回 file_id。");
      setSettings((current) => ({
        ...current,
        [field === "jd" ? "jdUpload" : "resumeUpload"]: {
          fileId: uploaded.file_id,
          filename: uploaded.filename,
          sizeBytes: uploaded.size_bytes,
        },
      }));
      await refreshUploadedFiles();
      setUploadStates((current) => ({ ...current, [field]: "uploaded" }));
    } catch (error) {
      setUploadStates((current) => ({ ...current, [field]: "failed" }));
      setUploadErrors((current) => ({ ...current, [field]: errorMessage(error) }));
    }
  };

  const handleRemoveUpload = async (field: UploadField) => {
    const upload = field === "jd" ? settings.jdUpload : settings.resumeUpload;
    if (!upload) return;
    setUploadStates((current) => ({ ...current, [field]: "uploading" }));
    setUploadErrors((current) => ({ ...current, [field]: null }));
    try {
      await deleteUploadedFile(upload.fileId);
      setSettings((current) => ({
        ...current,
        [field === "jd" ? "jdUpload" : "resumeUpload"]: null,
      }));
      await refreshUploadedFiles();
      setUploadStates((current) => ({ ...current, [field]: "removed" }));
    } catch (error) {
      setUploadStates((current) => ({ ...current, [field]: "failed" }));
      setUploadErrors((current) => ({ ...current, [field]: errorMessage(error) }));
    }
  };

  const handleCleanupUploads = async () => {
    setCleanupState("running");
    setCleanupMessage(null);
    setCleanupError(null);
    try {
      const olderThanHours = Number.parseFloat(cleanupOlderThanHours);
      const cleanupHours = Number.isFinite(olderThanHours) && olderThanHours > 0 ? olderThanHours : 24;
      const envelope = await cleanupUploadedFiles(cleanupHours);
      const deletedCount = envelope.data?.deleted_count ?? 0;
      await refreshUploadedFiles();
      setCleanupState("succeeded");
      setCleanupMessage(`已清理 ${deletedCount} 个 ${cleanupHours} 小时前的本地上传文件。`);
    } catch (error) {
      setCleanupState("failed");
      setCleanupError(errorMessage(error));
    }
  };

  const handleDeleteUploadedFile = async (fileId: string) => {
    const wasJdUpload = settings.jdUpload?.fileId === fileId;
    const wasResumeUpload = settings.resumeUpload?.fileId === fileId;
    setUploadListState("loading");
    setUploadListError(null);
    try {
      await deleteUploadedFile(fileId);
      setUploadedFiles((current) => current.filter((file) => file.file_id !== fileId));
      setSettings((current) => ({
        ...current,
        jdUpload: current.jdUpload?.fileId === fileId ? null : current.jdUpload,
        resumeUpload: current.resumeUpload?.fileId === fileId ? null : current.resumeUpload,
      }));
      setUploadStates((current) => ({
        jd: wasJdUpload ? "removed" : current.jd,
        resume: wasResumeUpload ? "removed" : current.resume,
      }));
      setUploadListState("idle");
    } catch (error) {
      setUploadListState("failed");
      setUploadListError(errorMessage(error));
    }
  };

  const refreshHistory = async () => {
    setHistoryLoadState("loading");
    setHistoryError(null);
    const envelope = await listRuns(10);
    setHistoryRuns(envelope.data?.runs ?? []);
    setHistoryLoadState("idle");
  };

  const handleRun = async (key: ModuleRunKey) => {
    const request = buildRunRequest(key, settings, profileExperienceText);
    setRunStates((current) => ({ ...current, [key]: "queued" }));
    setRunEnvelopes((current) => ({ ...current, [key]: pendingEnvelope(request) }));
    try {
      const createdEnvelope = await createRun<ProjectReportData | ProfileReportData | InterviewReportData>(request);
      const normalizeRunEnvelope = (
        envelope: ApiEnvelope<ProjectReportData | ProfileReportData | InterviewReportData>,
      ) => {
        if (!envelope.run_id || !cancelRequestedRunIdsRef.current.has(envelope.run_id)) {
          return envelope;
        }
        if (!isActiveRunStatus(envelope.status)) {
          cancelRequestedRunIdsRef.current.delete(envelope.run_id);
          return envelope;
        }
        return optimisticCancellingEnvelope(envelope);
      };
      const normalizedCreatedEnvelope = normalizeRunEnvelope(createdEnvelope);
      setRunEnvelopes((current) => ({ ...current, [key]: normalizedCreatedEnvelope }));
      setRunStates((current) => ({ ...current, [key]: normalizedCreatedEnvelope.status }));
      const envelope = await pollRun(createdEnvelope, {
        onUpdate: (updatedEnvelope) => {
          const normalizedEnvelope = normalizeRunEnvelope(updatedEnvelope);
          setRunEnvelopes((current) => ({ ...current, [key]: normalizedEnvelope }));
          setRunStates((current) => ({ ...current, [key]: normalizedEnvelope.status }));
        },
      });
      const normalizedEnvelope = normalizeRunEnvelope(envelope);
      setRunEnvelopes((current) => ({ ...current, [key]: normalizedEnvelope }));
      setRunStates((current) => ({ ...current, [key]: normalizedEnvelope.status }));
    } catch (error) {
      const failedEnvelope = clientFailedEnvelope(request, error);
      setRunEnvelopes((current) => ({ ...current, [key]: failedEnvelope }));
      setRunStates((current) => ({ ...current, [key]: failedEnvelope.status }));
    }
  };

  const handleInterviewFollowUp = async (question: string) => {
    const conversationId = activeInterviewConversationId;
    const mode = interviewMode;
    const runKey: "interviewKnowledge" | "interviewMock" =
      mode === "knowledge" ? "interviewKnowledge" : "interviewMock";
    const messageId = `${mode}-${Date.now()}-${interviewFollowUps.length}`;
    setInterviewFollowUps((current) => [
      ...current,
      {
        id: messageId,
        mode,
        conversationId,
        question,
        status: "queued",
        envelope: null,
        error: null,
        createdAt: new Date().toISOString(),
      },
    ]);
    const previousFollowUps = interviewFollowUps.filter(
      (item) =>
        item.mode === mode &&
        item.conversationId === conversationId &&
        item.envelope?.status === "succeeded" &&
        item.envelope.data,
    );
    const turns: ConversationTurn[] = [];
    if (interviewEnvelopeForView.status === "succeeded" && interviewEnvelopeForView.data) {
      turns.push({
        user: interviewPromptForContext(mode, interviewEnvelopeForView.data),
        assistant: interviewAnswerForContext(mode, interviewEnvelopeForView.data),
      });
    }
    previousFollowUps.forEach((item) => {
      if (!item.envelope?.data) return;
      turns.push({
        user: item.question,
        assistant: interviewAnswerForContext(mode, item.envelope.data),
      });
    });
    const conversationContext = conversationContextFromTurns(turns);
    const request = buildInterviewFollowUpRequest(runKey, settings, question, conversationContext);
    try {
      const createdEnvelope = await createRun<InterviewReportData>(request);
      setInterviewFollowUps((current) =>
        current.map((item) =>
          item.id === messageId ? { ...item, status: createdEnvelope.status, envelope: createdEnvelope } : item,
        ),
      );
      const envelope = await pollRun(createdEnvelope, {
        intervalMs: 1000,
        onUpdate: (updatedEnvelope) => {
          setInterviewFollowUps((current) =>
            current.map((item) =>
              item.id === messageId
                ? { ...item, status: updatedEnvelope.status, envelope: updatedEnvelope }
                : item,
            ),
          );
        },
      });
      setInterviewFollowUps((current) =>
        current.map((item) =>
          item.id === messageId
            ? { ...item, status: envelope.status, envelope, error: envelope.error?.message ?? null }
            : item,
        ),
      );
    } catch (error) {
      const failedEnvelope = clientFailedEnvelope(request, error) as ApiEnvelope<InterviewReportData>;
      setInterviewFollowUps((current) =>
        current.map((item) =>
          item.id === messageId
            ? { ...item, status: failedEnvelope.status, envelope: failedEnvelope, error: errorMessage(error) }
            : item,
        ),
      );
    }
  };

  const handleCancelActiveRun = async (key: ModuleRunKey) => {
    const current = runEnvelopes[key];
    if (!current?.run_id) return;
    cancelRequestedRunIdsRef.current.add(current.run_id);
    const optimisticEnvelope = optimisticCancellingEnvelope(current);
    setRunEnvelopes((state) => ({ ...state, [key]: optimisticEnvelope }));
    setRunStates((state) => ({ ...state, [key]: optimisticEnvelope.status }));
    setHistoryAction({
      busyRunId: current.run_id,
      message: `正在请求取消 ${current.run_id}。`,
      error: null,
    });
    try {
      const envelope = await cancelRun<ProjectReportData | ProfileReportData | InterviewReportData>(
        current.run_id,
      );
      setRunEnvelopes((state) => ({ ...state, [key]: envelope }));
      setRunStates((state) => ({ ...state, [key]: envelope.status }));
      setHistoryAction({
        busyRunId: null,
        message: `已取消 ${current.run_id}，可以重新运行或提交后续任务。`,
        error: null,
      });
    } catch (error) {
      cancelRequestedRunIdsRef.current.delete(current.run_id);
      setRunEnvelopes((state) => ({ ...state, [key]: current }));
      setRunStates((state) => ({ ...state, [key]: current.status }));
      setHistoryAction({
        busyRunId: null,
        message: null,
        error: errorMessage(error),
      });
    }
  };

  const handleHistoryDelete = async (runId: string) => {
    setHistoryAction({ busyRunId: runId, message: null, error: null });
    try {
      await deleteRun(runId);
      await refreshHistory();
      setHistoryAction({ busyRunId: null, message: `已删除 ${runId}。`, error: null });
    } catch (error) {
      setHistoryAction({ busyRunId: null, message: null, error: errorMessage(error) });
    }
  };

  const handleHistoryCancel = async (runId: string) => {
    setHistoryAction({ busyRunId: runId, message: null, error: null });
    try {
      await cancelRun(runId);
      await refreshHistory();
      setHistoryAction({ busyRunId: null, message: `已请求取消 ${runId}。`, error: null });
    } catch (error) {
      setHistoryAction({ busyRunId: null, message: null, error: errorMessage(error) });
    }
  };

  const handleHistoryRerun = async (runId: string) => {
    setHistoryAction({ busyRunId: runId, message: null, error: null });
    try {
      const envelope = await rerunRun<ProjectReportData | ProfileReportData | InterviewReportData>(runId);
      await refreshHistory();
      setRerunConfirmation(null);
      setHistoryAction({
        busyRunId: null,
        message: `已创建重新运行任务：${envelope.run_id ?? "new run"}。`,
        error: null,
      });
    } catch (error) {
      setHistoryAction({ busyRunId: null, message: null, error: errorMessage(error) });
    }
  };

  const handleHistoryExport = async () => {
    setHistoryAction({ busyRunId: "export", message: null, error: null });
    try {
      const envelope = await exportRuns();
      const count = envelope.data?.count ?? 0;
      setHistoryAction({
        busyRunId: null,
        message: `已生成本地导出快照，共 ${count} 条记录。`,
        error: null,
      });
    } catch (error) {
      setHistoryAction({ busyRunId: null, message: null, error: errorMessage(error) });
    }
  };

  const handleSubmitFeedback = async () => {
    const payload = feedbackFormToPayload(
      feedbackForm,
      typeof window === "undefined" ? null : window.location.href,
    );
    if (!payload) {
      setFeedbackState("failed");
      setFeedbackError("请至少输入 10 个字符的反馈内容。");
      return;
    }
    setFeedbackState("sending");
    setFeedbackError(null);
    try {
      await submitFeedback(payload);
      setFeedbackState("sent");
      setFeedbackForm(defaultFeedbackForm);
    } catch (error) {
      setFeedbackState("failed");
      setFeedbackError(errorMessage(error));
    }
  };

  const handleUseUploadedFile = (field: UploadField, file: UploadedFileSummary) => {
    setSettings((current) => ({
      ...current,
      [field === "jd" ? "jdUpload" : "resumeUpload"]: uploadedFileToInputState(file),
    }));
    setUploadStates((current) => ({ ...current, [field]: "uploaded" }));
    setUploadErrors((current) => ({ ...current, [field]: null }));
  };

  useEffect(() => {
    if (active !== "settings") return;
    void refreshUploadedFiles();
    void refreshLocalSecrets();
  }, [active]);

  useEffect(() => {
    if (active !== "history") return;
    let alive = true;
    setHistoryLoadState("loading");
    setHistoryError(null);
    listRuns(10)
      .then((envelope) => {
        if (!alive) return;
        setHistoryRuns(envelope.data?.runs ?? []);
        setHistoryLoadState("idle");
      })
      .catch((error: unknown) => {
        if (!alive) return;
        setHistoryLoadState("failed");
        setHistoryError(errorMessage(error));
      });
    return () => {
      alive = false;
    };
  }, [active]);

  return (
    <div className="app-shell min-h-[100dvh] bg-[var(--surface)]">
      <TopBar
        active={active}
        displayStatus={statusForRunState(activeRunState)}
        providerLabel={settingsProviderLabel(settings)}
        privacyLabel={`${settings.redactPii ? "默认脱敏" : "未脱敏"} · ${apiKeyStatus.label}`}
        onNavigate={setActive}
        onSelectProfileMode={(mode) => {
          setProfileMode(mode);
          setActive("profile");
        }}
        onSelectInterviewMode={(mode) => {
          setInterviewMode(mode);
          setActive("interview");
        }}
        onOpenFeedback={() => {
          setFeedbackOpen(true);
          setFeedbackState("idle");
          setFeedbackError(null);
        }}
      />
      <main className="mx-auto grid max-w-[1280px] gap-6 px-4 py-8 md:px-6 lg:py-10">
        <ToolHero active={active} onNavigate={setActive} />
        {active === "dashboard" ? (
          <Dashboard onNavigate={setActive} onOpenDemo={setDemoModule} />
        ) : null}
        {active === "project" ? (
          <ProjectView
            envelope={(runEnvelopes.project as ApiEnvelope<ProjectReportData> | undefined) ?? projectEnvelope}
            runState={runStates.project}
            onRun={() => handleRun("project")}
            onCancel={() => handleCancelActiveRun("project")}
          />
        ) : null}
        {active === "profile" ? (
          <ProfileView
            envelope={
              (runEnvelopes[getProfileRunKey(profileMode)] as ApiEnvelope<ProfileReportData> | undefined) ??
              profileEnvelope
            }
            mode={profileMode}
            runState={runStates[getProfileRunKey(profileMode)]}
            experienceText={profileExperienceText}
            onExperienceTextChange={setProfileExperienceText}
            onRun={() => handleRun(getProfileRunKey(profileMode))}
            onCancel={() => handleCancelActiveRun(getProfileRunKey(profileMode))}
          />
        ) : null}
        {active === "interview" ? (
          <InterviewView
            envelope={interviewEnvelopeForView}
            mode={interviewMode}
            runState={interviewRunStateForView}
            conversations={interviewConversations[interviewMode]}
            activeConversationId={activeInterviewConversationId}
            followUps={interviewFollowUps.filter(
              (item) =>
                item.mode === interviewMode &&
                item.conversationId === activeInterviewConversationId,
            )}
            onNewConversation={() => {
              const nextConversation = createInterviewConversation(
                interviewMode,
                interviewConversations[interviewMode].length,
              );
              setInterviewConversations((current) => ({
                ...current,
                [interviewMode]: [nextConversation, ...current[interviewMode]],
              }));
              setActiveInterviewConversationIds((ids) => ({
                ...ids,
                [interviewMode]: nextConversation.id,
              }));
            }}
            onSelectConversation={(conversationId) =>
              setActiveInterviewConversationIds((current) => ({
                ...current,
                [interviewMode]: conversationId,
              }))
            }
            onRun={() => {
              setInterviewRunConversationIds((current) => ({
                ...current,
                [interviewMode]: activeInterviewConversationId,
              }));
              void handleRun(activeInterviewRunKey);
            }}
            onCancel={() => handleCancelActiveRun(getInterviewRunKey(interviewMode))}
            onFollowUp={handleInterviewFollowUp}
          />
        ) : null}
        {active === "history" ? (
          <HistoryView
            runs={historyRuns}
            loadState={historyLoadState}
            error={historyError}
            actionState={historyAction}
            rerunConfirmation={rerunConfirmation}
            requireRerunConfirmation={settings.requireRerunConfirmation}
            onRefresh={() => {
              setHistoryLoadState("loading");
              setHistoryError(null);
              setRerunConfirmation(null);
              listRuns(10)
                .then((envelope) => {
                  setHistoryRuns(envelope.data?.runs ?? []);
                  setHistoryLoadState("idle");
                })
                .catch((error: unknown) => {
                  setHistoryLoadState("failed");
                  setHistoryError(errorMessage(error));
                });
            }}
            onCancel={handleHistoryCancel}
            onDelete={handleHistoryDelete}
            onExport={handleHistoryExport}
            onRequestRerun={(run) => {
              if (!settings.requireRerunConfirmation) {
                handleHistoryRerun(run.run_id);
                return;
              }
              setHistoryAction({ busyRunId: null, message: null, error: null });
              setRerunConfirmation({
                run,
                confirmedFreshInputs: false,
                confirmedProvider: false,
                confirmedPrivacy: false,
              });
            }}
            onUpdateRerunConfirmation={setRerunConfirmation}
            onCancelRerunConfirmation={() => setRerunConfirmation(null)}
            onRerun={handleHistoryRerun}
          />
        ) : null}
        {active === "settings" ? (
          <SettingsView
            settings={settings}
            saveError={settingsError}
            saveState={settingsSaveState}
            uploadStates={uploadStates}
            uploadErrors={uploadErrors}
            cleanupState={cleanupState}
            cleanupOlderThanHours={cleanupOlderThanHours}
            cleanupMessage={cleanupMessage}
            cleanupError={cleanupError}
            uploadListState={uploadListState}
            uploadListError={uploadListError}
            secretAction={secretAction}
            llmValidation={llmValidation}
            uploadedFiles={uploadedFiles}
            providerOptions={providerOptions}
            onChange={setSettings}
            onSave={handleSaveSettings}
            onUploadFile={handleUploadFile}
            onRemoveUpload={handleRemoveUpload}
            onCleanupUploads={handleCleanupUploads}
            onCleanupOlderThanHoursChange={setCleanupOlderThanHours}
            onRefreshUploads={refreshUploadedFiles}
            onDeleteUploadedFile={handleDeleteUploadedFile}
            onUseUploadedFile={handleUseUploadedFile}
            onRefreshLocalSecrets={refreshLocalSecrets}
            onSaveLocalSecret={handleSaveLocalSecret}
            onDeleteLocalSecret={handleDeleteLocalSecret}
            onValidateLlm={handleValidateLlm}
          />
        ) : null}
        <DebugInspector
          active={active}
          envelope={active === "interview" ? interviewEnvelopeForView : activeReport}
        />
      </main>
      {demoModule ? (
        <ModuleDemoDialog
          module={demoModule}
          onClose={() => setDemoModule(null)}
          onNavigate={(key) => {
            setActive(key);
            setDemoModule(null);
          }}
        />
      ) : null}
      {feedbackOpen ? (
        <FeedbackDialog
          feedback={feedbackForm}
          state={feedbackState}
          error={feedbackError}
          onChange={setFeedbackForm}
          onClose={() => {
            setFeedbackOpen(false);
            setFeedbackState("idle");
            setFeedbackError(null);
          }}
          onSubmit={handleSubmitFeedback}
        />
      ) : null}
    </div>
  );
}

function TopBar({
  active,
  displayStatus,
  providerLabel,
  privacyLabel,
  onNavigate,
  onSelectProfileMode,
  onSelectInterviewMode,
  onOpenFeedback,
}: {
  active: ModuleKey;
  displayStatus: RunStatus | WorkflowStatus;
  providerLabel: string;
  privacyLabel: string;
  onNavigate: (key: ModuleKey) => void;
  onSelectProfileMode: (mode: ProfileMode) => void;
  onSelectInterviewMode: (mode: InterviewMode) => void;
  onOpenFeedback: () => void;
}) {
  const [openMenu, setOpenMenu] = useState<ModuleKey | null>(null);
  const [menuPosition, setMenuPosition] = useState<MenuPosition | null>(null);
  return (
    <header className="sticky top-0 z-30 border-b border-[var(--border)] bg-white">
      <div className="mx-auto flex min-h-16 max-w-[1500px] items-center gap-4 px-4 md:px-6">
        <button
          className="flex min-h-12 shrink-0 items-center gap-2 rounded-lg px-1 text-left"
          type="button"
          onClick={() => onNavigate("dashboard")}
        >
          <span className="grid size-9 place-items-center rounded-lg bg-[var(--primary)] text-white">
            <Sparkle size={18} weight="bold" />
          </span>
          <span className="hidden min-w-0 sm:block">
            <span className="block text-lg font-semibold leading-tight text-[var(--ink)]">Career Copilot</span>
            <span className="block text-xs font-medium text-[var(--muted)]">证据优先求职工具</span>
          </span>
        </button>

        <nav className="flex min-w-0 flex-1 gap-1 overflow-x-auto self-stretch">
          {navItems.map((item) => (
            <TopNavItem
              key={item.key}
              active={active === item.key}
              item={item}
              open={openMenu === item.key}
              menuPosition={openMenu === item.key ? menuPosition : null}
              onNavigate={onNavigate}
              onOpenChange={(key, position) => {
                setOpenMenu(key);
                if (position) setMenuPosition(position);
                if (!key) setMenuPosition(null);
              }}
              onSelectProfileMode={onSelectProfileMode}
              onSelectInterviewMode={onSelectInterviewMode}
            />
          ))}
        </nav>

        <div className="hidden items-center gap-2 xl:flex">
          <StatusBadge status={displayStatus} />
          <TopStatusPill icon={<GearSix size={14} />} label={providerLabel} />
          <TopStatusPill icon={<LockKey size={14} />} label={privacyLabel} />
        </div>
        <SecondaryButton className="min-h-9 shrink-0 px-3 text-xs" type="button" onClick={onOpenFeedback}>
          <ChatCircleText size={15} />
          反馈
        </SecondaryButton>

      </div>
    </header>
  );
}

function TopNavItem({
  active,
  item,
  open,
  menuPosition,
  onNavigate,
  onOpenChange,
  onSelectProfileMode,
  onSelectInterviewMode,
}: {
  active: boolean;
  item: NavItem;
  open: boolean;
  menuPosition: MenuPosition | null;
  onNavigate: (key: ModuleKey) => void;
  onOpenChange: (key: ModuleKey | null, position?: MenuPosition) => void;
  onSelectProfileMode: (mode: ProfileMode) => void;
  onSelectInterviewMode: (mode: InterviewMode) => void;
}) {
  const Icon = item.icon;
  const hasChildren = Boolean(item.children?.length);
  const containerRef = useRef<HTMLDivElement>(null);
  const closeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const openCurrentMenu = () => {
    if (!hasChildren) return;
    if (closeTimerRef.current) {
      clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
    const rect = containerRef.current?.getBoundingClientRect();
    if (!rect) {
      onOpenChange(item.key);
      return;
    }
    const menuWidth = Math.min(560, window.innerWidth - 32);
    const preferredLeft = rect.left + rect.width / 2;
    const minLeft = 16 + menuWidth / 2;
    const maxLeft = window.innerWidth - 16 - menuWidth / 2;
    onOpenChange(item.key, {
      left: Math.min(Math.max(preferredLeft, minLeft), maxLeft),
      top: rect.bottom,
      transform: "translateX(-50%)",
    });
  };
  const closeCurrentMenu = () => {
    if (closeTimerRef.current) clearTimeout(closeTimerRef.current);
    closeTimerRef.current = setTimeout(() => {
      onOpenChange(null);
    }, 120);
  };
  const menuStyle: CSSProperties = menuPosition
    ? {
        left: `${menuPosition.left}px`,
        top: `${menuPosition.top}px`,
        transform: menuPosition.transform,
      }
    : {};
  return (
    <div
      ref={containerRef}
      data-testid={`nav-item-${item.key}`}
      className="relative flex shrink-0 items-center"
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
          onOpenChange(null);
        }
      }}
      onMouseEnter={openCurrentMenu}
      onMouseLeave={closeCurrentMenu}
    >
      <button
        aria-expanded={hasChildren ? open : undefined}
        className={`flex min-h-16 items-center gap-2 px-3 text-sm font-semibold transition ${
          active ? "text-[var(--primary)]" : "text-[var(--ink)] hover:text-[var(--primary)]"
        }`}
        type="button"
        onClick={() => {
          onNavigate(item.key);
          openCurrentMenu();
        }}
        onFocus={openCurrentMenu}
      >
        <Icon className="md:hidden" size={18} weight={active ? "fill" : "regular"} />
        <span>{item.label}</span>
        {hasChildren ? (
          <CaretDown
            className={`transition ${open ? "rotate-180" : ""}`}
            size={15}
          />
        ) : null}
      </button>
      {hasChildren && open ? (
        <div
          className="fixed z-40 mt-2 w-[min(560px,calc(100vw-32px))] rounded-xl border border-[var(--border)] bg-white p-3 shadow-[0_8px_24px_rgb(15_23_42_/_0.10)]"
          data-testid={`nav-menu-${item.key}`}
          style={menuStyle}
          onMouseEnter={openCurrentMenu}
          onMouseLeave={closeCurrentMenu}
        >
          <div className="grid gap-2">
            {item.children?.map((child) => {
              const ChildIcon = child.icon;
              return (
                <button
                  key={child.label}
                  className="flex items-start gap-3 rounded-lg p-3 text-left transition hover:bg-[var(--surface)]"
                  type="button"
                  onClick={() => {
                    if (child.profileMode) onSelectProfileMode(child.profileMode);
                    if (child.interviewMode) onSelectInterviewMode(child.interviewMode);
                    onOpenChange(null);
                  }}
                >
                  <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-[oklch(0.95_0.025_28)] text-[var(--primary)]">
                    <ChildIcon size={19} weight="bold" />
                  </span>
                  <span className="min-w-0">
                    <span className="block text-base font-semibold text-[var(--ink)]">{child.label}</span>
                    <span className="mt-1 block text-sm leading-5 text-[var(--muted)]">
                      {child.description}
                    </span>
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      ) : null}
    </div>
  );
}

function TopStatusPill({ icon, label }: { icon: ReactNode; label: string }) {
  return (
    <span className="inline-flex min-h-7 items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--surface-raised)] px-2.5 text-xs font-semibold text-[var(--ink)]">
      {icon}
      {label}
    </span>
  );
}

function ToolHero({
  active,
  onNavigate,
}: {
  active: ModuleKey;
  onNavigate: (key: ModuleKey) => void;
}) {
  const meta = toolMeta[active];
  const showModulePicker = active === "dashboard";
  return (
    <section className="rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] px-5 py-6 md:px-6">
      <div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold leading-tight text-[var(--ink)] md:text-[32px]">
          {meta.title}
          </h1>
          <p className="mt-3 max-w-[72ch] text-base leading-7 text-[var(--muted)]">
            {meta.description}
          </p>
          <p className="mt-2 max-w-[72ch] text-sm leading-6 text-[var(--muted)]">{meta.helper}</p>
        </div>
        <div className="flex shrink-0 flex-col gap-3">
          {showModulePicker ? (
            <div className="flex flex-wrap gap-3">
              <PrimaryButton type="button" onClick={() => onNavigate("project")}>
                <GitBranch size={19} />
                项目研究
              </PrimaryButton>
              <SecondaryButton type="button" onClick={() => onNavigate("profile")}>
                <FileText size={19} />
                求职画像
              </SecondaryButton>
              <SecondaryButton type="button" onClick={() => onNavigate("interview")}>
                <Brain size={19} />
                面试准备
              </SecondaryButton>
            </div>
          ) : (
            <SecondaryButton className="min-h-11 lg:min-w-[180px]" type="button" onClick={() => onNavigate("settings")}>
              <GearSix size={18} />
              {meta.cta}
            </SecondaryButton>
          )}
        </div>
      </div>
    </section>
  );
}

function Dashboard({
  onNavigate,
  onOpenDemo,
}: {
  onNavigate: (key: ModuleKey) => void;
  onOpenDemo: (module: DemoModule) => void;
}) {
  return (
    <Panel className="overflow-hidden">
      <div className="grid gap-0 lg:grid-cols-[0.9fr_1.1fr]">
        <div className="border-b border-[var(--border)] p-5 md:p-6 lg:border-b-0 lg:border-r">
          <h2 className="text-xl font-semibold leading-tight text-[var(--ink)]">开始工作</h2>
          <p className="mt-3 max-w-[58ch] text-sm leading-6 text-[var(--muted)]">
            先确认设置中的全局材料，再进入一个具体模块。
          </p>
          <div className="mt-5 flex flex-wrap gap-3">
            <PrimaryButton type="button" onClick={() => onNavigate("settings")}>
              <GearSix size={17} />
              配置材料
            </PrimaryButton>
            <SecondaryButton type="button" onClick={() => onNavigate("history")}>
              <ClockCounterClockwise size={17} />
              最近运行
            </SecondaryButton>
          </div>
        </div>
        <div className="divide-y divide-[var(--border)]">
          <ModuleSummary
            title="项目研究"
            description="帮您完成项目搜索、仓库画像、匹配评估和最终推荐。"
            icon={<GitBranch size={20} />}
            action="项目研究示例"
            onClick={() => onOpenDemo("project")}
          />
          <ModuleSummary
            title="求职画像"
            description="完成准备诊断，或改写一段项目经历。"
            icon={<FileText size={20} />}
            action="画像示例"
            onClick={() => onOpenDemo("profile")}
          />
          <ModuleSummary
            title="面试准备"
            description="选择知识点问答或模拟面试，以对话形式继续追问。"
            icon={<Brain size={20} />}
            action="面试示例"
            onClick={() => onOpenDemo("interview")}
          />
        </div>
      </div>
    </Panel>
  );
}

const moduleDemos: Record<
  DemoModule,
  {
    title: string;
    subtitle: string;
    icon: typeof House;
    openLabel: string;
    target: ModuleKey;
    features: string[];
    exampleTitle: string;
    example: string[];
  }
> = {
  project: {
    title: "项目研究示例",
    subtitle: "把设置中的 JD、简历、目标岗位、项目偏好和时间预算转成可执行项目方案。",
    icon: GitBranch,
    openLabel: "打开项目研究",
    target: "project",
    features: [
      "先搜索真实 GitHub 候选仓库，再补 README、commit 和 metadata 证据。",
      "基于证据形成仓库画像、岗位匹配、简历补强价值和面试表达价值。",
      "最终展示主项目、备选项目、改造建议、风险和可写入简历的表达边界。",
    ],
    exampleTitle: "示例输入与结果",
    example: [
      "目标岗位：Agent 开发实习生。",
      "项目偏好：Python、LangGraph、RAG、Memory、工程闭环。",
      "时间预算：4 天。",
      "输出：主项目推荐、备选项目、4 天改造 slice、证据摘要和面试讲法。",
    ],
  },
  profile: {
    title: "求职画像示例",
    subtitle: "围绕简历和目标岗位，完成准备诊断、单段经历改写或已有项目分析。",
    icon: FileText,
    openLabel: "打开求职画像",
    target: "profile",
    features: [
      "诊断计划：判断当前是否适合开始投递，并给出 7/14/30 天行动计划。",
      "经历改写：只处理用户指定的一段经历，输出可粘贴 bullet。",
      "已有项目分析：基于最新简历分析项目主推顺序、证据缺口、补强路线和面试讲法。",
      "所有改写都会标记需要用户确认的真实性边界，避免过度包装。",
    ],
    exampleTitle: "示例输入与结果",
    example: [
      "上传简历后选择“诊断计划”，得到关键卡点、优先动作和阶段计划。",
      "粘贴一段课程项目经历后选择“经历改写”，得到 2-4 条中文 bullet。",
      "选择“已有项目分析”，得到项目排序、包装角度、短期补强和面试讲法。",
      "系统会提示哪些技术指标、上线效果或个人贡献必须由用户确认。",
    ],
  },
  interview: {
    title: "面试准备示例",
    subtitle: "拆成知识点问答和模拟面试，均以对话形式让用户继续追问。",
    icon: Brain,
    openLabel: "打开面试准备",
    target: "interview",
    features: [
      "知识点问答：详细讲解概念、工程取舍和可追问细节。",
      "模拟面试：读取设置中的简历和目标岗位，让模型站在面试官角度追问。",
      "对话工作区保留上下文，可以追问“为什么”“举例”“怎么讲更好”。",
    ],
    exampleTitle: "示例输入与结果",
    example: [
      "知识点：Memory 与 vector database 的区别。",
      "模拟面试：基于 Career Copilot 项目追问 workflow、schema 校验和隐私边界。",
      "输出：面试官提问、参考回答、常见坑和下一轮追问。",
    ],
  },
};

function ModuleDemoDialog({
  module,
  onClose,
  onNavigate,
}: {
  module: DemoModule;
  onClose: () => void;
  onNavigate: (key: ModuleKey) => void;
}) {
  const demo = moduleDemos[module];
  const Icon = demo.icon;
  return (
    <div
      aria-modal="true"
      className="fixed inset-0 z-50 grid place-items-center bg-[rgb(15_23_42_/_0.28)] px-4 py-6"
      role="dialog"
    >
      <div className="w-[min(720px,100%)] overflow-hidden rounded-xl border border-[var(--border)] bg-white shadow-[var(--shadow-dialog)]">
        <div className="flex items-start justify-between gap-4 border-b border-[var(--border)] px-5 py-4">
          <div className="flex min-w-0 items-start gap-3">
            <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-[oklch(0.95_0.025_28)] text-[var(--primary)]">
              <Icon size={20} weight="bold" />
            </span>
            <div className="min-w-0">
              <h2 className="text-lg font-semibold leading-tight text-[var(--ink)]">{demo.title}</h2>
              <p className="mt-1 text-sm leading-6 text-[var(--muted)]">{demo.subtitle}</p>
            </div>
          </div>
          <button
            aria-label="关闭示例"
            className="grid size-9 shrink-0 place-items-center rounded-lg text-[var(--muted)] transition hover:bg-[var(--surface)] hover:text-[var(--ink)]"
            type="button"
            onClick={onClose}
          >
            <X size={18} />
          </button>
        </div>
        <div className="grid gap-5 px-5 py-5 md:grid-cols-[0.95fr_1.05fr]">
          <section>
            <h3 className="text-sm font-semibold text-[var(--ink)]">功能说明</h3>
            <InlineList items={demo.features} />
          </section>
          <section>
            <h3 className="text-sm font-semibold text-[var(--ink)]">{demo.exampleTitle}</h3>
            <InlineList items={demo.example} />
          </section>
        </div>
        <div className="flex flex-col-reverse gap-3 border-t border-[var(--border)] bg-[var(--surface)] px-5 py-4 sm:flex-row sm:justify-end">
          <SecondaryButton type="button" onClick={onClose}>
            关闭
          </SecondaryButton>
          <PrimaryButton type="button" onClick={() => onNavigate(demo.target)}>
            {demo.openLabel}
          </PrimaryButton>
        </div>
      </div>
    </div>
  );
}

function FeedbackDialog({
  feedback,
  state,
  error,
  onChange,
  onClose,
  onSubmit,
}: {
  feedback: FeedbackFormState;
  state: FeedbackDialogState;
  error: string | null;
  onChange: (feedback: FeedbackFormState) => void;
  onClose: () => void;
  onSubmit: () => void;
}) {
  const isSending = state === "sending";
  const canSubmit = feedback.message.trim().length >= 10 && !isSending;
  const update = <K extends keyof FeedbackFormState>(key: K, value: FeedbackFormState[K]) => {
    onChange({ ...feedback, [key]: value });
  };
  return (
    <div
      aria-modal="true"
      className="fixed inset-0 z-50 grid place-items-center bg-[rgb(15_23_42_/_0.28)] px-4 py-6"
      role="dialog"
    >
      <div className="w-[min(560px,100%)] overflow-hidden rounded-xl border border-[var(--border)] bg-white shadow-[var(--shadow-dialog)]">
        <div className="flex items-start justify-between gap-4 border-b border-[var(--border)] px-5 py-4">
          <div className="flex min-w-0 items-start gap-3">
            <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-[oklch(0.95_0.025_210)] text-[var(--accent)]">
              <ChatCircleText size={20} weight="bold" />
            </span>
            <div className="min-w-0">
              <h2 className="text-lg font-semibold leading-tight text-[var(--ink)]">反馈与问题</h2>
              <p className="mt-1 text-sm leading-6 text-[var(--muted)]">
                建议、意见或 bug 都可以直接发给维护者邮箱。
              </p>
            </div>
          </div>
          <button
            aria-label="关闭反馈窗口"
            className="grid size-9 shrink-0 place-items-center rounded-lg text-[var(--muted)] transition hover:bg-[var(--surface)] hover:text-[var(--ink)]"
            type="button"
            onClick={onClose}
          >
            <X size={18} />
          </button>
        </div>
        <div className="grid gap-4 px-5 py-5">
          <Field label="反馈类型">
            <select
              className="min-h-10 rounded-lg border border-[var(--border)] bg-white px-3 text-sm text-[var(--ink)] focus:border-[var(--primary)]"
              disabled={isSending}
              value={feedback.category}
              onChange={(event) => update("category", event.target.value as FeedbackFormState["category"])}
            >
              <option value="suggestion">建议或意见</option>
              <option value="bug">发现 bug</option>
              <option value="other">其他反馈</option>
            </select>
          </Field>
          <Field label="反馈内容" helper="至少 10 个字符。请避免粘贴 API key、完整简历或其他敏感原文。">
            <TextArea
              className="min-h-36"
              disabled={isSending}
              placeholder="例如：某个报告导出按钮不可用。"
              value={feedback.message}
              onChange={(event) => update("message", event.target.value)}
            />
          </Field>
          <Field label="联系方式（可选）" helper="如果希望我跟进，可以留下邮箱或微信；不填也可以提交。">
            <TextInput
              disabled={isSending}
              placeholder="your@email.com"
              value={feedback.contact}
              onChange={(event) => update("contact", event.target.value)}
            />
          </Field>
          {state === "sent" ? (
            <div className="rounded-lg border border-[oklch(0.74_0.08_155)] bg-[oklch(0.96_0.025_155)] p-3 text-sm leading-6 text-[oklch(0.3_0.08_155)]">
              已发送，谢谢反馈。
            </div>
          ) : null}
          {error ? (
            <div className="rounded-lg border border-[oklch(0.75_0.12_28)] bg-[oklch(0.98_0.025_28)] p-3 text-sm leading-6 text-[oklch(0.34_0.13_28)]">
              {error}
            </div>
          ) : null}
        </div>
        <div className="flex flex-col-reverse gap-3 border-t border-[var(--border)] bg-[var(--surface)] px-5 py-4 sm:flex-row sm:justify-end">
          <SecondaryButton type="button" onClick={onClose}>
            关闭
          </SecondaryButton>
          <PrimaryButton disabled={!canSubmit} type="button" onClick={onSubmit}>
            <PaperPlaneTilt size={17} />
            {isSending ? "正在发送" : "发送反馈"}
          </PrimaryButton>
        </div>
      </div>
    </div>
  );
}

function ModuleSummary({
  title,
  description,
  icon,
  action,
  onClick,
}: {
  title: string;
  description: string;
  icon: ReactNode;
  action: string;
  onClick: () => void;
}) {
  return (
    <div className="flex flex-col gap-4 px-5 py-4 md:flex-row md:items-center md:justify-between">
      <div className="flex min-w-0 items-start gap-3">
        <div className="grid size-10 shrink-0 place-items-center rounded-lg bg-[oklch(0.95_0.025_28)] text-[var(--primary)]">
          {icon}
        </div>
        <div className="min-w-0">
          <h3 className="text-base font-semibold text-[var(--ink)]">{title}</h3>
          <p className="mt-1 text-sm leading-6 text-[var(--muted)]">{description}</p>
        </div>
      </div>
      <SecondaryButton className="shrink-0 md:min-w-[140px]" type="button" onClick={onClick}>
        {action}
      </SecondaryButton>
    </div>
  );
}

function RunPanel({
  title,
  description,
  buttonLabel,
  runState,
  envelope,
  onRun,
  onCancel,
  contextItems,
  children,
}: {
  title: string;
  description: string;
  buttonLabel: string;
  runState: TaskRunState;
  envelope?: ApiEnvelope<unknown>;
  onRun: () => void;
  onCancel?: () => void;
  contextItems: Array<[string, string]>;
  children?: ReactNode;
}) {
  const isRunning = isActiveRunStatus(runState);
  const error = envelope?.error;
  const canCancel = Boolean(onCancel && envelope?.run_id);
  return (
    <Panel className="overflow-hidden">
      <div className="grid gap-0 lg:grid-cols-[1fr_340px]">
        <div className="p-5 md:p-6">
          <div className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-3">
                <h2 className="text-lg font-semibold leading-tight text-[var(--ink)]">{title}</h2>
                <StatusBadge status={statusForRunState(runState)} />
              </div>
              <p className="mt-2 max-w-[70ch] text-sm leading-6 text-[var(--muted)]">
                {description}
              </p>
              {isRunning ? (
                <p className="mt-2 max-w-[70ch] text-sm leading-6 text-[var(--muted)]">
                  {activeRunDetail(runState)}
                </p>
              ) : null}
            </div>
            <div className="flex shrink-0 flex-wrap gap-2">
              {isRunning && canCancel ? (
                <SecondaryButton
                  className="min-h-11 md:min-w-[112px]"
                  disabled={runState === "cancelling"}
                  type="button"
                  onClick={onCancel}
                >
                  {runState === "cancelling" ? "取消中" : "取消运行"}
                </SecondaryButton>
              ) : null}
              <PrimaryButton
                className="min-h-11 md:min-w-[180px]"
                disabled={isRunning}
                type="button"
                onClick={onRun}
              >
                {isRunning
                  ? runState === "queued"
                    ? "已排队"
                    : runState === "cancelling"
                      ? "取消中"
                      : "正在运行"
                  : buttonLabel}
              </PrimaryButton>
            </div>
          </div>
          {error ? <InlineError error={error} /> : null}
          {children ? <div className="mt-5">{children}</div> : null}
        </div>
        <div className="border-t border-[var(--border)] bg-[var(--surface)] p-5 lg:border-l lg:border-t-0">
          <h3 className="text-sm font-semibold text-[var(--ink)]">本次将读取</h3>
          <dl className="mt-3 grid gap-2">
            {contextItems.map(([label, value]) => (
              <div key={label} className="flex gap-3 text-sm leading-6">
                <dt className="w-20 shrink-0 font-medium text-[var(--muted)]">{label}</dt>
                <dd className="min-w-0 text-[var(--ink)]">{value}</dd>
              </div>
            ))}
          </dl>
        </div>
      </div>
    </Panel>
  );
}

function WaitingState({
  title,
  description,
  items,
}: {
  title: string;
  description: string;
  items: string[];
}) {
  return (
    <Panel className="p-6">
      <div className="mx-auto max-w-[760px] text-center">
        <div className="mx-auto grid size-12 place-items-center rounded-xl bg-[oklch(0.95_0.025_28)] text-[var(--primary)]">
          <ClockCounterClockwise size={23} weight="bold" />
        </div>
        <h2 className="mt-4 text-xl font-semibold leading-tight text-[var(--ink)]">{title}</h2>
        <p className="mt-2 text-sm leading-6 text-[var(--muted)]">{description}</p>
      </div>
      <div className="mx-auto mt-5 grid max-w-[760px] gap-2 border-t border-[var(--border)] pt-5">
        {items.map((item) => (
          <div key={item} className="flex gap-2 text-sm leading-6 text-[var(--muted)]">
            <CheckCircle className="mt-1 shrink-0 text-[var(--success)]" size={16} />
            <span>{item}</span>
          </div>
        ))}
      </div>
    </Panel>
  );
}

function InlineError({ error }: { error: ErrorEnvelope }) {
  const canShowDetails = error.safe_to_show !== false;
  return (
    <div className="mt-4 rounded-xl border border-[oklch(0.75_0.12_28)] bg-[oklch(0.98_0.025_28)] p-4">
      <div className="flex items-start gap-3">
        <WarningCircle className="mt-0.5 shrink-0 text-[var(--danger)]" size={20} weight="bold" />
        <div className="min-w-0">
          <div className="text-sm font-semibold text-[oklch(0.34_0.13_28)]">
            {error.code}
          </div>
          <p className="mt-1 whitespace-pre-line text-sm leading-6 text-[oklch(0.34_0.13_28)]">
            {canShowDetails ? error.message : "本次运行失败，请检查日志或联系维护者。"}
          </p>
          {canShowDetails && error.next_action ? (
            <p className="mt-2 text-sm leading-6 text-[oklch(0.34_0.13_28)]">
              {error.next_action}
            </p>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function RunningState({
  title,
  envelope,
}: {
  title: string;
  envelope: ApiEnvelope<ProjectReportData | ProfileReportData | InterviewReportData>;
}) {
  const progress = workflowProgress(envelope.workflow_steps);
  const status = envelope.status === "cancelling" ? "cancelling" : "running";
  const activeStep = envelope.workflow_steps.find((step) => step.status === "running");
  const elapsed = runElapsedLabel(envelope);
  const wait = formatDuration(envelope.meta?.queue_wait_ms);
  return (
    <Panel className="p-5">
      <div className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
        <div className="min-w-0">
          <h2 className="text-base font-semibold text-[var(--ink)]">{title}</h2>
          <p className="mt-1 text-sm leading-6 text-[var(--muted)]">
            {envelope.status === "queued"
              ? "任务已进入队列，等待空闲执行位。"
              : envelope.status === "cancelling"
                ? "正在提交取消请求，后端会释放当前执行位。"
              : activeStep?.detail || "任务正在执行，完成后会自动展示结果。"}
          </p>
        </div>
        <StatusBadge status={status} />
      </div>
      <div className="mt-5 rounded-xl border border-[var(--border)] bg-white p-4">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div className="text-sm font-semibold text-[var(--ink)]">
            当前阶段：{progress.activeLabel}
          </div>
          <div className="text-xs font-medium text-[var(--muted)]">
            {progress.total ? `${progress.completed}/${progress.total} 已完成 · ${progress.percent}%` : "等待阶段"}
          </div>
        </div>
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs font-medium text-[var(--muted)]">
          {elapsed ? <span>已用时：{elapsed}</span> : null}
          {wait ? <span>排队等待：{wait}</span> : null}
          {envelope.status === "running" && activeStep ? <span>模型返回较慢时会继续保持当前阶段。</span> : null}
        </div>
        <div
          className="mt-3 h-2.5 overflow-hidden rounded-full bg-[var(--surface)]"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={progress.percent}
        >
          <div
            className="h-full rounded-full bg-[var(--primary)] transition-[width] duration-200 ease-out"
            style={{ width: `${progress.percent}%` }}
          />
        </div>
      </div>
      <div className="mt-4 grid gap-3">
        {envelope.workflow_steps.length ? (
          envelope.workflow_steps.map((step, index) => (
            <RunningStepRow key={step.id} index={index} step={step} />
          ))
        ) : (
          <div className="rounded-lg border border-[var(--border)] bg-white p-3 text-sm leading-6 text-[var(--muted)]">
            暂时还没有可展示的 workflow steps，页面会继续轮询任务状态。
          </div>
        )}
      </div>
    </Panel>
  );
}

function runElapsedLabel(envelope: ApiEnvelope<unknown>): string {
  const startedAt = envelope.meta?.started_at || envelope.meta?.created_at;
  if (!startedAt) return "";
  const started = new Date(startedAt).getTime();
  if (!Number.isFinite(started)) return "";
  const finishedAt = envelope.meta?.finished_at;
  const finished = finishedAt ? new Date(finishedAt).getTime() : Date.now();
  if (!Number.isFinite(finished) || finished < started) return "";
  return formatDuration(finished - started);
}

function formatDuration(ms?: number | null): string {
  if (!ms || ms < 0) return "";
  const seconds = Math.floor(ms / 1000);
  if (seconds < 60) return `${Math.max(1, seconds)} 秒`;
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  return rest ? `${minutes} 分 ${rest} 秒` : `${minutes} 分`;
}

function RunningStepRow({ index, step }: { index: number; step: WorkflowStep }) {
  return (
    <div className="rounded-lg border border-[var(--border)] bg-white p-3">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex min-w-0 gap-3">
          <span
            className={`grid size-7 shrink-0 place-items-center rounded-full text-xs font-semibold ${runningStepNumberClass(
              step.status,
            )}`}
          >
            {index + 1}
          </span>
          <div className="min-w-0">
            <div className="text-sm font-semibold text-[var(--ink)]">{step.label}</div>
            <div className="mt-1 text-xs leading-5 text-[var(--muted)]">{step.detail}</div>
          </div>
        </div>
        <StatusBadge status={step.status} />
      </div>
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-[var(--surface)]">
        <div className={`h-full rounded-full ${runningStepBarClass(step.status)}`} />
      </div>
    </div>
  );
}

function runningStepNumberClass(status: WorkflowStatus): string {
  if (status === "succeeded") return "bg-[oklch(0.92_0.05_155)] text-[oklch(0.28_0.09_155)]";
  if (status === "running") return "bg-[oklch(0.92_0.06_28)] text-[oklch(0.34_0.13_28)]";
  if (status === "failed") return "bg-[oklch(0.94_0.05_28)] text-[var(--danger)]";
  return "bg-[var(--surface)] text-[var(--muted)]";
}

function runningStepBarClass(status: WorkflowStatus): string {
  if (status === "succeeded") return "w-full bg-[var(--success)]";
  if (status === "running") return "running-step-indicator w-1/2 bg-[var(--primary)]";
  if (status === "failed") return "w-full bg-[var(--danger)]";
  return "w-0 bg-[var(--border)]";
}

function DetailRows({ items }: { items: Array<[string, string]> }) {
  return (
    <dl className="mt-4 divide-y divide-[var(--border)] border-y border-[var(--border)]">
      {items.map(([label, value]) => (
        <div key={label} className="grid gap-1 py-3 md:grid-cols-[120px_1fr] md:gap-4">
          <dt className="text-sm font-semibold text-[var(--ink)]">{label}</dt>
          <dd className="text-sm leading-6 text-[var(--muted)]">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function PlainList({
  title,
  items,
  tone = "default",
  emptyText = "暂无可展示内容。",
}: {
  title?: string;
  items?: string[] | null;
  tone?: "default" | "warning";
  emptyText?: string;
}) {
  const safeItems = (Array.isArray(items) ? items : [])
    .map((item) => String(item ?? "").trim())
    .filter(Boolean);

  return (
    <div>
      {title ? <h3 className="text-sm font-semibold text-[var(--ink)]">{title}</h3> : null}
      {safeItems.length > 0 ? (
        <ul className={title ? "mt-3 grid gap-2" : "grid gap-2"}>
          {safeItems.map((item) => (
            <li key={item} className="flex gap-2 text-sm leading-6 text-[var(--muted)]">
              {tone === "warning" ? (
                <WarningCircle className="mt-1 shrink-0 text-[var(--warning)]" size={16} />
              ) : (
                <CheckCircle className="mt-1 shrink-0 text-[var(--success)]" size={16} />
              )}
              <span>{item}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className={title ? "mt-3 text-sm leading-6 text-[var(--muted)]" : "text-sm leading-6 text-[var(--muted)]"}>
          {emptyText}
        </p>
      )}
    </div>
  );
}

function ProjectView({
  envelope,
  runState,
  onRun,
  onCancel,
}: {
  envelope: ApiEnvelope<ProjectReportData>;
  runState: TaskRunState;
  onRun: () => void;
  onCancel: () => void;
}) {
  const data = envelope.data;
  const status = statusForRunState(runState);
  const projectCards = data?.ranking ? buildProjectDisplayCards(data) : [];
  return (
    <div className="grid gap-5">
      <RunPanel
        title="运行项目研究"
        description="点击后开始项目搜索、证据补全、仓库画像、匹配评估和最终推荐。"
        buttonLabel="运行项目研究"
        runState={runState}
        envelope={envelope}
        onRun={onRun}
        onCancel={onCancel}
        contextItems={[
          ["JD", "设置中的 JD 输入"],
          ["简历", "设置中的简历输入"],
          ["目标", "设置中的目标岗位"],
          ["偏好", "项目偏好与时间预算"],
        ]}
      />
      {runState === "idle" || runState === "needs_input" || runState === "failed" ? (
        <WaitingState
          title={
            runState === "idle"
              ? "项目研究还没有运行"
              : runState === "needs_input"
                ? "项目研究需要补充输入"
                : "项目研究本次运行失败"
          }
          description={
            runState === "idle"
              ? "当前不会因为保存设置自动生成项目方案。确认材料后，点击上方按钮再启动工作流。"
              : "请根据上方错误提示补充材料或检查模型配置，然后重新点击运行按钮。"
          }
          items={[
            "运行前只保存全局材料，不调用 LLM 或 GitHub discovery。",
            "运行后会返回主项目、备选项目、证据摘要、改造建议和风险边界。",
            "当前页面会显示后端返回的 needs_input、succeeded 或 failed 状态。",
          ]}
        />
      ) : null}
      {isActiveRunStatus(runState) ? (
        <RunningState
          title="正在生成项目研究结果"
          envelope={envelope}
        />
      ) : null}
      {runState === "succeeded" && data && !data.ranking ? (
        <WaitingState
          title="项目研究已返回，但缺少可渲染结果"
          description="没有返回 ranking 字段，暂时无法展示最终项目列表。"
          items={["请检查 reports/web 下的 artifacts。", "如果这是后端 schema 变化，需要同步更新报告映射。"]}
        />
      ) : null}
      {runState !== "succeeded" || !data?.ranking ? null : (
        <Panel>
          <SectionHeader
            title="项目完整展示"
            description="每张卡片对应一个候选项目，按推荐顺序合并展示最终结论、仓库画像和匹配评估。"
            action={<StatusBadge status={status} />}
          />
          <div className="grid gap-5 p-5">
            {projectCards.map((card, index) => (
              <ProjectCandidateCard key={card.candidate.repo_url} card={card} index={index} />
            ))}
          </div>
        </Panel>
      )}
    </div>
  );
}

function ProjectCandidateCard({ card, index }: { card: ProjectDisplayCard; index: number }) {
  const { candidate, profile, fit, isMain } = card;
  return (
    <article className="rounded-xl border border-[var(--border)] bg-white p-5">
      <div className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex min-h-7 items-center rounded-full border border-[var(--border)] bg-[var(--surface)] px-2.5 text-xs font-semibold text-[var(--muted)]">
              第 {index + 1} 个项目
            </span>
            <span
              className={`inline-flex min-h-7 items-center rounded-full border px-2.5 text-xs font-semibold ${
                isMain ? primaryProjectBadgeClass : backupProjectBadgeClass
              }`}
            >
              {isMain ? "最终推荐" : "备选项目"}
            </span>
            {fit ? <ProjectDecisionBadge decision={fit.decision} /> : null}
          </div>
          <h3 className="mt-3 text-lg font-semibold leading-7 text-[var(--ink)]">{candidate.name}</h3>
          <a
            className="mt-1 block break-all text-sm font-medium text-[var(--accent)] hover:underline"
            href={candidate.repo_url}
          >
            {candidate.repo_url}
          </a>
        </div>
        <div className="rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-sm font-semibold text-[var(--ink)]">
          推荐分 {candidate.score}
        </div>
      </div>

      <ProjectCardSection title="推荐结论">
        <DetailRows
          items={[
            ["推荐理由", candidate.rationale],
            ["证据摘要", candidate.evidence_summary],
            ["建议改造", candidate.recommended_modification],
            ["风险", candidate.risk],
          ]}
        />
      </ProjectCardSection>

      <ProjectCardSection title="仓库画像">
        {profile ? (
          <>
            <p className="text-sm leading-6 text-[var(--muted)]">{profile.project_purpose}</p>
            <TagRow
              items={[
                profile.domain,
                evidenceStrengthLabel[profile.evidence_strength],
                ...profile.core_capabilities,
              ]}
            />
            <div className="mt-4">
              <PlainList title="证据缺口" items={profile.evidence_gaps} tone="warning" />
            </div>
          </>
        ) : (
          <p className="text-sm leading-6 text-[var(--muted)]">
            这个项目没有返回仓库画像数据，请查看 Debug / artifacts 中的原始输出。
          </p>
        )}
      </ProjectCardSection>

      <ProjectCardSection title="匹配评估">
        {fit ? (
          <>
            <DetailRows
              items={[
                ["综合分", String(fit.overall_fit_score)],
                ["简历定位", fit.resume_positioning],
                ["面试讲法", fit.interview_talk_track],
                ["建议改造", fit.recommended_modification],
                ["理由", fit.rationale],
              ]}
            />
            <div className="mt-4">
              <PlainList title="风险提示" items={fit.risk_flags} tone="warning" />
            </div>
          </>
        ) : (
          <p className="text-sm leading-6 text-[var(--muted)]">
            这个项目没有返回匹配评估数据，请查看 Debug / artifacts 中的原始输出。
          </p>
        )}
      </ProjectCardSection>
    </article>
  );
}

function ProjectCardSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-5 border-t border-[var(--border)] pt-5">
      <h4 className="text-sm font-semibold text-[var(--ink)]">{title}</h4>
      <div className="mt-3">{children}</div>
    </section>
  );
}

function ProfileView({
  envelope,
  mode,
  runState,
  experienceText,
  onExperienceTextChange,
  onRun,
  onCancel,
}: {
  envelope: ApiEnvelope<ProfileReportData>;
  mode: ProfileMode;
  runState: TaskRunState;
  experienceText: string;
  onExperienceTextChange: (value: string) => void;
  onRun: () => void;
  onCancel: () => void;
}) {
  const data = envelope.data;
  const isReadiness = mode === "readiness";
  const isRewrite = mode === "rewrite";
  const isProjects = mode === "projects";
  const readinessPlan = data?.readiness_plan;
  const projectAnalysis = data?.project_analysis;
  const experienceRewrite = data?.experience_rewrite;
  const modeLabel = isReadiness ? "诊断计划" : isRewrite ? "经历改写" : "已有项目分析";
  return (
    <div className="grid gap-5">
      <RunPanel
        title={`运行${modeLabel}`}
        description={
          isReadiness
            ? "点击后根据设置中的简历和目标岗位生成准备诊断、关键卡点、优先动作和阶段计划。"
            : isRewrite
              ? "点击后只改写当前显式粘贴的一段完整经历，并返回可直接粘贴版本、改写说明和真实性确认清单。"
              : "点击后基于设置中的最新简历分析已有项目的主推顺序、包装角度、证据缺口、补强路线和面试讲法。"
        }
        buttonLabel={`生成${modeLabel}`}
        runState={runState}
        envelope={envelope}
        onRun={onRun}
        onCancel={onCancel}
        contextItems={[
          ["输入", isRewrite ? "当前显式粘贴的待改写经历" : "设置中的简历输入"],
          ["目标", "设置中的目标岗位"],
          ["范围", "公司范围与项目偏好"],
          ["模式", modeLabel],
        ]}
      >
        {isRewrite ? (
          <Field label="待改写经历" helper="请在这里粘贴本次要改写的完整项目/实习/课程经历；系统只根据当前显式提供的经历改写。">
            <TextArea
              placeholder="粘贴一段完整经历，包含背景、技术栈、职责、关键工作和成果"
              value={experienceText}
              onChange={(event) => onExperienceTextChange(event.target.value)}
            />
          </Field>
        ) : null}
      </RunPanel>

      {runState === "idle" || runState === "needs_input" || runState === "failed" ? (
        <WaitingState
          title={
            runState === "idle"
              ? isReadiness
                ? "诊断计划还没有运行"
                : isRewrite
                  ? "经历改写还没有运行"
                  : "已有项目分析还没有运行"
              : runState === "needs_input"
                ? "求职画像需要补充输入"
                : "求职画像本次运行失败"
          }
          description={
            runState === "idle"
              ? isReadiness
                ? "用户可以先保存设置，但系统不会自动开始诊断。点击上方按钮后才会提交任务。"
                : isRewrite
                ? "粘贴完整经历并点击运行后，页面才会展示改写结果和需要确认的事实边界。"
                  : "点击运行后，页面才会展示项目主推顺序、包装角度、证据缺口和面试讲法。"
              : "请根据上方错误提示补充材料或检查模型配置，然后重新点击运行按钮。"
          }
          items={
            isReadiness
              ? ["诊断计划会展示当前状态、关键卡点和 7/14/30 天行动计划。"]
              : isRewrite
                ? ["改写不会编造未发生的经历。", "技术指标、上线效果和个人贡献必须由用户确认后再使用。"]
                : ["已有项目分析只基于最新简历，不混入外部 GitHub project discovery 推荐。", "输出会聚焦项目顺序、证据缺口、补强路线和面试讲法。"]
          }
        />
      ) : null}

      {isActiveRunStatus(runState) ? (
        <RunningState
          title={isReadiness ? "正在生成诊断计划" : isRewrite ? "正在改写经历" : "正在分析已有项目"}
          envelope={envelope}
        />
      ) : null}

      {runState === "succeeded" && isReadiness && !readinessPlan ? (
        <WaitingState
          title="诊断计划已返回，但缺少可渲染结果"
          description="没有返回 readiness_plan 字段。"
          items={["请检查 Debug / artifacts。", "如果后端 contract 已变化，需要同步报告映射。"]}
        />
      ) : null}

      {runState === "succeeded" && isRewrite && !experienceRewrite ? (
        <WaitingState
          title="经历改写已返回，但缺少可渲染结果"
          description="没有返回 experience_rewrite 字段。"
          items={["请检查 Debug / artifacts。", "如果后端 contract 已变化，需要同步报告映射。"]}
        />
      ) : null}

      {runState === "succeeded" && isProjects && !projectAnalysis ? (
        <WaitingState
          title="已有项目分析已返回，但缺少可渲染结果"
          description="没有返回 project_analysis 字段。"
          items={["请检查 Debug / artifacts。", "如果后端 contract 已变化，需要同步报告映射。"]}
        />
      ) : null}

      {runState !== "succeeded" ? null : isReadiness && readinessPlan ? (
        <Panel>
          <SectionHeader
            title="诊断并生成计划"
            description="报告先描述当前状态，再给出可执行行动计划。"
            action={<StatusBadge status="succeeded" />}
          />
          <div className="grid gap-6 p-5 xl:grid-cols-[0.86fr_1.14fr]">
            <section className="grid content-start gap-5">
              <div>
                <h3 className="text-lg font-semibold leading-7 text-[var(--ink)]">
                  {readinessPlan.status}
                </h3>
                <p className="mt-2 text-sm leading-7 text-[var(--muted)]">
                  {readinessPlan.ready_to_apply}
                </p>
              </div>
              <div className="border-t border-[var(--border)] pt-5">
                <PlainList title="关键卡点" items={readinessPlan.key_blockers} tone="warning" />
              </div>
              <div className="border-t border-[var(--border)] pt-5">
                <PlainList title="优先动作" items={readinessPlan.priority_actions} />
              </div>
              <div className="border-t border-[var(--border)] pt-5">
                <PlainList title="风险边界" items={readinessPlan.risks} tone="warning" />
              </div>
            </section>
            <section className="rounded-xl border border-[var(--border)] bg-white p-4">
              <h3 className="text-base font-semibold text-[var(--ink)]">行动计划时间线</h3>
              <PlanTimeline
                groups={[
                  ["7 天计划", readinessPlan.seven_day_plan],
                  ["14 天计划", readinessPlan.fourteen_day_plan],
                  ["30 天计划", readinessPlan.thirty_day_plan],
                ]}
              />
            </section>
          </div>
        </Panel>
      ) : isRewrite && experienceRewrite ? (
        <Panel>
        <SectionHeader
          title="改写项目经历"
          description="只输入当前要改写的一段经历，输出可粘贴内容。"
          action={<StatusBadge status="succeeded" />}
        />
        <div className="grid gap-5 p-5 xl:grid-cols-[1.1fr_0.9fr]">
          <div className="rounded-xl border border-[var(--border)] bg-white p-4">
            <h3 className="text-sm font-semibold text-[var(--ink)]">可直接粘贴版本</h3>
            <ul className="mt-3 grid gap-3">
              {experienceRewrite.rewritten_bullets.map((item) => (
                <li key={item} className="border-b border-[var(--border)] pb-3 text-sm leading-7 text-[var(--ink)] last:border-b-0 last:pb-0">
                  {item}
                </li>
              ))}
            </ul>
            <div className="mt-5 border-t border-[var(--border)] pt-4">
              <PlainList title="改写说明" items={experienceRewrite.rewrite_notes} />
            </div>
          </div>
          <div className="rounded-xl border border-[oklch(0.76_0.11_70)] bg-[oklch(0.97_0.035_70)] p-4">
            <h3 className="text-sm font-semibold text-[oklch(0.34_0.08_70)]">确认后再使用</h3>
            <p className="mt-2 text-sm leading-6 text-[oklch(0.34_0.08_70)]">
              改写只负责重组表达。涉及技术指标、上线效果、业务结果和个人贡献时，需要以你的真实经历为准。
            </p>
            <div className="mt-4">
              <PlainList
                items={[...experienceRewrite.truth_checklist, ...experienceRewrite.uncertain_claims]}
                tone="warning"
              />
            </div>
          </div>
        </div>
        </Panel>
      ) : isProjects && projectAnalysis ? (
        <Panel>
          <SectionHeader
            title="已有项目分析"
            description="只基于设置中的最新简历分析已有项目，不混入外部项目推荐。"
            action={<StatusBadge status="succeeded" />}
          />
          <div className="grid gap-5 p-5 xl:grid-cols-[0.8fr_1.2fr]">
            <section className="rounded-xl border border-[var(--border)] bg-white p-4">
              <PlainList title="主推顺序" items={projectAnalysis.recommended_order} />
              <div className="mt-5 border-t border-[var(--border)] pt-4">
                <PlainList title="整体风险" items={projectAnalysis.overall_risks} tone="warning" />
              </div>
            </section>
            <section className="grid gap-4">
              {projectAnalysis.project_cards.map((project) => (
                <article key={project.project_name} className="rounded-xl border border-[var(--border)] bg-white p-4">
                  <h3 className="text-base font-semibold text-[var(--ink)]">{project.project_name}</h3>
                  <p className="mt-2 text-sm leading-6 text-[var(--muted)]">{project.packaging_angle}</p>
                  <DetailRows
                    items={[
                      ["当前证据", project.current_evidence.join("；")],
                      ["证据缺口", project.evidence_gaps.join("；")],
                      ["补强路线", project.upgrade_plan.join("；")],
                      ["面试讲法", project.interview_talk_track],
                      ["风险", project.risk],
                    ]}
                  />
                </article>
              ))}
            </section>
          </div>
        </Panel>
      ) : null}
    </div>
  );
}

function InterviewView({
  envelope,
  mode,
  runState,
  conversations,
  activeConversationId,
  followUps,
  onNewConversation,
  onSelectConversation,
  onRun,
  onCancel,
  onFollowUp,
}: {
  envelope: ApiEnvelope<InterviewReportData>;
  mode: InterviewMode;
  runState: TaskRunState;
  conversations: InterviewConversation[];
  activeConversationId: string;
  followUps: FollowUpMessage[];
  onNewConversation: () => void;
  onSelectConversation: (conversationId: string) => void;
  onRun: () => void;
  onCancel: () => void;
  onFollowUp: (question: string) => void;
}) {
  const data = envelope.data;
  const isMockInterview = mode === "mock";
  const [followUpDraft, setFollowUpDraft] = useState("");
  const hasActiveFollowUp = followUps.some((item) => isActiveRunStatus(item.status));
  const canSendFollowUp = runState === "succeeded" && !hasActiveFollowUp && followUpDraft.trim().length > 0;
  const submitFollowUp = () => {
    const question = followUpDraft.trim();
    if (!question || runState !== "succeeded") return;
    onFollowUp(question);
    setFollowUpDraft("");
  };
  return (
    <Panel className="overflow-hidden">
      <div className="grid min-h-[680px] lg:grid-cols-[280px_1fr]">
        <aside className="border-b border-[var(--border)] bg-[var(--surface)] p-4 lg:border-b-0 lg:border-r">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-sm font-semibold text-[var(--ink)]">历史对话</h2>
            <SecondaryButton className="min-h-8 px-3" type="button" onClick={onNewConversation}>
              新对话
            </SecondaryButton>
          </div>
          <div className="mt-4 grid gap-2">
            {conversations.map((conversation) => (
              <ConversationItem
                key={conversation.id}
                active={conversation.id === activeConversationId}
                title={conversation.title}
                meta={
                  conversation.id === activeConversationId
                    ? runState === "succeeded"
                      ? `${followUps.length} 条追问 · 当前会话`
                      : "当前会话"
                    : new Date(conversation.createdAt).getTime() === 0
                      ? "默认会话"
                      : new Date(conversation.createdAt).toLocaleString("zh-CN")
                }
                onClick={() => onSelectConversation(conversation.id)}
              />
            ))}
          </div>
        </aside>

        <section className="flex min-w-0 flex-col bg-white">
          <div className="border-b border-[var(--border)] px-5 py-4">
            <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
              <div className="min-w-0">
                <h2 className="text-base font-semibold leading-tight text-[var(--ink)]">
                  {isMockInterview ? "模拟面试工作区" : "知识点问答工作区"}
                </h2>
                <p className="mt-1 text-sm leading-6 text-[var(--muted)]">
                  {isMockInterview
                    ? "基于设置中的简历和目标岗位，模拟面试官追问、参考回答和复盘反馈。"
                    : "概念讲义、工程细节和继续追问都在这里完成。"}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <StatusBadge status={statusForRunState(runState)} />
                {isActiveRunStatus(runState) && envelope.run_id ? (
                  <SecondaryButton
                    className="min-h-10"
                    disabled={runState === "cancelling"}
                    type="button"
                    onClick={onCancel}
                  >
                    {runState === "cancelling" ? "取消中" : "取消运行"}
                  </SecondaryButton>
                ) : null}
                <PrimaryButton
                  className="min-h-10"
                  disabled={isActiveRunStatus(runState)}
                  type="button"
                  onClick={onRun}
                >
                  {isActiveRunStatus(runState)
                    ? runState === "queued"
                      ? "已排队"
                      : runState === "cancelling"
                        ? "取消中"
                        : "正在生成"
                    : isMockInterview
                      ? "开始模拟面试"
                      : "开始知识问答"}
                </PrimaryButton>
              </div>
            </div>
          </div>

          <div className="flex-1 overflow-y-auto bg-[var(--surface-raised)] px-4 py-5 md:px-6">
            <div className="mx-auto grid max-w-[860px] gap-5">
              {envelope.error ? <InlineError error={envelope.error} /> : null}
              {runState === "idle" || runState === "needs_input" || runState === "failed" ? (
                <ChatEmptyState
                  title={
                    runState === "idle"
                      ? isMockInterview
                        ? "模拟面试还没有开始"
                        : "知识点问答还没有开始"
                      : runState === "needs_input"
                        ? "面试准备需要补充输入"
                        : "面试准备本次运行失败"
                  }
                  description={
                    runState === "idle"
                      ? isMockInterview
                        ? "点击开始模拟面试后，系统会读取设置中的简历和目标岗位，生成一轮完整面试官追问。"
                        : "点击开始知识问答后，系统会围绕设置中的主题生成一轮详细讲解，并保留继续追问入口。"
                      : "请根据错误提示补充 topic、简历或模型配置，然后重新点击运行按钮。"
                  }
                />
              ) : null}
              {isActiveRunStatus(runState) ? (
                <ChatMessage role="assistant" title="正在生成回答">
                  <p className="text-sm leading-7 text-[var(--muted)]">
                    {runState === "queued"
                      ? "任务已进入队列，正在等待空闲执行位。期间可以继续在下方输入框编辑追问内容。"
                      : runState === "cancelling"
                        ? "正在提交取消请求；后端会释放当前执行位，已进入模型调用的后台线程返回后也不会发布结果。"
                        : "正在整理上下文、生成回答并校验结构。请耐心等待，期间可以继续在下方输入框编辑追问内容。"}
                  </p>
                </ChatMessage>
              ) : null}
              {runState === "succeeded" ? (
                !data ? (
                  <ChatEmptyState
                    title="面试准备已返回，但没有可渲染数据"
                    description="没有返回 questions 或 concept_sections，请检查 Debug / artifacts。"
                  />
                ) : isMockInterview ? (
                  <MockInterviewConversation data={data} />
                ) : (
                  <KnowledgeConversation data={data} />
                )
              ) : null}
              {followUps.map((item) => (
                <div key={item.id} className="grid gap-5">
                  <ChatMessage role="user" title="继续追问">
                    <p className="whitespace-pre-wrap text-sm leading-7 text-[var(--ink)]">
                      {item.question}
                    </p>
                  </ChatMessage>
                  <ChatMessage role="assistant" title="追问已收到">
                    {isActiveRunStatus(item.status) ? (
                      <p className="text-sm leading-7 text-[var(--muted)]">
                        {item.status === "queued"
                          ? "追问已进入队列，正在等待空闲执行位。"
                          : item.status === "cancelling"
                            ? "追问正在取消中。"
                            : "正在调用模型生成追问回答。"}
                      </p>
                    ) : item.envelope?.error ? (
                      <InlineError error={item.envelope.error} />
                    ) : item.envelope?.data ? (
                      isMockInterview ? (
                        <MockInterviewConversation data={item.envelope.data} compact />
                      ) : (
                        <KnowledgeConversation data={item.envelope.data} prompt={item.question} compact />
                      )
                    ) : (
                      <p className="text-sm leading-7 text-[var(--muted)]">
                        {item.error ?? "追问没有返回可渲染内容，请稍后重试。"}
                      </p>
                    )}
                  </ChatMessage>
                </div>
              ))}
            </div>
          </div>

          <div className="border-t border-[var(--border)] bg-white p-4 md:p-5">
            <div className="mx-auto max-w-[860px]">
              <Field label="继续追问">
                <TextArea
                  className="min-h-24"
                  value={followUpDraft}
                  onChange={(event) => setFollowUpDraft(event.target.value)}
                  onKeyDown={(event) => {
                    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
                      event.preventDefault();
                      submitFollowUp();
                    }
                  }}
                  placeholder={
                    isMockInterview
                      ? "例如：请继续追问我在项目中如何处理失败恢复"
                      : "例如：请用一个真实项目例子解释 Memory 和 vector database 的区别"
                  }
                />
              </Field>
              <div className="mt-3 flex justify-end">
                <PrimaryButton disabled={!canSendFollowUp} type="button" onClick={submitFollowUp}>
                  <Brain size={17} />
                  {hasActiveFollowUp ? "生成中" : "发送"}
                </PrimaryButton>
              </div>
            </div>
          </div>
        </section>
      </div>
    </Panel>
  );
}

function HistoryView({
  runs,
  loadState,
  error,
  actionState,
  rerunConfirmation,
  requireRerunConfirmation,
  onRefresh,
  onCancel,
  onDelete,
  onExport,
  onRequestRerun,
  onUpdateRerunConfirmation,
  onCancelRerunConfirmation,
  onRerun,
}: {
  runs: HistoryRun[];
  loadState: HistoryLoadState;
  error: string | null;
  actionState: HistoryActionState;
  rerunConfirmation: RerunConfirmation | null;
  requireRerunConfirmation: boolean;
  onRefresh: () => void;
  onCancel: (runId: string) => void;
  onDelete: (runId: string) => void;
  onExport: () => void;
  onRequestRerun: (run: HistoryRun) => void;
  onUpdateRerunConfirmation: (confirmation: RerunConfirmation | null) => void;
  onCancelRerunConfirmation: () => void;
  onRerun: (runId: string) => void;
}) {
  const canConfirmRerun = Boolean(
    rerunConfirmation?.confirmedFreshInputs &&
      rerunConfirmation.confirmedProvider &&
      rerunConfirmation.confirmedPrivacy,
  );
  return (
    <Panel>
      <SectionHeader
        title="最近运行"
        description="仅展示当前浏览器匿名会话可见的 run metadata 和 artifact 索引；线上 demo 不提供账号历史或跨设备同步，并会按 TTL 自动清理。"
        action={
          <div className="flex flex-wrap gap-2">
            <SecondaryButton
              type="button"
              disabled={actionState.busyRunId === "export"}
              onClick={onExport}
            >
              <DownloadSimple size={17} />
              导出本次记录
            </SecondaryButton>
            <SecondaryButton type="button" onClick={onRefresh}>
              <ClockCounterClockwise size={17} />
              刷新
            </SecondaryButton>
          </div>
        }
      />
      {actionState.message ? (
        <div className="px-5 pt-5">
          <div className="rounded-xl border border-[oklch(0.74_0.08_155)] bg-[oklch(0.96_0.025_155)] p-4 text-sm leading-6 text-[oklch(0.3_0.08_155)]">
            {actionState.message}
          </div>
        </div>
      ) : null}
      {actionState.error ? (
        <div className="px-5 pt-5">
          <InlineError
            error={{
              code: "history_action_failed",
              message: actionState.error,
              retryable: true,
              safe_to_show: true,
              next_action: "请确认该 run 状态允许当前操作，并刷新最近运行列表。",
            }}
          />
        </div>
      ) : null}
      {error ? (
        <div className="px-5 pt-5">
          <InlineError
            error={{
              code: "history_load_failed",
              message: error,
              retryable: true,
              safe_to_show: true,
              next_action: "请确认后端已启动，并刷新最近运行列表。",
            }}
          />
        </div>
      ) : null}
      {rerunConfirmation ? (
        <div className="px-5 pt-5">
          <div className="rounded-xl border border-[var(--border)] bg-white p-4">
            <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
              <div className="min-w-0">
                <h3 className="text-sm font-semibold text-[var(--ink)]">确认后重新运行</h3>
                <p className="mt-1 max-w-[72ch] text-sm leading-6 text-[var(--muted)]">
                  将基于本次会话 run 的安全 request snapshot 创建新任务。默认隐私模式不会保存 raw text 或 session API key；
                  如果后端提示缺输入，请回到对应模块用当前设置重新运行。
                </p>
                <p className="mt-2 text-xs leading-5 text-[var(--muted)]">
                  {rerunConfirmation.run.run_id} · {rerunConfirmation.run.module} ·{" "}
                  {rerunConfirmation.run.mode ?? "default"}
                </p>
              </div>
              <div className="flex shrink-0 flex-wrap gap-2">
                <SecondaryButton type="button" onClick={onCancelRerunConfirmation}>
                  取消
                </SecondaryButton>
                <PrimaryButton
                  type="button"
                  disabled={!canConfirmRerun || actionState.busyRunId === rerunConfirmation.run.run_id}
                  onClick={() => onRerun(rerunConfirmation.run.run_id)}
                >
                  确认重新运行
                </PrimaryButton>
              </div>
            </div>
            <div className="mt-4 grid gap-2 md:grid-cols-3">
              <ConfirmCheck
                checked={rerunConfirmation.confirmedFreshInputs}
                label="已确认输入来源"
                description="当前设置或上传文件仍是本次要使用的材料。"
                onChange={(checked) =>
                  onUpdateRerunConfirmation({
                    ...rerunConfirmation,
                    confirmedFreshInputs: checked,
                  })
                }
              />
              <ConfirmCheck
                checked={rerunConfirmation.confirmedProvider}
                label="已确认模型配置"
                description="provider/model/API key 或环境变量已准备好。"
                onChange={(checked) =>
                  onUpdateRerunConfirmation({
                    ...rerunConfirmation,
                    confirmedProvider: checked,
                  })
                }
              />
              <ConfirmCheck
                checked={rerunConfirmation.confirmedPrivacy}
                label="已确认隐私设置"
                description="理解重新运行不会复用未保存的 raw text 或 session key。"
                onChange={(checked) =>
                  onUpdateRerunConfirmation({
                    ...rerunConfirmation,
                    confirmedPrivacy: checked,
                  })
                }
              />
            </div>
          </div>
        </div>
      ) : null}
      <div className="overflow-x-auto p-5">
        {loadState === "loading" ? (
          <div className="rounded-xl border border-[var(--border)] bg-white p-5 text-sm leading-6 text-[var(--muted)]">
            正在读取当前浏览器会话的最近运行。
          </div>
        ) : runs.length === 0 ? (
          <div className="rounded-xl border border-dashed border-[var(--border)] bg-white p-6 text-center">
            <ClockCounterClockwise className="mx-auto text-[var(--accent)]" size={28} weight="bold" />
            <h3 className="mt-3 text-base font-semibold text-[var(--ink)]">当前浏览器还没有运行记录</h3>
            <p className="mx-auto mt-2 max-w-[58ch] text-sm leading-6 text-[var(--muted)]">
              进入项目研究、求职画像或面试准备点击运行后，这里会显示当前浏览器匿名会话的最近 10 次运行；demo 记录会按 TTL 自动清理。
            </p>
          </div>
        ) : (
        <table className="w-full min-w-[1040px] border-collapse text-left text-sm">
          <thead className="text-xs font-semibold text-[var(--muted)]">
            <tr className="border-b border-[var(--border)]">
              <th className="py-3 pr-4">Run</th>
              <th className="py-3 pr-4">模块</th>
              <th className="py-3 pr-4">Mode</th>
              <th className="py-3 pr-4">状态</th>
              <th className="py-3 pr-4">目标岗位</th>
              <th className="py-3 pr-4">模型</th>
              <th className="py-3 pr-4">Artifacts</th>
              <th className="py-3 pr-4">Raw inputs</th>
              <th className="py-3 pr-4">操作</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((run) => {
              const isActive = isActiveRunStatus(run.status);
              const isBusy = actionState.busyRunId === run.run_id;
              return (
                <tr key={run.run_id} className="border-b border-[var(--border)] last:border-b-0">
                  <td className="py-3 pr-4 font-medium text-[var(--ink)]">{run.run_id}</td>
                  <td className="py-3 pr-4 text-[var(--muted)]">{run.module}</td>
                  <td className="py-3 pr-4 text-[var(--muted)]">{run.mode ?? "default"}</td>
                  <td className="py-3 pr-4">
                    <StatusBadge status={run.status} />
                  </td>
                  <td className="py-3 pr-4 text-[var(--muted)]">{run.target_role}</td>
                  <td className="py-3 pr-4 text-[var(--muted)]">
                    {run.provider} / {run.model}
                  </td>
                  <td className="py-3 pr-4 text-[var(--muted)]">{run.artifacts}</td>
                  <td className="py-3 pr-4 text-[var(--muted)]">
                    {run.raw_inputs_saved ? "saved" : "not saved"}
                  </td>
                  <td className="py-3 pr-4">
                    <div className="flex flex-wrap gap-2">
                      {isActive ? (
                        <SecondaryButton
                          className="min-h-8 px-3 text-xs"
                          type="button"
                          disabled={isBusy}
                          onClick={() => onCancel(run.run_id)}
                        >
                          取消
                        </SecondaryButton>
                      ) : null}
                      <SecondaryButton
                        className="min-h-8 px-3 text-xs"
                        type="button"
                        disabled={isBusy || isActive}
                        onClick={() => onRequestRerun(run)}
                      >
                        {requireRerunConfirmation ? "重新运行..." : "重新运行"}
                      </SecondaryButton>
                      <SecondaryButton
                        className="min-h-8 px-3 text-xs"
                        type="button"
                        disabled={isBusy || isActive}
                        onClick={() => onDelete(run.run_id)}
                      >
                        删除
                      </SecondaryButton>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        )}
      </div>
    </Panel>
  );
}

function ConfirmCheck({
  checked,
  label,
  description,
  onChange,
}: {
  checked: boolean;
  label: string;
  description: string;
  onChange: (checked: boolean) => void;
}) {
  return (
    <label className="flex items-start gap-3 rounded-lg border border-[var(--border)] bg-[var(--surface-raised)] p-3">
      <input
        className="mt-1 size-4 accent-[var(--primary)]"
        type="checkbox"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
      />
      <span className="min-w-0">
        <span className="block text-sm font-semibold text-[var(--ink)]">{label}</span>
        <span className="mt-1 block text-xs leading-5 text-[var(--muted)]">{description}</span>
      </span>
    </label>
  );
}

function SettingsView({
  settings,
  saveState,
  saveError,
  uploadStates,
  uploadErrors,
  cleanupState,
  cleanupOlderThanHours,
  cleanupMessage,
  cleanupError,
  uploadListState,
  uploadListError,
  secretAction,
  llmValidation,
  uploadedFiles,
  providerOptions,
  onChange,
  onSave,
  onUploadFile,
  onRemoveUpload,
  onCleanupUploads,
  onCleanupOlderThanHoursChange,
  onRefreshUploads,
  onDeleteUploadedFile,
  onUseUploadedFile,
  onRefreshLocalSecrets,
  onSaveLocalSecret,
  onDeleteLocalSecret,
  onValidateLlm,
}: {
  settings: SettingsFormState;
  saveState: SettingsSaveState;
  saveError: string | null;
  uploadStates: Record<UploadField, UploadState>;
  uploadErrors: Record<UploadField, string | null>;
  cleanupState: CleanupState;
  cleanupOlderThanHours: string;
  cleanupMessage: string | null;
  cleanupError: string | null;
  uploadListState: UploadListState;
  uploadListError: string | null;
  secretAction: SecretActionState;
  llmValidation: LLMValidationState;
  uploadedFiles: UploadedFileSummary[];
  providerOptions: string[];
  onChange: (settings: SettingsFormState) => void;
  onSave: () => void;
  onUploadFile: (field: UploadField, file: File | null) => void;
  onRemoveUpload: (field: UploadField) => void;
  onCleanupUploads: () => void;
  onCleanupOlderThanHoursChange: (value: string) => void;
  onRefreshUploads: () => void;
  onDeleteUploadedFile: (fileId: string) => void;
  onUseUploadedFile: (field: UploadField, file: UploadedFileSummary) => void;
  onRefreshLocalSecrets: () => void;
  onSaveLocalSecret: () => void;
  onDeleteLocalSecret: () => void;
  onValidateLlm: () => void;
}) {
  const update = <Key extends keyof SettingsFormState>(key: Key, value: SettingsFormState[Key]) => {
    onChange({ ...settings, [key]: value });
  };
  const isSaving = saveState === "saving" || saveState === "loading";
  const apiKeyStatus = settingsApiKeyStatus(settings);
  return (
    <div className="grid gap-5">
      <Panel>
        <SectionHeader
          title="全局材料与目标"
          description="JD、简历、目标岗位、项目偏好和时间预算集中放在这里。项目研究、求职画像和面试准备默认读取同一份上下文。"
          action={
            <PrimaryButton disabled={isSaving} type="button" onClick={onSave}>
              <ShieldCheck size={17} />
              {saveState === "saving" ? "正在保存" : saveState === "loading" ? "正在读取" : "保存全局设置"}
            </PrimaryButton>
          }
        />
        {saveError ? (
          <div className="px-5 pt-5">
            <InlineError
              error={{
                code: "settings_save_failed",
                message: saveError,
                retryable: true,
                safe_to_show: true,
                next_action: "请确认 FastAPI 后端已启动后重试保存。",
              }}
            />
          </div>
        ) : null}
        {saveState === "saved" ? (
          <div className="px-5 pt-5">
            <div className="rounded-xl border border-[oklch(0.74_0.08_155)] bg-[oklch(0.96_0.025_155)] p-4 text-sm font-medium text-[oklch(0.3_0.08_155)]">
              设置已保存。项目研究、求职画像和面试准备仍需在各自页面点击运行按钮才会启动工作流。
            </div>
          </div>
        ) : null}
        <div className="grid gap-4 p-5 xl:grid-cols-3">
          <Field label="目标岗位">
            <TextInput
              placeholder="填写本次求职目标岗位"
              value={settings.targetRole}
              onChange={(event) => update("targetRole", event.target.value)}
            />
          </Field>
          <Field label="公司 / 岗位范围">
            <TextInput
              placeholder="例如：中国互联网/AI、北美 AI infra"
              value={settings.companyScope}
              onChange={(event) => update("companyScope", event.target.value)}
            />
          </Field>
          <Field label="时间预算">
            <TextInput
              placeholder="例如：3 天、2 周、一个周末"
              value={settings.timeBudget}
              onChange={(event) => update("timeBudget", event.target.value)}
            />
          </Field>
          <Field label="运行深度">
            <select
              className="min-h-10 rounded-lg border border-[var(--border)] bg-white px-3 text-sm"
              value={settings.runDepth}
              onChange={(event) => update("runDepth", event.target.value)}
            >
              <option value="smoke-test">smoke-test</option>
              <option value="standard">standard</option>
              <option value="deep">deep</option>
            </select>
          </Field>
          <Field label="项目偏好">
            <TextInput
              placeholder="偏好的技术方向、项目形态或避开的方向"
              value={settings.tastePrefer}
              onChange={(event) => update("tastePrefer", event.target.value)}
            />
          </Field>
          <Field label="避免方向">
            <TextInput
              placeholder="例如：纯前端、重训练、过大系统"
              value={settings.tasteAvoid}
              onChange={(event) => update("tasteAvoid", event.target.value)}
            />
          </Field>
          <Field label="JD 输入" helper="可上传 .txt/.md/.pdf/.docx 文件，或直接粘贴文本；默认隐私模式只保存上传 file_id，不保存粘贴原文。">
            <UploadControl
              field="jd"
              accept=".txt,.md,.pdf,.docx"
              upload={settings.jdUpload}
              uploadState={uploadStates.jd}
              error={uploadErrors.jd}
              onUpload={onUploadFile}
              onRemove={onRemoveUpload}
            />
            <TextArea
              placeholder="粘贴 JD 正文或摘要"
              value={settings.jdText}
              onChange={(event) => update("jdText", event.target.value)}
            />
          </Field>
          <Field label="简历输入" helper="支持 .txt/.md/.pdf/.docx；解析前默认脱敏邮箱和手机号，最近运行记录默认不保存原文。">
            <UploadControl
              field="resume"
              accept=".txt,.md,.pdf,.docx"
              upload={settings.resumeUpload}
              uploadState={uploadStates.resume}
              error={uploadErrors.resume}
              onUpload={onUploadFile}
              onRemove={onRemoveUpload}
            />
            <TextArea
              placeholder="粘贴简历正文、摘要，或选择上传文件"
              value={settings.resumeText}
              onChange={(event) => update("resumeText", event.target.value)}
            />
          </Field>
          <div className="grid gap-4">
            <Field label="面试主题 / 知识点" helper="知识点问答读取这里的主题；模拟面试默认读取设置中的简历和目标岗位。">
              <TextInput
                placeholder="例如：Memory 与 vector database"
                value={settings.interviewTopic}
                onChange={(event) => update("interviewTopic", event.target.value)}
              />
            </Field>
            <Field label="面试问题数量">
              <TextInput
                inputMode="numeric"
                placeholder="例如：5"
                value={settings.interviewQuestions}
                onChange={(event) => update("interviewQuestions", event.target.value)}
              />
            </Field>
            <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4">
              <div className="flex flex-col gap-3">
                <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 text-sm font-semibold text-[var(--ink)]">
                      <ShieldCheck size={18} />
                      本地上传文件
                    </div>
                    <p className="mt-2 text-sm leading-6 text-[var(--muted)]">
                      上传文件保存在本地 `.career-agent/uploads`，列表只显示 metadata，不读取或展示文件正文。
                    </p>
                  </div>
                  <SecondaryButton
                    className="min-h-9 shrink-0 px-3 text-xs"
                    disabled={uploadListState === "loading"}
                    type="button"
                    onClick={onRefreshUploads}
                  >
                    {uploadListState === "loading" ? "正在刷新" : "刷新列表"}
                  </SecondaryButton>
                </div>
                <div className="rounded-lg border border-[var(--border)] bg-white">
                  {uploadedFiles.length ? (
                    <div className="divide-y divide-[var(--border)]">
                      {uploadedFiles.map((file) => (
                        <div
                          className="flex flex-col gap-3 px-3 py-3 md:flex-row md:items-center md:justify-between"
                          key={file.file_id}
                        >
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2">
                              <div className="truncate text-sm font-semibold text-[var(--ink)]">{file.filename}</div>
                              {uploadedFileUsageLabels(file, settings).map((label) => (
                                <span
                                  className="rounded-full border border-[oklch(0.72_0.06_210)] bg-[oklch(0.96_0.018_210)] px-2 py-0.5 text-[11px] font-semibold text-[oklch(0.32_0.08_210)]"
                                  key={label}
                                >
                                  {label}
                                </span>
                              ))}
                            </div>
                            <div className="mt-1 break-all text-xs leading-5 text-[var(--muted)]">
                              {uploadedFileMetaText(file)}
                            </div>
                          </div>
                          <div className="flex shrink-0 flex-wrap gap-2">
                            <SecondaryButton
                              className="min-h-8 px-3 text-xs"
                              disabled={uploadListState === "loading"}
                              type="button"
                              onClick={() => onUseUploadedFile("jd", file)}
                            >
                              用作 JD
                            </SecondaryButton>
                            <SecondaryButton
                              className="min-h-8 px-3 text-xs"
                              disabled={uploadListState === "loading"}
                              type="button"
                              onClick={() => onUseUploadedFile("resume", file)}
                            >
                              用作简历
                            </SecondaryButton>
                            <SecondaryButton
                              className="min-h-8 px-3 text-xs"
                              disabled={uploadListState === "loading"}
                              type="button"
                              onClick={() => onDeleteUploadedFile(file.file_id)}
                            >
                              删除
                            </SecondaryButton>
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="px-3 py-3 text-sm leading-6 text-[var(--muted)]">
                      当前没有本地上传文件。选择 JD 或简历文件后会显示在这里。
                    </p>
                  )}
                </div>
                <div className="flex flex-col gap-2 md:flex-row md:items-center">
                  <select
                    className="min-h-9 rounded-lg border border-[var(--border)] bg-white px-3 text-xs font-semibold text-[var(--ink)]"
                    value={cleanupOlderThanHours}
                    onChange={(event) => onCleanupOlderThanHoursChange(event.target.value)}
                  >
                    <option value="24">保留最近 24 小时</option>
                    <option value="72">保留最近 3 天</option>
                    <option value="168">保留最近 7 天</option>
                  </select>
                  <SecondaryButton
                    className="min-h-9 w-fit px-3 text-xs"
                    disabled={cleanupState === "running"}
                    type="button"
                    onClick={onCleanupUploads}
                  >
                    {cleanupState === "running" ? "正在清理" : "清理更早上传"}
                  </SecondaryButton>
                </div>
                {cleanupMessage ? (
                  <p className="text-sm leading-6 text-[oklch(0.34_0.09_155)]">{cleanupMessage}</p>
                ) : null}
                {cleanupError ? (
                  <p className="text-sm leading-6 text-[oklch(0.36_0.13_28)]">{cleanupError}</p>
                ) : null}
                {uploadListError ? (
                  <p className="text-sm leading-6 text-[oklch(0.36_0.13_28)]">{uploadListError}</p>
                ) : null}
              </div>
            </div>
          </div>
        </div>
      </Panel>

      <Panel>
        <SectionHeader title="Provider 设置" description="Provider、model 和 base URL 可保存；API key 只作为本次浏览器会话 secret 使用。" />
        <div className="grid gap-4 p-5 md:grid-cols-2">
          <Field label="Provider">
            <select
              className="min-h-10 rounded-lg border border-[var(--border)] bg-white px-3 text-sm"
              value={settings.provider}
              onChange={(event) => update("provider", event.target.value)}
            >
              <option disabled value="">
                选择 provider
              </option>
              {providerOptions.map((provider) => (
                <option key={provider} value={provider}>
                  {provider}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Model">
            <TextInput
              placeholder="填写所选 provider 的模型名"
              value={settings.model}
              onChange={(event) => update("model", event.target.value)}
            />
          </Field>
          <Field label="Base URL" helper="默认即可；本地模型或 custom OpenAI-compatible provider 可填写。">
            <TextInput
              placeholder="http://localhost:1234/v1"
              value={settings.baseUrl}
              onChange={(event) => update("baseUrl", event.target.value)}
            />
          </Field>
          <Field label="Timeout seconds" helper="单次 LLM/provider 请求超时时间。">
            <TextInput
              inputMode="decimal"
              placeholder="180"
              value={settings.llmTimeout}
              onChange={(event) => update("llmTimeout", event.target.value)}
            />
          </Field>
          <Field label="API Key" helper="填写时仅随本次浏览器请求发送，不写入设置上下文。">
            <TextInput
              placeholder="sk-..."
              type="password"
              value={settings.apiKey}
              onChange={(event) => update("apiKey", event.target.value)}
            />
          </Field>
          <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4 md:col-span-2">
            <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
              <div className="min-w-0">
                <div className="flex items-center gap-2 text-sm font-semibold text-[var(--ink)]">
                  <LockKey size={18} />
                  {apiKeyStatus.label}
                </div>
                <p className="mt-2 max-w-[72ch] text-sm leading-6 text-[var(--muted)]">
                  {apiKeyStatus.detail}
                </p>
              </div>
              <SecondaryButton
                className="min-h-9 shrink-0 px-3 text-xs"
                disabled={llmValidation.state === "validating"}
                type="button"
                onClick={onValidateLlm}
              >
                {llmValidation.state === "validating" ? "正在验证" : "验证 API"}
              </SecondaryButton>
              <SecondaryButton
                className="min-h-9 shrink-0 px-3 text-xs"
                disabled={!apiKeyStatus.hasSessionKey}
                type="button"
                onClick={() => update("apiKey", "")}
              >
                清除本次会话 key
              </SecondaryButton>
            </div>
            {llmValidation.message ? (
              <p className="mt-3 text-sm leading-6 text-[oklch(0.34_0.09_155)]">
                {llmValidation.message}
              </p>
            ) : null}
            {llmValidation.error ? (
              <p className="mt-3 text-sm leading-6 text-[oklch(0.36_0.13_28)]">
                {llmValidation.error}
              </p>
            ) : null}
          </div>
          <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4 md:col-span-2">
            <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
              <div className="min-w-0">
                <div className="flex items-center gap-2 text-sm font-semibold text-[var(--ink)]">
                  <ShieldCheck size={18} />
                  本地 secret store
                </div>
                <p className="mt-2 max-w-[72ch] text-sm leading-6 text-[var(--muted)]">
                  将当前会话 key 保存到后端本地 `.career-agent/web-secrets.json`，文件权限为 0600；运行时可选择
                  local_secret_store，不会写入设置上下文、最近运行记录或 API 响应。
                </p>
                <p className="mt-2 text-sm leading-6 text-[var(--muted)]">
                  当前 provider：
                  <span className="font-semibold text-[var(--ink)]">{settings.provider || "未选择"}</span>
                  {" · "}
                  {apiKeyStatus.hasLocalSecret ? "已保存本地 key" : "未保存本地 key"}
                </p>
                {secretAction.message ? (
                  <p className="mt-2 text-sm leading-6 text-[oklch(0.34_0.09_155)]">{secretAction.message}</p>
                ) : null}
                {secretAction.error ? (
                  <p className="mt-2 text-sm leading-6 text-[oklch(0.36_0.13_28)]">{secretAction.error}</p>
                ) : null}
              </div>
              <div className="flex shrink-0 flex-wrap gap-2">
                <SecondaryButton
                  className="min-h-9 px-3 text-xs"
                  disabled={secretAction.state === "loading"}
                  type="button"
                  onClick={onRefreshLocalSecrets}
                >
                  {secretAction.state === "loading" ? "正在刷新" : "刷新"}
                </SecondaryButton>
                <SecondaryButton
                  className="min-h-9 px-3 text-xs"
                  disabled={!settings.provider.trim() || !settings.apiKey.trim() || secretAction.state === "saving"}
                  type="button"
                  onClick={onSaveLocalSecret}
                >
                  {secretAction.state === "saving" ? "正在保存" : "保存到本地"}
                </SecondaryButton>
                <SecondaryButton
                  className="min-h-9 px-3 text-xs"
                  disabled={!settings.provider.trim() || !apiKeyStatus.hasLocalSecret || secretAction.state === "deleting"}
                  type="button"
                  onClick={onDeleteLocalSecret}
                >
                  {secretAction.state === "deleting" ? "正在清除" : "清除本地 key"}
                </SecondaryButton>
              </div>
            </div>
          </div>
        </div>
      </Panel>

      <Panel>
        <SectionHeader title="隐私默认值" description="默认保护简历、JD、最近运行记录和重新运行行为。" />
        <div className="grid gap-3 p-5">
          <ToggleRow
            title="PII redaction"
            description="解析简历/JD 前默认脱敏邮箱和手机号。"
            checked={settings.redactPii}
            onChange={(checked) => update("redactPii", checked)}
          />
          <ToggleRow
            title="Persist raw inputs"
            description="默认不保存原始 JD/resume；上传输入只保存 file_id，最近运行记录只保存 metadata 和 artifacts。"
            checked={settings.persistRawInputs}
            onChange={(checked) => update("persistRawInputs", checked)}
          />
          <ToggleRow
            title="重新运行前确认"
            description="重新运行前确认 key、输入来源和隐私设置。"
            checked={settings.requireRerunConfirmation}
            onChange={(checked) => update("requireRerunConfirmation", checked)}
          />
        </div>
      </Panel>
    </div>
  );
}

function UploadControl({
  field,
  accept,
  upload,
  uploadState,
  error,
  onUpload,
  onRemove,
}: {
  field: UploadField;
  accept: string;
  upload: UploadedInputState | null;
  uploadState: UploadState;
  error: string | null;
  onUpload: (field: UploadField, file: File | null) => void;
  onRemove: (field: UploadField) => void;
}) {
  const isBusy = uploadState === "uploading";
  const [isDragging, setIsDragging] = useState(false);
  const status = uploadStatusText(upload, isDragging ? "dragging" : uploadState);
  const acceptHint = accept.replaceAll(",", ", ");
  const handleDroppedFile = (files: FileList | null) => {
    onUpload(field, files?.[0] ?? null);
  };
  return (
    <div
      className={`rounded-lg border p-3 transition ${
        isDragging
          ? "border-[var(--primary)] bg-[oklch(0.97_0.025_28)]"
          : "border-[var(--border)] bg-[var(--surface)]"
      }`}
      onDragEnter={(event) => {
        event.preventDefault();
        if (!isBusy) setIsDragging(true);
      }}
      onDragOver={(event) => {
        event.preventDefault();
      }}
      onDragLeave={() => {
        setIsDragging(false);
      }}
      onDrop={(event) => {
        event.preventDefault();
        setIsDragging(false);
        if (!isBusy) handleDroppedFile(event.dataTransfer.files);
      }}
    >
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div className="min-w-0">
          <div className="text-sm font-semibold text-[var(--ink)]">
            {status.title}
          </div>
          <div className="mt-1 text-xs leading-5 text-[var(--muted)]">
            {status.detail}
          </div>
          <div className="mt-1 text-xs leading-5 text-[var(--muted)]">
            支持拖拽或选择：{acceptHint}
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap gap-2">
          <label className="inline-flex min-h-9 cursor-pointer items-center justify-center rounded-lg border border-[var(--border)] bg-white px-3 text-xs font-semibold text-[var(--ink)] transition hover:bg-[var(--surface-raised)]">
            {status.action}
            <input
              accept={accept}
              className="sr-only"
              disabled={isBusy}
              type="file"
              onChange={(event) => {
                onUpload(field, event.target.files?.[0] ?? null);
                event.currentTarget.value = "";
              }}
            />
          </label>
          {upload ? (
            <SecondaryButton
              className="min-h-9 px-3 text-xs"
              disabled={isBusy}
              type="button"
              onClick={() => onRemove(field)}
            >
              删除
            </SecondaryButton>
          ) : null}
        </div>
      </div>
      {error ? <p className="mt-2 text-xs leading-5 text-[var(--danger)]">{error}</p> : null}
    </div>
  );
}

function knowledgePromptFromData(data: InterviewReportData): string {
  const topics = (data.concept_sections ?? [])
    .map((section) => section.title?.trim())
    .filter((title): title is string => Boolean(title));
  if (topics.length) {
    return `请围绕 ${topics.slice(0, 3).join("、")} 做一轮详细讲解。`;
  }
  return "请围绕本次知识点做一轮详细讲解。";
}

function KnowledgeConversation({
  data,
  prompt,
  compact = false,
}: {
  data: InterviewReportData;
  prompt?: string;
  compact?: boolean;
}) {
  const promptText = prompt ?? knowledgePromptFromData(data);
  if (compact) {
    return <KnowledgeAnswerContent data={data} />;
  }
  return (
    <>
      {!compact ? (
        <ChatMessage role="user" title="我想搞懂这个知识点">
          <p className="text-sm leading-7 text-[var(--ink)]">{promptText}</p>
        </ChatMessage>
      ) : null}

      <ChatMessage role="assistant" title="知识点问答">
        <KnowledgeAnswerContent data={data} />
      </ChatMessage>
    </>
  );
}

function KnowledgeAnswerContent({ data }: { data: InterviewReportData }) {
  const conceptSections = data.concept_sections ?? [];
  const conceptMarkdown = data.concept_explainer_markdown?.trim();
  return (
    <div className="grid gap-7">
      {conceptSections.length ? (
        conceptSections.map((section) => (
          <section key={section.title} className="grid gap-2">
            <h3 className="text-base font-semibold text-[var(--ink)]">{section.title}</h3>
            <p className="text-sm leading-7 text-[var(--ink)]">{section.summary}</p>
            {section.details?.length ? (
              <div className="grid gap-2 text-sm leading-7 text-[var(--muted)]">
                {section.details.map((detail) => (
                  <p key={detail}>{detail}</p>
                ))}
              </div>
            ) : null}
            <PlainList title="工程要点" items={section.engineering_notes} />
          </section>
        ))
      ) : conceptMarkdown ? (
        <section className="grid gap-3">
          <h3 className="text-base font-semibold text-[var(--ink)]">知识点讲义</h3>
          <div className="max-w-[78ch] whitespace-pre-wrap text-sm leading-7 text-[var(--ink)]">
            {conceptMarkdown}
          </div>
        </section>
      ) : (
        <section className="grid gap-3">
          <h3 className="text-base font-semibold text-[var(--ink)]">本次讲义暂未返回结构化章节</h3>
          <p className="text-sm leading-7 text-[var(--muted)]">
            后端已返回面试问题。结构化讲义会在 concept_sections 映射补齐后显示在这里。
          </p>
          {data.questions.length ? (
            <PlainList title="可先围绕这些问题追问" items={data.questions.map((item) => item.question)} />
          ) : null}
        </section>
      )}
      <section className="border-t border-[var(--border)] pt-5">
        <PlainList
          title="可以继续追问"
          items={[
            "让模型换一种更基础的说法重新解释。",
            "要求给出一个项目中的实现例子。",
            "追问这个知识点在面试中常见的误区和边界。",
          ]}
        />
      </section>
    </div>
  );
}

function MockInterviewConversation({
  data,
  compact = false,
}: {
  data: InterviewReportData;
  compact?: boolean;
}) {
  if (compact) {
    return <MockInterviewAnswerContent data={data} />;
  }
  return (
    <>
      {!compact ? (
        <ChatMessage role="user" title="请根据我的简历模拟面试">
          <p className="text-sm leading-7 text-[var(--ink)]">
            基于设置中的简历、目标岗位和主项目，请站在面试官角度追问我可能被问到的问题。
          </p>
        </ChatMessage>
      ) : null}

      <ChatMessage role="assistant" title="模拟面试">
        <p className="text-sm leading-7 text-[var(--ink)]">
          我会优先围绕简历里最值得追问的项目、职责边界、工程取舍和风险意识提问。回答时请先讲事实，再讲取舍，最后补充你实际验证过的证据。
        </p>
        <div className="mt-6">
          <MockInterviewAnswerContent data={data} />
        </div>
      </ChatMessage>
    </>
  );
}

function MockInterviewAnswerContent({ data }: { data: InterviewReportData }) {
  const checklist = data.answer_checklist ?? [];
  return (
    <div className="grid gap-7">
      {data.questions.map((question, index) => (
        <section key={question.question} className="border-t border-[var(--border)] pt-5 first:border-t-0 first:pt-0">
          <div className="text-xs font-semibold text-[var(--muted)]">
            第 {index + 1} 题 · {question.topic}
          </div>
          <h3 className="mt-2 text-base font-semibold leading-7 text-[var(--ink)]">
            {question.question}
          </h3>
          <DetailRows
            items={[
              ["面试官想看", question.assessment],
              ["参考回答", question.answer],
              ["下一轮追问", question.follow_up],
              ["常见坑", question.pitfall],
            ]}
          />
        </section>
      ))}
      <section className="border-t border-[var(--border)] pt-5">
        <PlainList
          title="回答检查清单"
          items={checklist.length ? checklist : ["回答时先讲事实，再讲取舍，最后补充你实际验证过的证据。"]}
        />
      </section>
    </div>
  );
}

function ChatEmptyState({ title, description }: { title: string; description: string }) {
  return (
    <div className="rounded-xl border border-dashed border-[var(--border)] bg-white p-6 text-center">
      <div className="mx-auto grid size-11 place-items-center rounded-xl bg-[oklch(0.95_0.025_210)] text-[var(--accent)]">
        <Brain size={22} weight="bold" />
      </div>
      <h3 className="mt-4 text-base font-semibold text-[var(--ink)]">{title}</h3>
      <p className="mx-auto mt-2 max-w-[58ch] text-sm leading-6 text-[var(--muted)]">{description}</p>
    </div>
  );
}

function ChatMessage({
  role,
  title,
  children,
}: {
  role: "assistant" | "user";
  title: string;
  children: ReactNode;
}) {
  const isAssistant = role === "assistant";
  return (
    <article
      className={`rounded-xl border p-4 ${
        isAssistant
          ? "mr-auto w-full border-[var(--border)] bg-white"
          : "ml-auto max-w-[82%] border-[oklch(0.78_0.08_210)] bg-[oklch(0.97_0.018_210)]"
      }`}
    >
      <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-[var(--ink)]">
        <span className="grid size-8 place-items-center rounded-lg bg-white text-[var(--accent)]">
          {isAssistant ? <Brain size={17} weight="bold" /> : <FileText size={17} weight="bold" />}
        </span>
        {title}
      </div>
      {children}
    </article>
  );
}

function ConversationItem({
  title,
  meta,
  active = false,
  onClick,
}: {
  title: string;
  meta: string;
  active?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      className={`rounded-lg border p-3 text-left transition ${
        active
          ? "border-[oklch(0.74_0.08_28)] bg-[oklch(0.97_0.025_28)]"
          : "border-transparent bg-transparent hover:border-[var(--border)] hover:bg-white"
      }`}
      type="button"
      onClick={onClick}
    >
      <span className="block truncate text-sm font-semibold text-[var(--ink)]">{title}</span>
      <span className="mt-1 block text-xs leading-5 text-[var(--muted)]">{meta}</span>
    </button>
  );
}

function DebugInspector({
  active,
  envelope,
}: {
  active: ModuleKey;
  envelope: ApiEnvelope<ProjectReportData | ProfileReportData | InterviewReportData>;
}) {
  return (
    <details className="rounded-xl border border-[var(--border)] bg-[var(--surface-raised)]">
      <summary className="flex min-h-12 cursor-pointer items-center justify-between gap-3 px-5 text-sm font-semibold text-[var(--ink)]">
        Debug / artifacts
        <span className="text-xs font-medium text-[var(--muted)]">测试期保留，正式用户界面默认隐藏</span>
      </summary>
      <div className="grid gap-5 border-t border-[var(--border)] p-5 lg:grid-cols-3">
        <div className="rounded-xl border border-[var(--border)] bg-white">
          <SectionHeader title="Workflow" description={`当前视图：${active}`} />
          <div className="grid gap-3 p-4">
            {envelope.workflow_steps.map((step) => (
              <WorkflowRow key={step.id} step={step} />
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-[var(--border)] bg-white">
          <SectionHeader title="Artifacts" description="前端应优先渲染 JSON，Markdown 作为导出和辅助视图。" />
          <ArtifactBrowser envelope={envelope} />
        </div>

        <div className="rounded-xl border border-[var(--border)] bg-white">
          <SectionHeader title="边界提示" />
          <div className="grid gap-3 p-4 text-sm leading-6 text-[var(--muted)]">
            <div className="flex gap-2">
              <ShieldCheck className="mt-0.5 shrink-0 text-[var(--success)]" size={18} />
              不展示录用概率，不声称实时岗位开放。
            </div>
            <div className="flex gap-2">
              <Archive className="mt-0.5 shrink-0 text-[var(--accent)]" size={18} />
              JSON 是主 UI 数据源，Markdown 只是辅助和导出。
            </div>
            <div className="flex gap-2">
              <WarningCircle className="mt-0.5 shrink-0 text-[var(--warning)]" size={18} />
              证据弱或未确认内容必须作为 gap 或 risk 展示。
            </div>
          </div>
        </div>
      </div>
    </details>
  );
}

function ArtifactBrowser({
  envelope,
}: {
  envelope: ApiEnvelope<ProjectReportData | ProfileReportData | InterviewReportData>;
}) {
  const [state, setState] = useState<ArtifactBrowserState>({
    selectedName: null,
    loading: false,
    error: null,
    content: null,
    copied: false,
    exporting: "idle",
  });
  const canFetch = Boolean(envelope.run_id && envelope.artifacts.length);
  const loadArtifact = async (artifact: Artifact) => {
    if (!envelope.run_id) return;
    setState((current) => ({
      selectedName: artifact.name,
      loading: true,
      error: null,
      content: null,
      copied: false,
      exporting: current.exporting,
    }));
    try {
      await listArtifacts(envelope.run_id);
      const response = await readArtifact(envelope.run_id, artifact);
      setState({
        selectedName: artifact.name,
        loading: false,
        error: response.error ? safeErrorMessage(response.error) : null,
        content: response.data,
        copied: false,
        exporting: "idle",
      });
    } catch (error) {
      setState({
        selectedName: artifact.name,
        loading: false,
        error: errorMessage(error),
        content: null,
        copied: false,
        exporting: "idle",
      });
    }
  };
  const copyContent = async () => {
    if (!state.content?.content) return;
    await navigator.clipboard.writeText(state.content.content);
    setState((current) => ({ ...current, copied: true }));
  };
  const downloadContent = () => {
    if (!state.content?.content) return;
    downloadTextFile(state.content.content, state.content.download_filename);
  };
  const fetchMarkdownExport = async () => {
    if (!envelope.run_id) return;
    const response = await exportMarkdownArtifacts(envelope.run_id);
    if (response.error) {
      setState((current) => ({ ...current, exporting: "idle", error: safeErrorMessage(response.error) }));
      return null;
    }
    return response.data;
  };
  const exportMarkdown = async () => {
    setState((current) => ({ ...current, exporting: "markdown", error: null }));
    try {
      const data = await fetchMarkdownExport();
      if (data) downloadTextFile(data.content, data.download_filename);
      setState((current) => ({ ...current, exporting: "idle" }));
    } catch (error) {
      setState((current) => ({ ...current, exporting: "idle", error: errorMessage(error) }));
    }
  };
  const exportNotionMarkdown = async () => {
    if (!envelope.run_id) return;
    setState((current) => ({ ...current, exporting: "notion", error: null }));
    try {
      const data = await fetchMarkdownExport();
      if (data) {
        downloadTextFile(
          notionMarkdownContent(data.content, envelope.run_id),
          notionMarkdownFilename(envelope.run_id),
        );
      }
      setState((current) => ({ ...current, exporting: "idle" }));
    } catch (error) {
      setState((current) => ({ ...current, exporting: "idle", error: errorMessage(error) }));
    }
  };
  const printPdf = async () => {
    if (!envelope.run_id) return;
    setState((current) => ({ ...current, exporting: "pdf", error: null }));
    try {
      const data = await fetchMarkdownExport();
      if (data) openPrintWindow(printableMarkdownHtml(data.content, data.download_filename));
      setState((current) => ({ ...current, exporting: "idle" }));
    } catch (error) {
      setState((current) => ({ ...current, exporting: "idle", error: errorMessage(error) }));
    }
  };
  const isExporting = state.exporting !== "idle";
  return (
    <div className="grid gap-3 p-4">
      {envelope.artifacts.length ? (
        <div className="flex flex-col gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface)] p-3 md:flex-row md:items-center md:justify-between">
          <div className="min-w-0">
            <div className="text-sm font-semibold text-[var(--ink)]">Markdown 汇总导出</div>
            <div className="mt-1 text-xs leading-5 text-[var(--muted)]">
              将当前 run 的 Markdown artifacts 合并为一个本地文件；也可生成 Notion 可导入 Markdown，或打开打印页另存为 PDF。
            </div>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2">
            <SecondaryButton
              className="min-h-8 px-3 text-xs"
              disabled={!canFetch || isExporting}
              type="button"
              onClick={exportMarkdown}
            >
              <DownloadSimple size={14} />
              {state.exporting === "markdown" ? "正在导出" : "Markdown"}
            </SecondaryButton>
            <SecondaryButton
              className="min-h-8 px-3 text-xs"
              disabled={!canFetch || isExporting}
              type="button"
              onClick={exportNotionMarkdown}
            >
              <ClipboardText size={14} />
              {state.exporting === "notion" ? "正在生成" : "Notion MD"}
            </SecondaryButton>
            <SecondaryButton
              className="min-h-8 px-3 text-xs"
              disabled={!canFetch || isExporting}
              type="button"
              onClick={printPdf}
            >
              <DownloadSimple size={14} />
              {state.exporting === "pdf" ? "正在打开" : "打印 PDF"}
            </SecondaryButton>
          </div>
        </div>
      ) : null}
      {envelope.artifacts.length ? (
        envelope.artifacts.map((artifact) => (
          <div
            key={artifact.path}
            className="rounded-lg border border-[var(--border)] bg-[var(--surface)] p-3"
          >
            <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
              <div className="min-w-0">
                <div className="text-sm font-semibold text-[var(--ink)]">{artifact.name}</div>
                <div className="mt-1 break-all text-xs text-[var(--muted)]">{artifact.path}</div>
              </div>
              <SecondaryButton
                className="min-h-8 shrink-0 px-3 text-xs"
                disabled={!canFetch || state.loading}
                type="button"
                onClick={() => loadArtifact(artifact)}
              >
                查看
              </SecondaryButton>
            </div>
          </div>
        ))
      ) : (
        <div className="rounded-lg border border-[var(--border)] bg-[var(--surface)] p-3 text-sm text-[var(--muted)]">
          当前运行没有写出 artifact。
        </div>
      )}
      {state.loading ? (
        <div className="rounded-lg border border-[var(--border)] bg-[var(--surface)] p-3 text-sm text-[var(--muted)]">
          正在读取 {state.selectedName}...
        </div>
      ) : null}
      {state.error ? (
        <div className="rounded-lg border border-[oklch(0.75_0.12_28)] bg-[oklch(0.98_0.025_28)] p-3 text-sm text-[oklch(0.34_0.13_28)]">
          {state.error}
        </div>
      ) : null}
      {state.content ? (
        <div className="rounded-lg border border-[var(--border)] bg-white">
          <div className="flex flex-col gap-3 border-b border-[var(--border)] p-3 md:flex-row md:items-center md:justify-between">
            <div className="min-w-0">
              <div className="text-sm font-semibold text-[var(--ink)]">{state.content.artifact.name}</div>
              <div className="mt-1 text-xs text-[var(--muted)]">{state.content.artifact.kind}</div>
            </div>
            <div className="flex flex-wrap gap-2">
              <SecondaryButton className="min-h-8 px-3 text-xs" type="button" onClick={copyContent}>
                <ClipboardText size={14} />
                {state.copied ? "已复制" : "复制"}
              </SecondaryButton>
              <SecondaryButton className="min-h-8 px-3 text-xs" type="button" onClick={downloadContent}>
                <DownloadSimple size={14} />
                下载
              </SecondaryButton>
            </div>
          </div>
          <pre className="max-h-[360px] overflow-auto whitespace-pre-wrap break-words p-3 text-xs leading-5 text-[var(--ink)]">
            {state.content.content}
          </pre>
        </div>
      ) : null}
    </div>
  );
}

function downloadTextFile(content: string, filename: string) {
  const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function openPrintWindow(html: string) {
  const blob = new Blob([html], { type: "text/html;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const printWindow = window.open(url, "_blank", "noopener,noreferrer");
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
  printWindow?.addEventListener("load", () => {
    printWindow.focus();
    printWindow.print();
  });
}

function WorkflowRow({ step }: { step: WorkflowStep }) {
  return (
    <div className="rounded-lg border border-[var(--border)] bg-white p-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-sm font-semibold text-[var(--ink)]">{step.label}</div>
          <div className="mt-1 text-xs leading-5 text-[var(--muted)]">{step.detail}</div>
        </div>
        <StatusBadge status={step.status} />
      </div>
    </div>
  );
}

function TagRow({ items }: { items: string[] }) {
  return (
    <div className="mt-3 flex flex-wrap gap-2">
      {items.map((item) => (
        <span
          key={item}
          className="inline-flex min-h-7 items-center rounded-full border border-[var(--border)] bg-[var(--surface)] px-2.5 text-xs font-semibold text-[var(--ink)]"
        >
          {item}
        </span>
      ))}
    </div>
  );
}

function ProjectDecisionBadge({ decision }: { decision: ProjectDecision }) {
  return (
    <span
      className={`inline-flex min-h-7 items-center rounded-full border px-2.5 text-xs font-semibold ${projectDecisionClass[decision]}`}
    >
      {projectDecisionLabel[decision]}
    </span>
  );
}

function InlineList({ title, items }: { title?: string; items: string[] }) {
  return (
    <div className="rounded-lg bg-[var(--surface)] p-3">
      {title ? <h4 className="text-sm font-semibold text-[var(--ink)]">{title}</h4> : null}
      <ul className={title ? "mt-2 grid gap-2" : "grid gap-2"}>
        {items.map((item) => (
          <li key={item} className="flex gap-2 text-sm leading-6 text-[var(--muted)]">
            <CheckCircle className="mt-1 shrink-0 text-[var(--success)]" size={16} />
            <span>{item}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function PlanTimeline({ groups }: { groups: Array<[string, string[]]> }) {
  return (
    <div className="mt-4 divide-y divide-[var(--border)] border-y border-[var(--border)]">
      {groups.map(([title, items]) => (
        <section key={title} className="py-4">
          <h4 className="text-sm font-semibold text-[var(--ink)]">{title}</h4>
          <ol className="mt-3 grid gap-2">
            {items.map((item, index) => (
              <li key={item} className="flex gap-3 text-sm leading-6 text-[var(--muted)]">
                <span className="grid size-6 shrink-0 place-items-center rounded-full bg-[var(--surface)] text-xs font-semibold text-[var(--ink)]">
                  {index + 1}
                </span>
                <span>{item}</span>
              </li>
            ))}
          </ol>
        </section>
      ))}
    </div>
  );
}

function ToggleRow({
  title,
  description,
  checked = false,
  onChange,
}: {
  title: string;
  description: string;
  checked?: boolean;
  onChange?: (checked: boolean) => void;
}) {
  return (
    <label className="flex items-start justify-between gap-4 rounded-xl border border-[var(--border)] bg-white p-4">
      <span>
        <span className="block text-sm font-semibold text-[var(--ink)]">{title}</span>
        <span className="mt-1 block text-sm leading-6 text-[var(--muted)]">{description}</span>
      </span>
      <input
        className="mt-1 size-5 accent-[var(--primary)]"
        checked={checked}
        type="checkbox"
        onChange={(event) => onChange?.(event.target.checked)}
      />
    </label>
  );
}
