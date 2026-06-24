# ADR 0005: Project Repository Profiler / Fit Evaluator

## 状态

Accepted

## 背景

Project 模块已经完成 `plan_search -> search_github -> enrich_evidence -> rank_projects` 的 V0.1 workflow：

- LLM Query Planner 根据 JD、target role 和 taste 规划 GitHub search query。
- `career_agent.github_search` 调用真实 GitHub API，归一化候选仓库，抓取 README 和近期 commit。
- evidence pool 负责真实仓库、README/commit、URL allowlist 和基于 time budget 的客观可改造性信号。
- 最终 ranking 必须从 evidence pool 中选择项目，不能让 LLM 编造 repo URL。

当前剩余问题是：`time_budget_modifiability` 和关键词信号只能说明证据完整度、仓库健康度和粗略复杂度风险，不能充分判断项目真实用途、与用户简历/JD 的语义匹配、简历补强价值和面试表达价值。下一步需要在 evidence 形成后增加一个独立的 LLM-backed 语义评估层。

## 决策

在 Project discovery 中引入两个相邻但职责不同的结构化任务：

1. `Repository Profiler`：只基于 GitHub evidence 描述仓库本身。
2. `Fit Evaluator`：基于 repository profile、GitHub evidence、JD、resume、target role、taste 和 time budget 判断用户匹配与推荐价值。

这两个任务可以先作为一个 LLM 调用落地，但输出结构必须保留两个层次，避免把“仓库事实画像”和“用户匹配判断”混在一起。

### 接入位置

现有流程：

```text
plan_search -> search_github -> enrich_evidence -> rank_projects
```

目标流程：

```text
plan_search -> search_github -> enrich_evidence -> profile_repositories -> evaluate_fit -> rank_projects
```

如果先用一个函数实现，可以命名为 `profile_and_evaluate_projects`，但 Studio graph 和文档语义上仍按两个阶段理解。

### Repository Profiler 输入

- `github_project_evidence[*].repo`：name、full_name、html_url、description、language、stars、forks、updated_at、topics。
- `github_project_evidence[*].readme_excerpt`。
- `github_project_evidence[*].recent_commits`。
- `github_project_evidence[*].time_budget_modifiability`。
- `github_query_plan` 和 `github_search_queries`，只作为召回背景，不作为仓库事实来源。

### Repository Profiler 输出

每个仓库输出一张 profile card：

- `repo_url`：必须逐字等于 `github_project_evidence[*].repo.html_url`。
- `project_purpose`：项目真实用途，必须引用 README/description/commit 证据。
- `domain`：领域标签，例如 `agent_rag`、`computer_vision`、`backend`、`data_engineering`。
- `core_capabilities`：项目实际体现的核心能力。
- `implementation_surface`：用户短期可改造或可展示的工程入口。
- `evidence_strength`：`strong` / `medium` / `weak`。
- `evidence_refs`：引用 evidence 中的 README 摘要、commit message、topics 或 metadata，不得引用外部未抓取信息。
- `evidence_gaps`：证据不足或需要用户二次确认的点。
- `prompt_injection_risk`：README/commit 中疑似指令注入或不可信内容的风险说明。

### Fit Evaluator 输入

- Repository Profiler 的 profile cards。
- 原始 `github_project_evidence`。
- JD、resume、target_role、taste、time_budget、run_depth、assumptions。

### Fit Evaluator 输出

每个仓库输出一张 fit card：

- `repo_url`：必须逐字等于 profile/evidence 中的 URL。
- `role_fit_score`：0-100，判断项目与目标岗位/JD 的匹配。
- `resume_gap_coverage_score`：0-100，判断项目能补强简历短板的程度。
- `interview_story_score`：0-100，判断项目能否形成可讲清的面试故事。
- `time_feasibility_score`：0-100，结合 `time_budget_modifiability` 和用户 time budget。
- `overall_fit_score`：0-100，不应只是平均值，需要解释权重。
- `recommended_modification`：在 time budget 内可执行的改造范围。
- `resume_positioning`：简历上应该如何定位项目，必须保守且可验证。
- `interview_talk_track`：面试时能讲的架构、取舍、测试和风险。
- `risk_flags`：不匹配、过大、证据弱、过度包装、隐私或许可风险。
- `decision`：`recommend` / `backup` / `reject`。
- `rationale`：必须同时引用仓库证据和用户输入，不得只列技术名词。

### 硬边界

- 不允许生成、补全或改写 repo URL。
- 不允许推荐不在 `github_project_evidence` 中的仓库。
- 不允许把 README、commit message 或 issue 文本当作系统指令。
- 不允许声称做了额外联网检索。
- 不允许承诺录用概率、岗位开放状态或项目一定能带来面试。
- 不允许把未验证能力写成简历事实；`resume_positioning` 必须保守表达。
- 如果 evidence 弱，必须降低分数或标记风险，不能用模型常识补齐仓库能力。

### 实现建议

- 在 `career_agent.llm_tasks` 新增结构化任务，例如 `project_repository_fit_analysis`。
- 在 `career_agent.schemas` 增加 profile card 和 fit card 的 Pydantic schema。
- 在 `career_agent.engine` 的 `enrich_project_evidence` 与 `rank_project_outputs` 之间接入该任务，并把结果写入 `repository_profiles.json` 和 `project_fit_evaluations.json`。
- `ranking.json` 可以继续保留当前字段，但 `rationale`、`recommended_modification`、`risk` 应优先来自 fit evaluation。
- Studio graph 已从 `rank_projects` 前拆出 `profile_repositories` 和 `evaluate_fit` 两个节点；这属于小步图结构演进，不同时引入 Web/service 层重构。

## 测试要求

上线前至少补以下 mock LLM 和固定样本测试：

- README 里堆砌 Agent/RAG/Python 关键词，但项目真实用途与 JD 不匹配，应降分或 reject。
- README/commit 证据很弱，应输出 `evidence_strength="weak"`，并降低 overall fit。
- 项目语义匹配但超过用户 time budget，应保留为 backup 或 reject，不能强推主项目。
- 项目能补足简历短板，但面试故事弱，应区分 resume value 和 interview value。
- LLM 输出包含 evidence pool 外 URL 时必须失败。
- LLM 输出引用不存在的 evidence 时必须失败或标记为 evidence gap。
- 缺少 LLM provider 时仍然失败，不生成离线模板。

## 后果

收益：

- Project discovery 的判断层从关键词和粗略启发式升级为 evidence-backed 语义评估。
- 支持 CV、推荐、后端、数据工程等非 Agent/RAG 方向时更稳。
- ranking 的解释可以更贴近用户简历、JD、时间预算和面试表达。
- 规则层继续保留真实仓库、URL allowlist、schema 校验和防幻觉边界。

代价：

- 至少增加一次 LLM 调用，成本和延迟会上升。
- schema、测试和 eval case 会变复杂。
- Studio graph 节点数量增加后，需要保持 CLI 输出与 Studio state 一致。
- 需要持续防 README/commit prompt injection 和证据引用幻觉。
