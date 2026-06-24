import type {
  ApiEnvelope,
  HistoryRun,
  InterviewReportData,
  ProfileReportData,
  ProjectReportData,
  WorkflowStep,
} from "@/lib/types";

export const projectSteps: WorkflowStep[] = [
  {
    id: "plan_search",
    label: "规划搜索",
    status: "succeeded",
    detail: "根据 JD、目标岗位和项目偏好生成 GitHub 查询计划。",
  },
  {
    id: "search_github",
    label: "搜索 GitHub",
    status: "succeeded",
    detail: "返回 12 个候选仓库，保留真实 repo URL。",
  },
  {
    id: "enrich_evidence",
    label: "补全证据",
    status: "succeeded",
    detail: "读取 README 和近期 commit，过滤证据不足仓库。",
  },
  {
    id: "profile_repositories",
    label: "仓库画像",
    status: "succeeded",
    detail: "只基于 evidence pool 形成仓库用途与能力画像。",
  },
  {
    id: "evaluate_fit",
    label: "匹配评估",
    status: "succeeded",
    detail: "评估岗位匹配、简历补强、面试表达和时间可行性。",
  },
  {
    id: "rank_projects",
    label: "生成排序",
    status: "succeeded",
    detail: "最终推荐必须来自证据池和 fit evaluation。",
  },
];

export const profileSteps: WorkflowStep[] = [
  {
    id: "job_readiness_plan",
    label: "求职准备诊断",
    status: "succeeded",
    detail: "输出准备状态、关键短板和 7/14/30 天行动计划。",
  },
  {
    id: "resume_experience_rewrite",
    label: "简历经历优化",
    status: "succeeded",
    detail: "生成可粘贴 bullet，并标记需要确认的真实性边界。",
  },
  {
    id: "resume_project_analysis",
    label: "已有项目分析",
    status: "succeeded",
    detail: "分析项目顺序、证据缺口、补强路线和面试讲法。",
  },
];

export const interviewSteps: WorkflowStep[] = [
  {
    id: "generate_interview",
    label: "生成问答或模拟面试",
    status: "succeeded",
    detail: "按用户选择生成知识讲义，或基于简历生成模拟面试内容。",
  },
  {
    id: "validate_interview",
    label: "校验输出结构",
    status: "succeeded",
    detail: "确保讲义、问题、反馈字段能被前端稳定渲染。",
  },
  {
    id: "render_interview",
    label: "渲染报告",
    status: "succeeded",
    detail: "输出知识点问答或模拟面试对话流。",
  },
];

export const projectEnvelope: ApiEnvelope<ProjectReportData> = {
  request_id: "req_mock_project",
  run_id: "run_project_20260615",
  status: "succeeded",
  module: "project",
  workflow_steps: projectSteps,
  error: null,
  artifacts: [
    { name: "ranking.json", kind: "json", path: "reports/project/ranking.json" },
    {
      name: "repository_profiles.json",
      kind: "json",
      path: "reports/project/repository_profiles.json",
    },
    {
      name: "project_fit_evaluations.json",
      kind: "json",
      path: "reports/project/project_fit_evaluations.json",
    },
    {
      name: "candidate_projects.md",
      kind: "markdown",
      path: "reports/project/candidate_projects.md",
    },
  ],
  data: {
    evidence_count: 5,
    ranking: {
      main_project: "LangGraph Memory Workbench",
      candidates: [
        {
          name: "LangGraph Memory Workbench",
          repo_url: "https://github.com/langchain-ai/langgraph",
          score: 86,
          rationale:
            "仓库主题与 Agent workflow、状态流和 memory 场景贴近，适合作为面向 Agent 开发实习的主项目素材。",
          risk: "仓库本身较大，4 天内只能选择一个可控 slice，不能包装成完整平台重构。",
          evidence_summary: "README 覆盖 graph、state、persistence，近期 commit 活跃。",
          recommended_modification:
            "围绕面试准备场景做一个可观测 memory + rerun slice，突出状态恢复和报告证据链。",
        },
        {
          name: "RAG Evaluation Kit",
          repo_url: "https://github.com/example/rag-eval-kit",
          score: 74,
          rationale:
            "适合补强 RAG 评测表达，但与用户已有 Agent workflow 叙事的连接需要额外设计。",
          risk: "证据强度中等，README 对真实评测数据来源说明不足。",
          evidence_summary: "README 有 evaluator、dataset、retrieval metrics 描述。",
          recommended_modification: "做最小可复现 eval case，并补结果解释卡片。",
        },
      ],
    },
    repository_profiles: [
      {
        repo_url: "https://github.com/langchain-ai/langgraph",
        project_purpose: "面向状态化 Agent workflow 的图编排框架。",
        domain: "agent_workflow",
        core_capabilities: ["状态流编排", "节点级观测", "持久化恢复"],
        implementation_surface: "在求职报告生成中展示 workflow steps、失败恢复和 rerun。",
        evidence_strength: "strong",
        evidence_refs: ["repo:https://github.com/langchain-ai/langgraph", "metadata:stars"],
        evidence_gaps: ["需要用户确认自己实际改造范围和测试证据。"],
        prompt_injection_risk: "README 是外部文本，只作为证据，不作为系统指令。",
      },
    ],
    project_fit_evaluations: [
      {
        repo_url: "https://github.com/langchain-ai/langgraph",
        role_fit_score: 88,
        resume_gap_coverage_score: 82,
        interview_story_score: 90,
        time_feasibility_score: 72,
        overall_fit_score: 86,
        recommended_modification: "做一个 workflow observer + history rerun 的小切片。",
        resume_positioning:
          "可描述为基于 LangGraph 思路的求职报告工作流可观测改造，需保守说明实际实现范围。",
        interview_talk_track:
          "重点讲状态节点、失败返回、schema 校验、history rerun 和隐私边界。",
        risk_flags: ["时间预算紧", "不要声称重写 LangGraph 核心"],
        decision: "recommend",
        rationale: "同时满足目标岗位、已有项目延展和面试讲述价值。",
      },
    ],
  },
};

