# 阶段性工程建设计划

这份计划按“现在做、下一阶段做、之后做”拆分，目标是让项目在扩展模块时不失控。

## P0 现在做

- 收口 V0.1 能力基线，确保 README、Roadmap、风险清单和测试策略不再保留过期结论。
- 维护已拆分的测试分层，保持覆盖不下降。
- 保持标准质量门：pytest、ruff、mypy、LangGraph validate。
- 保持 Project/Profile/Interview 多节点 Studio workflow 与 CLI 业务输出一致。
- 保持当前业务代码稳定，不做 service 抽取或 Web 入口实现。

## P1 接下来做

- 为 V0.2 设计 service 层，让 CLI、Studio、FastAPI 共享业务接口。
- 继续完善 provider retry、失败记录和真正的 `fallback_provider` 链路。
- 继续验证新版 Profile 模块：保持求职准备诊断、简历经历优化、已有项目分析三个结果可独立展示，并扩展 eval case 覆盖真实性边界。
- 继续加固按 [ADR 0005](adr/0005-project-repository-profiler-fit-evaluator.md) 实现的 project discovery Repository Profiler / Fit Evaluator：已补跨方向 eval cases 和固定 mock 样本测试；后续继续补真实 provider smoke、证据引用幻觉和更多 time budget 组合。
- 将 `github_search.py` 中的关键词打分定位为客观 health/evidence signal，不再把它当作最终用户匹配分；最终排序必须结合 LLM 语义评估和 schema 校验。

## P2 V0.2 Web 工作台前置设计

- 当前 Project/Profile/Interview 都已经保留前端可分区展示的结构化 JSON；Project discovery 的 `repository_profiles.json`、`project_fit_evaluations.json`、`ranking.json` 已有 schema、URL/evidence refs、fit alignment 和固定样本测试。可以开始进入前端接入设计，但先做 service/API contract，不直接从 Next.js 拼 CLI 参数。
- 前端框架、信息架构、视觉系统和 anti-slop 设计纪律已沉淀在 [v0.2-frontend-architecture-and-design.md](v0.2-frontend-architecture-and-design.md)、根目录 `PRODUCT.md` 和 `DESIGN.md`。后续 Web 实现应先对齐这些契约。
- 设计 session/report/profile/application 的领域模型。
- 前端/后端路线已确定为 Next.js + FastAPI。
- 存储路线待定：建议 V0.2 使用 SQLite-first，但通过 SQLAlchemy/Alembic 和 PostgreSQL-compatible schema 保留迁移空间。
- 设计 Web API，不直接把 CLI 参数拼成请求体。
- 设计历史记录、导出、删除数据和 API key 管理。
- Profile 相关结果需要分开输出，便于前端分别展示“诊断计划、简历改写、项目分析”。

## P3 长期能力

- 私有数据型能力、招聘信息采集/维护管线和相关内部文档不包含在公开仓库中。
- 用户画像和简历版本记忆。
- 动态模拟面试和回答评分。
- 外部搜索、来源引用和新鲜度判断。
- 多模型路由、成本追踪、质量评测和 prompt 版本管理。

## 需求：Profile 模块重设计为求职准备诊断与简历优化工作台

【需求名称】
Profile 模块重设计：求职准备诊断与简历优化工作台。

【背景与目标】
当前 Profile 模块包含“简历档次分析与投递策略”和“简历项目包装分析”两个能力，但“档次分层”更适合有多种选择的成熟候选人。项目的核心目标用户包含从 0 到 1 投简历的小白用户，这类用户往往没有太多选择，真实目标是尽快获得第一份实习或工作机会，而不是寻找理论上的最优投递层级。

新版 Profile 应从“评价用户档次”转为“帮助用户推进就业准备”。它需要先诊断用户当前离有效投递还差什么，再给出 7/14/30 天可执行行动计划。同时，简历相关能力要拆得更清楚：一类能力直接帮用户改写经历，输出可粘贴进简历的版本；另一类能力基于最新简历分析已有项目资产、补强方向和面试讲法。拆分后的结果要适合未来前端独立展示。

【用户流程】
1. 用户上传或输入最新简历，并选择目标岗位、公司范围等基础信息。
2. 用户选择“求职准备诊断与行动计划”，系统输出当前准备状态、关键短板、优先级和 7/14/30 天行动计划。
3. 用户选择“简历经历优化”，输入一段项目经历、实习经历、课程项目或校园经历，系统输出可直接粘贴进简历的改写版本，并标注需要用户确认真实性的内容。
4. 用户选择“已有项目分析”，系统基于最新简历分析已有项目的主推顺序、包装角度、证据缺口、补强路线、面试讲法和风险边界。
5. 用户可以单独使用任一能力，也可以按“诊断计划 -> 经历优化 -> 更新简历 -> 已有项目分析”的顺序使用。

【功能范围】
必须实现：
- 将原“简历档次分析与投递策略”改为“求职准备诊断与行动计划”。
- 诊断报告先说明当前状态，再给出行动计划；建议包含是否适合开始投递、关键卡点、优先级排序、7 天计划、14 天计划、30 天计划、风险与边界。
- 将简历相关能力拆为两个独立子功能：“简历经历优化”和“已有项目分析”。
- “简历经历优化”必须能输出可直接粘贴进简历的中文 bullet 或段落版本。
- “简历经历优化”必须保留真实性边界：不能编造经历，凡是模型推断或补全的不确定事实，要标注需要用户确认。
- “已有项目分析”必须基于最新简历，分析项目主推顺序、当前证据、包装角度、短期补强、面试讲法和风险边界。
- 三类结果需要分开输出，便于未来前端分别展示。

