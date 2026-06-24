export type ModuleKey =
  | "dashboard"
  | "project"
  | "profile"
  | "interview"
  | "history"
  | "settings";

export type RunModule = "project" | "profile" | "interview";

export type ModuleMode = "readiness" | "rewrite" | "projects" | "knowledge_qa" | "mock_interview" | null;

export type RunStatus =
  | "queued"
  | "running"
  | "cancelling"
  | "needs_input"
  | "succeeded"
  | "failed"
  | "cancelled";

export type WorkflowStatus = "pending" | "running" | "succeeded" | "failed" | "skipped";

export type WorkflowStep = {
  id: string;
  label: string;
  status: WorkflowStatus;
  detail: string;
};

export type ErrorEnvelope = {
  code: string;
  message: string;
  retryable: boolean;
  safe_to_show: boolean;
  details?: Record<string, string>;
  next_action?: string;
};

export type Artifact = {
  name: string;
  kind: "json" | "markdown" | "pdf" | "text";
  path: string;
};

export type ArtifactContentData = {
  artifact: Artifact;
  content: string;
  download_filename: string;
};

export type MarkdownExportData = {
  content: string;
  download_filename: string;
  format: "markdown";
  artifact_count: number;
};

export type UploadedFileRef = {
  file_id: string;
  filename: string;
  content_type?: string | null;
  size_bytes: number;
  source_kind: "uploaded_file";
};

export type UploadedFileSummary = {
  file_id: string;
  filename: string;
  size_bytes: number;
  source_kind: "uploaded_file";
  created_at?: string | null;
  updated_at?: string | null;
};

export type UploadedFileListData = {
  files: UploadedFileSummary[];
  count: number;
};

export type UploadCleanupData = {
  deleted_file_ids: string[];
  deleted_count: number;
  older_than_hours: number;
};

export type LocalSecretSummary = {
  provider: string;
  has_secret: boolean;
  source_kind: "local_secret_store";
  updated_at?: string | null;
};

export type LocalSecretListData = {
  secrets: LocalSecretSummary[];
  count: number;
};

export type LocalSecretMutationData = {
  provider: string;
  has_secret: boolean;
  source_kind: "local_secret_store";
  updated_at?: string | null;
  deleted: boolean;
};

export type LLMValidationData = {
  ok: boolean;
  provider: string;
  model?: string | null;
  sample: string;
};

export type HealthData = {
  status: string;
  version: string;
  storage: string;
  run_backend?: string;
  redis?: {
    backend?: string;
    configured?: boolean;
    available?: boolean;
    queue_name?: string;
    error?: string;
  };
  llm_providers: string[];
};

export type FeedbackCategory = "suggestion" | "bug" | "other";

export type FeedbackRequest = {
  category: FeedbackCategory;
  message: string;
  contact?: string | null;
  page_url?: string | null;
};

export type FeedbackResultData = {
  sent: boolean;
};

export type RunMeta = {
  provider?: string | null;
  model?: string | null;
  target_role?: string | null;
  raw_inputs_saved?: boolean;
  created_at?: string | null;
  updated_at?: string | null;
  queued_at?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  queue_wait_ms?: number | null;
  run_duration_ms?: number | null;
};

export type ApiEnvelope<T> = {
  request_id: string;
  run_id: string | null;
  status: RunStatus;
  module: RunModule | null;
  mode?: ModuleMode;
  workflow_steps: WorkflowStep[];
  data: T | null;
  error: ErrorEnvelope | null;
  artifacts: Artifact[];
  meta?: RunMeta;
};

export type SourceRef =
  | {
      kind: "text";
      text: string;
      file_id?: never;
      artifact_id?: never;
    }
  | {
      kind: "saved_context";
      text?: never;
      file_id?: never;
      artifact_id?: never;
    }
  | {
      kind: "uploaded_file";
      file_id: string;
      text?: never;
      artifact_id?: never;
    }
  | {
      kind: "artifact";
      artifact_id: string;
      text?: never;
      file_id?: never;
    };

export type TasteConfig = {
  prefer: string[];
  avoid: string[];
};

export type PrivacyConfig = {
  redact_pii: boolean;
  persist_raw_inputs: boolean;
};

export type InterviewSettings = {
  topic?: string | null;
  questions: number;
};

export type LLMSettings = {
  provider?: string | null;
  model?: string | null;
  base_url?: string | null;
  timeout?: number | null;
};

export type GlobalContext = {
  context_id: string;
  target_role: string;
  company_scope: string;
  time_budget: string;
  run_depth: string;
  taste: TasteConfig;
  jd_source: SourceRef | null;
  resume_source: SourceRef | null;
  interview: InterviewSettings;
  llm: LLMSettings;
  privacy: PrivacyConfig;
  updated_at?: string | null;
};

export type UpdateContextRequest = Omit<GlobalContext, "context_id" | "updated_at">;