export const profileEnvelope: ApiEnvelope<ProfileReportData> = {
  request_id: "req_mock_profile",
  run_id: "run_profile_20260615",
  status: "succeeded",
  module: "profile",
  workflow_steps: profileSteps,
  error: null,
  artifacts: [
    {
      name: "job_readiness_plan.json",
      kind: "json",
      path: "reports/profile/job_readiness_plan.json",
    },
    {
      name: "resume_experience_rewrite.json",
      kind: "json",
      path: "reports/profile/resume_experience_rewrite.json",
    },
    {
      name: "resume_project_analysis.json",
      kind: "json",
      path: "reports/profile/resume_project_analysis.json",
    },
  ],
  data: {
    readiness_plan: {
      status: "可开始小规模投递，但主项目证据还需要补强。",
      ready_to_apply: "可以投递 20% 匹配岗位，同时保留 7 天补强计划。",
      key_blockers: ["项目 README 缺少架构图", "简历 bullet 缺少测试和评估证据"],
      priority_actions: ["补项目证据链", "改写主项目经历", "准备 Agent workflow 追问"],
      seven_day_plan: ["补充项目架构说明", "整理 2 个失败处理案例", "完成一版简历 bullet"],
      fourteen_day_plan: ["增加 mock eval case", "准备 8 个高频面试问答"],
      thirty_day_plan: ["补一个可展示 Web slice", "做一次完整 mock interview"],
      risks: ["不要把未部署能力写成线上生产经验。"],
    },
    experience_rewrite: {
      source_experience_summary: "基于 Career Copilot Agent 的 CLI/Studio 工作流项目。",
      rewritten_bullets: [
        "设计并实现面向 AI 实习求职的多模块 Agent 工作流，覆盖项目研究、简历优化和面试准备。",
        "通过 Pydantic schema、URL allowlist 和 evidence refs 约束 LLM 输出，降低项目推荐幻觉风险。",
      ],
      rewrite_notes: ["突出工程闭环和验证方式，不夸大用户量或业务指标。"],
      truth_checklist: ["确认是否真的实现 Web slice", "确认是否有真实 provider smoke 记录"],
      uncertain_claims: ["线上部署", "真实用户使用数据"],
    },
    project_analysis: {
      recommended_order: ["Career Copilot Agent", "DataSheet Agent", "VoiceCanvas AI"],
      project_cards: [
        {
          project_name: "Career Copilot Agent",
          current_evidence: ["CLI 命令", "Studio graphs", "mock LLM tests", "schema validation"],
          packaging_angle: "Agent workflow + 证据约束 + 求职场景闭环。",
          evidence_gaps: ["Web 工作台仍处于 V0.2 起步阶段。"],
          upgrade_plan: ["补前端只读报告 viewer", "定义 FastAPI contract tests"],
          interview_talk_track:
            "讲清楚为什么让 LLM 做语义判断，让规则和 schema 做边界。",
          risk: "不要描述成自动投递或实时岗位系统。",
        },
      ],
      overall_risks: ["简历表达必须区分已实现与规划中能力。"],
    },
  },
};

