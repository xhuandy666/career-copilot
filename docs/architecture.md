# 架构设计

当前架构是轻量 Python 包，业务入口分为 CLI 和 LangGraph Studio。核心原则是：入口可以不同，但必须复用同一套输入模型、业务编排、LLM 任务和输出格式。

## 当前数据流

```mermaid
flowchart LR
  CLI["CLI: career-agent"] --> Inputs["CareerInputs"]
  Studio["LangGraph Studio graphs"] --> Inputs
  Inputs --> Engine["career_agent.engine"]
  Engine --> Taste["taste normalization"]
  Engine --> GitHub["career_agent.github_search"]
  GitHub --> Engine
  Engine --> Schemas["career_agent.schemas"]
  Engine --> Tasks["career_agent.llm_tasks"]
  Tasks --> Client["career_agent.llm.LLMClient"]
  Client --> Providers["OpenAI-compatible / Anthropic / local"]
  Engine --> IO["career_agent.io"]
  IO --> Reports["Markdown and JSON reports"]
  CLI --> Storage["career_agent.storage"]
  Storage --> SQLite["Local SQLite history DB"]
```

## 模块边界

- `career_agent.cli`：命令行解析、交互式补全、参数到 `CareerInputs` 的转换。
- `career_agent.studio`：LangGraph Studio 图注册和 Studio 配置面板。
- `career_agent.engine`：三个业务工作流的编排和输出落盘。
- `career_agent.github_search`：项目研究模块的 GitHub 仓库发现与证据层，负责构造搜索 query、调用 GitHub API、归一化仓库元数据、读取 README/近期 commit，并生成基于用户时间预算的可改造性评分。单个 query 失败时继续后续 query；README 和 commit 都缺失的仓库不会进入可推荐 evidence。
- `career_agent.schemas`：Pydantic 输出契约，校验 project/profile/interview 的结构化数据，避免写出坏 JSON 报告。
- `career_agent.evals`：评测集读取、静态摘要和 live eval 调度。静态 `evals` 不调用 LLM；`evals-run` 会用固定样本实际调用 project/profile/interview，按 module run、quality check、optional judge 三段记录 workflow，并可选调用 LLM-as-judge 输出结构化评分。
- `career_agent.llm_tasks`：结构化 LLM prompt、schema 要求、JSON 解析和 LLM 使用状态。
- `career_agent.llm`：provider 归一化、配置解析、OpenAI-compatible 与 Anthropic 请求适配。
- `career_agent.io`：JD、简历、taste 输入读取，Markdown/JSON 输出写入。
- `career_agent.storage`：本地 SQLite 历史记录、偏好、报告 artifact 索引、历史导出和删除能力。当前只保存运行元数据、配置摘要、安全复现 metadata、输出路径、错误原因和 artifact 路径，不默认保存完整简历/JD 正文。DB 文件权限为 `0600`，并会清洗常见 secret-like 字符串。
- `career_agent.taste`：用户 taste 文本或 JSON 到 `prefer_tags` / `avoid_tags` 的归一化。
- `career_agent.defaults`：默认目标岗位、时间预算、运行深度、公司范围、provider 等缺省值。

## 当前图结构

`langgraph.json` 注册了 3 个 graph：

- `project_research_graph`
- `profile_targeting_graph`
- `interview_prep_graph`

- `project_research_graph`：`plan_search -> search_github -> enrich_evidence -> profile_repositories -> evaluate_fit -> rank_projects`，展示 LLM query planning、GitHub 真实仓库搜索、README/commit evidence enrichment、Repository Profiler、Fit Evaluator 和最终 LLM ranking/rendering。
- `profile_targeting_graph`：`job_readiness_plan -> resume_experience_rewrite -> resume_project_analysis`，展示求职准备诊断、简历经历优化和已有项目分析三个可独立展示的子任务。
- `interview_prep_graph`：`generate_interview -> validate_interview -> render_interview`，展示 Interview LLM 生成、结构校验和报告渲染。

业务失败会返回 `status="failed"` 和 `error`，避免把错误文本包装成正常报告。后续如果要展示更复杂的工具调用、反思、记忆，应继续按模块逐步拆成多节点图。

## 扩展点

- Web 工作台：已确定走 Next.js + FastAPI。建议在不改变 `CareerInputs` 和 `engine` 公共接口的前提下，加 FastAPI 后端入口，Next.js 只通过 API 调用业务能力。
- 持久化：先定义 report/session/application/profile 领域模型。V0.2 建议 SQLite-first，但使用 SQLAlchemy/Alembic 和 PostgreSQL-compatible schema，为后期迁移 PostgreSQL 留空间。
- 记忆：当前已有轻量 SQLite 历史、偏好管理、导出和安全 rerun。下一步可做可查看、可编辑、可删除的用户画像和历史报告，再做自动长期记忆。
- 外部检索：GitHub 仓库发现已经独立在 `career_agent.github_search`。后续增加 JD 搜索、公司岗位搜索、缓存、GitHub GraphQL、issue/PR 分析或仓库克隆分析时，继续保持“检索层产出证据池，LLM 只做筛选和解释”的边界。当前 Project discovery 已在 GitHub search 前加入 LLM Query Planner，用于生成领域识别、GitHub query、领域关键词和复杂度关键词；并按 [ADR 0005](adr/0005-project-repository-profiler-fit-evaluator.md) 在 evidence 形成后加入 LLM Repository Profiler / Fit Evaluator，让 LLM 基于 README、commit、metadata、JD、简历和 taste 理解项目用途、用户匹配、可改造路线和面试价值。真实仓库、README、commit、链接 allowlist、证据引用和最终 repo 约束仍由 GitHub evidence 层与 engine/schema 校验保证。
- 模型路由：先把 provider 调用结果、失败原因、延迟、token 和成本记录下来，再做自动 fallback。

## 需要保持的架构约束

- 不在 prompt 或代码里硬编码用户目标岗位、时间预算、taste、运行深度。
- LLM 输出必须经过 schema/字段校验，不能直接当作可信业务数据。
- 规则型关键词和启发式分数只能作为召回、证据质量、仓库健康度或风险提示；涉及项目语义、用户匹配、排序理由和改造方案的判断必须进入 LLM-backed structured task，并保留证据引用。
- `project` 模块的项目推荐必须来自 GitHub 项目证据池，`ranking.candidates[*].repo_url` 必须匹配 `github_project_evidence.json` 中的真实 URL；`github_search_results.json` 只代表原始搜索候选。
- `ranking.main_project` 必须匹配某个候选项目名；project Markdown 输出中的链接必须来自 GitHub evidence URL allowlist。
- Repository Profiler / Fit Evaluator 只能基于 `github_project_evidence` 做仓库画像和用户匹配，不得生成 evidence pool 外的仓库、URL 或证据引用。
- 简历、JD、投递记录属于敏感数据，未来 Web/持久化版本必须有隐私边界。
- 公司推荐必须标注不确定性，不能声称实时岗位开放或录用概率。