暂不实现：
- 自动投递、自动海投、自动填写岗位申请，或任何代替用户提交简历的流程。
- 实时岗位开放状态判断、录用概率预测。
- 公司档次羞辱式分层，或把用户目标限制为某一档公司。
- 无 LLM 时生成模板化报告。
- 在简历中编造未发生的技术、指标、部署、测试或业务结果。

【技术建议】
建议把 Profile 模块拆为三个结构化 LLM task，继续保持 CLI、Studio、未来 FastAPI 入口调用共享业务层：
- `job_readiness_plan`：输入 resume、target_role、company_scope、assumptions，输出准备状态、短板、优先级、7/14/30 天行动计划和风险边界。
- `resume_experience_rewrite`：输入用户指定的经历文本、target_role、可选风格/长度约束，输出可粘贴 bullet、修改说明和真实性确认清单。
- `resume_project_analysis`：输入最新 resume、target_role、company_scope，输出项目卡片、主推排序、证据缺口、补强建议和面试讲法。

建议输出文件先按前端展示心智拆分：
- `job_readiness_plan.md`
- `resume_experience_rewrite.md`
- `resume_project_analysis.md`

结构化数据建议保留对应 JSON/schema，便于前端渲染卡片、计划列表和风险提示。CLI 可以先提供独立子命令或 Profile 内部 mode 参数；未来 FastAPI 应提供独立接口，避免前端为了展示单个结果被迫跑完整 Profile 流程。历史记录和 artifact 索引需要记录用户选择的 Profile 子功能、输入来源、输出文件路径和 LLM metadata，但仍不默认保存完整简历正文。

【验收标准】
- 用户运行新版 Profile 诊断能力时，不再看到“档次分层”作为核心结论，而是看到准备状态、关键短板和 7/14/30 天行动计划。
- 用户输入一段项目经历后，可以得到可直接粘贴进简历的改写版本。
- 简历改写结果明确区分“可直接使用内容”和“需要用户确认真实性的内容”。
- 已有项目分析基于最新简历，不混入 GitHub project discovery 的外部项目推荐。
- 三类能力可以独立输出，前端可以分别读取和展示。
- 缺少 LLM 或 LLM 输出不符合 schema 时，继续失败并给出明确错误，不生成离线模板。

【风险与注意事项】
- 简历优化很容易越界成“编造经历”，prompt、schema 和验收测试必须强调只能重构表达，不能把未验证内容写成事实。
- 诊断报告要避免挫败小白用户，语言应聚焦可执行补强，不做羞辱式分层。
- “是否适合开始投递”只能作为准备建议，不能承诺找到工作或预测录用概率。
- 三个子功能拆开后，要控制重复输入、重复 token 成本和历史记录隐私边界。
- 前端展示需要结构化数据，不应只依赖整段 Markdown；但 Markdown 仍应保留，方便 CLI 和导出。
- 如后续接入外部信息聚合能力，需要继续遵守来源标注、不承诺实时开放状态、不代替用户提交申请的边界。

## 是否需要重构

短期不建议大重构。当前 `career_agent` 模块边界已经能支撑 MVP，直接大改会增加风险。

建议做小步重构：

- 当新增 Web 入口时，提取 service 层，保持 CLI/Studio/Web 共享业务接口。
- 当新增持久化时，先写领域模型和 repository 接口，再选择数据库实现。
- 当新增复杂 Agent 状态流时，沿用当前多节点 Studio graph 的小步模式，继续把规划、调用、校验、反思、输出拆成可观测节点。
- 当扩展 GitHub discovery 时，保持 `career_agent.github_search` 只负责真实 API/evidence；LLM Query Planner 作为搜索策略层，不直接生成仓库证据或最终推荐；后续 Repository Profiler / Fit Evaluator 只能基于 evidence pool 做语义评估。
- 当功能目标需要理解用户需求、项目语义、可改造性或面试价值时，优先设计 LLM-backed structured task；关键词规则只能作为召回、预筛、证据完整度或安全边界，不应独自决定个性化推荐。

## Project Discovery 后续加固清单

1. 已补 mock LLM 固定样本测试，覆盖关键词堆砌但不匹配、证据弱、超出 time budget、简历补强价值与面试表达价值分离，以及 ranking 推荐 reject 项目的失败边界。
2. 已扩展 eval cases，覆盖 Agent/RAG、Java 后端、计算机视觉、数据工程、推荐/搜索排序等方向。
3. `repository_profiles.json`、`project_fit_evaluations.json` 与 `ranking.json` 已适合未来 Web 前端分卡片展示；V0.2 需要先定义 service/API response envelope、任务状态和错误返回格式。
4. 继续保持 `ranking.json` 的 repo URL allowlist、`main_project` 一致性、fit evaluation 对齐、evidence ref 校验和 Markdown 链接清洗规则。
5. 继续暂不在 V0.1 收口里实现 Web；下一步若启动 V0.2，应先抽共享 service，再接 FastAPI 和 Next.js。

## 需要你优先决策的问题

1. 已确认：V0.2 Web 工作台走 Next.js + FastAPI 长期路线。
2. 待确认：数据存储是 local-first SQLite 起步，还是一开始面向云端 PostgreSQL？当前建议 SQLite-first，PostgreSQL-ready。
3. 简历和投递记录默认是否只保存在本地？如果上云，是否需要加密、删除、导出和账号隔离？
4. 已确认：后续如需引入外部检索能力，应按新模块设计、补测试和记录许可边界。
5. 已确认：继续坚持“无 LLM 不生成报告”，不增加默认 demo/template 报告。
6. Notion 导出是第一批 Web 功能必须做，还是 Markdown/PDF 先行？