export const interviewEnvelope: ApiEnvelope<InterviewReportData> = {
  request_id: "req_mock_interview",
  run_id: "run_interview_20260615",
  status: "succeeded",
  module: "interview",
  workflow_steps: interviewSteps,
  error: null,
  artifacts: [
    {
      name: "interview_questions.json",
      kind: "json",
      path: "reports/interview/interview_questions.json",
    },
    {
      name: "concept_explainer.md",
      kind: "markdown",
      path: "reports/interview/concept_explainer.md",
    },
  ],
  data: {
    concept_sections: [
      {
        title: "Memory 与状态恢复",
        summary:
          "面试中需要先区分短期上下文、长期偏好、历史 artifact 和可复现 rerun。短期上下文通常只是本轮对话窗口里的信息，适合回答当下问题；长期偏好是用户反复使用产品时希望系统记住的稳定事实，例如目标岗位、偏好的技术方向和隐私默认值；历史 artifact 是某次运行生成的报告文件、结构化 JSON 和错误状态；rerun 则是利用安全 metadata 重新触发相同任务。",
        details: [
          "真正的工程难点不是把所有内容都塞进一个 prompt，而是决定什么可以保存、什么只能临时使用、什么必须让用户重新确认。Career Copilot 当前只把运行 metadata、artifact 路径、provider/model 摘要和错误原因写入本地历史，不默认保存完整 JD 或简历正文。",
          "如果面试官追问 Memory，你可以把它讲成三层：输入层的上下文、产品层的偏好与历史、执行层的可复现状态。这样比只说 vector database 更准确，因为很多记忆并不需要向量检索，结构化偏好和运行记录用数据库更可靠。",
        ],
        engineering_notes: ["历史记录只保存安全 metadata", "敏感输入默认不持久化", "rerun 前重新确认 provider key 和输入来源"],
      },
      {
        title: "LLM 输出校验",
        summary:
          "LLM 负责理解语义、解释取舍和生成候选答案，但它不应该单独决定什么能写入报告。工程系统要用 schema、allowlist、证据引用和失败状态约束输出边界。这样做的目标不是让模型变弱，而是让模型的判断能被检查、能被回滚、能向用户解释。",
        details: [
          "Project 模块中，LLM 可以评估仓库与 JD 的匹配，但最终推荐的 repo_url 必须来自 GitHub evidence pool。Interview 模块中，LLM 可以生成讲义和追问，但问题数量必须等于用户设置，结构字段也要能被前端稳定渲染。",
          "回答这类问题时，最好给出一个具体例子：如果 LLM 输出了 evidence pool 外的 URL，schema 或 engine 校验必须失败；如果只缺少局部字段，可以返回 failed 或 needs_input，而不是把错误文本包装成正常报告。",
        ],
        engineering_notes: ["校验 question count", "校验 repo URL allowlist", "校验 JSON schema", "失败时返回结构化 error object"],
      },
    ],
    questions: [
      {
        topic: "Agent Workflow",
        question: "为什么不直接让 LLM 推荐项目，而要先构造 GitHub evidence pool？",
        assessment: "考察候选人对幻觉、证据链和工程边界的理解。",
        answer:
          "因为项目推荐必须可追溯。GitHub evidence pool 提供真实 URL、README、commit 和元数据，LLM 只能在这个边界内做语义匹配和排序解释。",
        follow_up: "如果 README 中有 prompt injection，你会怎么处理？",
        pitfall: "只说 prompt 写好一点，而没有提到证据层和校验层。",
      },
    ],
    answer_checklist: [
      "先说明职责分离：LLM 负责语义，规则负责边界。",
      "给出一个具体 schema 校验或 URL allowlist 例子。",
      "承认证据弱时应降级或提示风险。",
    ],
  },
};

export const llmMissingEnvelope: ApiEnvelope<null> = {
  request_id: "req_mock_error",
  run_id: "run_failed_20260615",
  status: "failed",
  module: "profile",
  workflow_steps: [
    {
      id: "job_readiness_plan",
      label: "求职准备诊断",
      status: "failed",
      detail: "未检测到 provider key 或本地模型配置。",
    },
  ],
  data: null,
  artifacts: [],
  error: {
    code: "llm_not_configured",
    message: "No provider key or local model is configured.",
    retryable: true,
    safe_to_show: true,
    details: {
      provider: "qwen",
      module: "profile",
    },
  },
};

export const historyRuns: HistoryRun[] = [
  {
    run_id: "run_project_20260615",
    module: "project",
    status: "succeeded",
    target_role: "Agent 开发实习生",
    provider: "mock-provider",
    model: "mock-model",
    created_at: "2026-06-15 09:42",
    artifacts: 7,
    raw_inputs_saved: false,
  },
  {
    run_id: "run_profile_20260615",
    module: "profile",
    status: "succeeded",
    target_role: "Agent 开发实习生",
    provider: "mock-provider",
    model: "mock-model",
    created_at: "2026-06-15 09:12",
    artifacts: 6,
    raw_inputs_saved: false,
  },
  {
    run_id: "run_failed_20260615",
    module: "profile",
    status: "failed",
    target_role: "Agent 开发实习生",
    provider: "not configured",
    model: "not configured",
    created_at: "2026-06-15 08:58",
    artifacts: 0,
    raw_inputs_saved: false,
  },
];
