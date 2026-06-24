# 测试策略

当前测试目标是保证 MVP 的核心行为稳定：参数可覆盖、provider 可配置、LLM 必须真实使用、输出字段可校验、文件解析可工作。

## 当前已有覆盖

- LLM 未配置时不会生成离线模板化报告。
- DeepSeek、OpenAI、Claude、Qwen、Kimi 等 provider 的环境变量解析。
- 面试问题数量严格等于用户输入。
- Markdown、PDF、DOCX 简历解析。
- GitHub 搜索 query 构造、API 响应归一化、去重、README/近期 commit enrichment、基于用户时间预算的可改造性评分，以及 project 推荐 URL 必须来自二次证据池。
- LLM Query Planner 会生成 domain/search_queries/keywords/rationale，并与 deterministic query 合并去重后再调用 GitHub API。
- GitHub discovery 在单个 query 失败时继续后续 query；README 和 commit 都缺失的仓库不会进入可推荐 evidence。
- Pydantic schema 校验 project/profile/interview 的结构化输出，缺少关键字段时失败。
- Project ranking 要求 `main_project` 与 `candidates[*].name` 一致，Markdown 输出链接只能来自 GitHub evidence allowlist。
- Project ranking 还必须与 `project_fit_evaluations.json` 对齐；最终候选必须有同 URL 的 fit evaluation，且不能把 Fit Evaluator 已判为 `reject` 的仓库包装成推荐项目。
- 输入层会拒绝缺失路径 typo、敏感文件名、symlink 和超大文件；简历联系方式默认脱敏。
- 静态 eval cases 可被发现、读取并生成摘要报告；当前覆盖 Agent/RAG、Java 后端、计算机视觉、数据工程、推荐/搜索排序方向和 Profile 真实性边界。
- 真实 eval runner 可在 mock LLM/GitHub 下调用 project/profile/interview 模块，写出 case 报告和质量检查摘要；Project discovery 质量检查会验证 `repository_profiles.json`、`project_fit_evaluations.json`、repo URL allowlist、evidence refs、score/decision 合法性和 ranking 是否接上 fit evaluation。
- `evals-run --judge-provider` 可在 mock LLM 下写出结构化 LLM-as-judge 评分，并通过 Pydantic schema 校验。
- SQLite 本地历史库可记录成功/失败运行、报告 artifact、用户偏好，支持 `history list/latest/show/delete/clear/export`、`prefs list/set/unset/clear`、`--reuse-history` 和 `rerun` 安全复现。
- CLI `all` 命令能在 mock LLM 下写出三类报告。
- Studio graph 在缺少 LLM 时返回明确错误。
- Studio graph 返回显式 `status`，业务失败返回 `status="failed"` 和 `error`。
- Studio graph 已覆盖 Project/Profile/Interview 多节点 workflow，并校验 `workflow_steps`。

## 测试分层

- 单元测试：`taste`、`io`、`llm` 配置解析、字段校验。
- 服务测试：`engine` 三个工作流在 mock LLM 下的输出结构。
- CLI smoke：命令参数、默认值、输出目录、失败码。
- Storage smoke：本地 SQLite schema 初始化、运行记录、artifact 索引、用户偏好、历史删除/导出、偏好管理、history 子命令、历史配置复用和 rerun 复现。
- Studio smoke：三个 graph 能加载并能处理最小 state。
- 静态评测集：`evals/cases` 固定 JD/简历/岗位样本集，当前用于样本完整性和后续质量门槛。
- 真实评测集：`career-agent evals-run` 使用固定 case 调用真实模块，写出每个 case 的模块报告，并按 `run_modules -> run_quality_checks -> run_judge/skip_judge` 记录 workflow。
- LLM-as-judge：`career-agent evals-run --judge-provider ...` 使用独立评审模型，对每个 case 输出 verdict、overall score、维度分和改进项，并写入 case-level judge artifacts。
- 未来评测：在真实评测集基础上，加入人工评分校准 judge 结果，比较 prompt、模型版本和搜索策略。
- LLM Repository Profiler / Fit Evaluator 已接入 Project workflow，并已补 mock LLM 固定样本测试：覆盖 README 关键词堆砌但语义不匹配、证据不足需要降分、项目适合但超出 time_budget、项目与简历补强价值高、项目面试表达价值低，以及 ranking 不得推荐 reject 项目；profile/evaluation/ranking 都必须保留证据引用并继续通过 repo URL allowlist 校验。

## Repository Profiler / Fit Evaluator 验收样例

- 关键词堆砌但语义不匹配：README 出现 Agent/RAG/Python，但项目用途与 JD 不相关时，`decision` 应为 `backup` 或 `reject`，不能只因关键词高分。
- 证据弱：README 摘要和近期 commit 都不足以支撑能力判断时，`evidence_strength` 应为 `weak`，`overall_fit_score` 应下降，并写出 `evidence_gaps`。
- 超出时间预算：项目适合目标岗位但复杂度超过 `time_budget` 时，必须降低 `time_feasibility_score`，不能推荐为主项目。
- 简历补强和面试表达分离：项目能补简历短板但面试故事弱时，`resume_gap_coverage_score` 可以高于 `interview_story_score`，ranking rationale 要说明取舍。
- URL 越界：LLM 输出 evidence pool 外的 `repo_url` 时，schema 或 engine 校验必须失败。
- 证据引用幻觉：LLM 引用不存在的 README、commit、topic 或 metadata 时，必须失败或标记为 evidence gap，不能静默当作事实。
- 缺少 LLM：无 provider/API key 时仍然失败，不生成 repository profile、fit evaluation 或离线模板。

## LLM 测试原则

- CI 中默认使用 mock LLM，不依赖真实 API key。
- CI 中默认 mock GitHub Search API 与 GitHub README/commit 详情接口，不依赖网络或 GitHub token。
- 真实 provider 测试可以作为手动 smoke test 或 nightly job。
- `evals-run` 是手动/夜间真实回归入口；本地运行前需要配置对应 LLM API Key，project case 建议配置 `GITHUB_TOKEN`。
- judge provider 是额外 LLM 调用；如果与生成 provider 不同，需要配置对应 provider 的 API Key。
- 每个 LLM 结果必须验证 `_meta.used`、必需字段和关键结构。
- 对 JSON mode 不稳定的 provider，需要测试 prompt JSON + parser + retry 的降级路径。

## 推荐质量门槛

提交前运行：

```bash
.venv/bin/python -m pytest -q
.venv/bin/ruff check src/career_agent tests
.venv/bin/python -m mypy src/career_agent
```

涉及 LangGraph Studio 时额外运行：

```bash
.venv/bin/langgraph validate
```

GitHub Actions 的 `Python CI` workflow 与上述本地质量门保持一致，并额外执行 LangGraph validate；CI 不依赖真实 LLM API key 或 GitHub token。

涉及 Web、数据库或持久化时，需要补端到端 smoke test 和迁移回滚说明。

V0.2 Web 本地质量门当前包括：

```bash
pnpm -C web lint
pnpm -C web test
pnpm -C web typecheck
pnpm -C web build
```

`pnpm -C web test` 使用 Node 内置 test runner 和 TypeScript 临时编译，覆盖前端 Settings payload、run request 构造、API key 来源状态和错误 envelope 安全展示边界。