export type ApiKeySource =
  | { kind: "environment"; value?: never }
  | { kind: "session_secret"; value: string }
  | { kind: "local_secret_store"; value?: never };

export type LLMConfigRef = {
  provider?: string | null;
  model?: string | null;
  base_url?: string | null;
  temperature?: number | null;
  max_tokens?: number | null;
  timeout?: number | null;
  json_mode?: boolean;
  fallback_provider?: string | null;
  api_key_source?: ApiKeySource;
};

export type RunInputs = {
  experience_source?: SourceRef | null;
  resume_source?: SourceRef | null;
  jd_source?: SourceRef | null;
  topic?: string | null;
  follow_up?: string | null;
  conversation_context?: string | null;
  target_role?: string | null;
  questions?: number | null;
};

export type RunOverrides = {
  github_max_results?: number | null;
  github_enrich_max_repos?: number | null;
  github_search_timeout?: number | null;
};

export type CreateRunRequest = {
  module: RunModule;
  mode?: ModuleMode;
  context_id?: string;
  inputs?: RunInputs;
  overrides?: RunOverrides;
  llm?: LLMConfigRef;
  privacy?: PrivacyConfig;
};

export type ProjectCandidate = {
  name: string;
  repo_url: string;
  score: number;
  rationale: string;
  risk: string;
  evidence_summary: string;
  recommended_modification: string;
};

export type RepositoryProfile = {
  repo_url: string;
  project_purpose: string;
  domain: string;
  core_capabilities: string[];
  implementation_surface: string;
  evidence_strength: "strong" | "medium" | "weak";
  evidence_refs: string[];
  evidence_gaps: string[];
  prompt_injection_risk: string;
};

export type ProjectFitEvaluation = {
  repo_url: string;
  role_fit_score: number;
  resume_gap_coverage_score: number;
  interview_story_score: number;
  time_feasibility_score: number;
  overall_fit_score: number;
  recommended_modification: string;
  resume_positioning: string;
  interview_talk_track: string;
  risk_flags: string[];
  decision: "recommend" | "backup" | "reject";
  rationale: string;
};

export type ProjectReportData = {
  ranking?: {
    main_project: string;
    candidates: ProjectCandidate[];
  };
  repository_profiles?: RepositoryProfile[];
  project_fit_evaluations?: ProjectFitEvaluation[];
  evidence_count?: number;
  output_dir?: string;
};

export type JobReadinessPlan = {
  status: string;
  ready_to_apply: string;
  key_blockers: string[];
  priority_actions: string[];
  seven_day_plan: string[];
  fourteen_day_plan: string[];
  thirty_day_plan: string[];
  risks: string[];
};

export type ResumeExperienceRewrite = {
  source_experience_summary: string;
  rewritten_bullets: string[];
  rewrite_notes: string[];
  truth_checklist: string[];
  uncertain_claims: string[];
};

export type ResumeProjectCard = {
  project_name: string;
  current_evidence: string[];
  packaging_angle: string;
  evidence_gaps: string[];
  upgrade_plan: string[];
  interview_talk_track: string;
  risk: string;
};

export type ResumeProjectAnalysis = {
  recommended_order: string[];
  project_cards: ResumeProjectCard[];
  overall_risks: string[];
};

export type ProfileReportData = {
  profile_mode?: string;
  readiness_plan?: JobReadinessPlan;
  experience_rewrite?: ResumeExperienceRewrite;
  project_analysis?: ResumeProjectAnalysis;
  output_dir?: string;
};

export type InterviewQuestion = {
  topic: string;
  question: string;
  assessment: string;
  answer: string;
  follow_up: string;
  pitfall: string;
};

export type InterviewReportData = {
  concept_sections?: Array<{
    title: string;
    summary: string;
    details?: string[];
    engineering_notes: string[];
  }>;
  concept_explainer_markdown?: string;
  questions: InterviewQuestion[];
  answer_checklist?: string[];
  output_dir?: string;
};

export type HistoryRun = {
  run_id: string;
  module: "project" | "profile" | "interview";
  mode?: ModuleMode;
  status: RunStatus;
  target_role: string;
  provider: string;
  model: string;
  created_at: string;
  updated_at?: string | null;
  artifacts: number;
  raw_inputs_saved: boolean;
};

export type HistoryListData = {
  runs: HistoryRun[];
  count: number;
};

export type HistoryExportData = {
  version: number;
  exported_at: string;
  runs: Array<{
    run_id: string;
    module: "project" | "profile" | "interview";
    mode?: ModuleMode;
    status: RunStatus;
    target_role: string;
    provider: string;
    model: string;
    created_at: string;
    updated_at?: string | null;
    artifacts: Artifact[];
    raw_inputs_saved: boolean;
    error: ErrorEnvelope | null;
  }>;
  count: number;
};
