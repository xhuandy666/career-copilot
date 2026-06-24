# Roadmap

Roadmap 基于当前代码和 Notion 规划整理。优先级的核心判断是：先把用户的真实使用闭环跑稳，再做更复杂的数据和协作能力。

## V0.1 MVP: 已完成，进入收口

- CLI 支持 `project`、`profile`、`interview`、`all` 四类命令。
- CLI 支持 `evals`、`evals-run`、`history`、`prefs`、`rerun` 等工程辅助命令。
- LangGraph Studio 注册 `project_research_graph`、`profile_targeting_graph`、`interview_prep_graph`。
- 支持 OpenAI、Anthropic、DeepSeek、Qwen、Kimi、OpenRouter、Ollama、LMStudio、自定义 OpenAI-compatible provider。
- 支持 `.md`、`.txt`、`.pdf`、`.docx` 简历解析。
- 默认值可被 CLI 参数覆盖。
- 当前报告必须由真实 LLM 或本地模型生成，不再输出离线模板化报告。
- Project 模块已升级为 LLM Query Planner + GitHub discovery + README/commit evidence + Repository Profiler / Fit Evaluator + LLM ranking，最终推荐继续受 GitHub evidence pool、证据引用和 repo URL 校验约束。
- Project discovery 已补跨方向 eval cases、quality checks 和固定 mock 样本测试，覆盖关键词堆砌但语义不匹配、证据弱、超出 time budget、简历补强价值与面试表达价值分离，以及 ranking 不得推荐 Fit Evaluator 已 reject 的项目。
- Profile 模块已重设计为求职准备诊断与简历优化工作台，拆分为诊断计划、简历经历优化和已有项目分析三个可独立展示的结果。
- Interview 模块已支持多 topic 拆分、系统课程讲义和结构化高频追问。
- LangGraph Studio 三个 graph 均已拆成可观测多节点 workflow：Project `plan_search -> search_github -> enrich_evidence -> profile_repositories -> evaluate_fit -> rank_projects`，Profile `job_readiness_plan -> resume_experience_rewrite -> resume_project_analysis`，Interview `generate_interview -> validate_interview -> render_interview`。
- 已有 Pydantic schema 校验、评测集、LLM-as-judge、本地 SQLite 历史、偏好管理、历史导出和安全 rerun；`evals-run` 已按 module run、quality check、optional judge 三段记录 workflow。
- V0.2 Web/API 第一轮骨架已完成：Next.js 工作台、FastAPI API contract、本地 context、`/api/runs`、前端 API client、运行按钮联调、内存 queued/background engine runner 和当前 API 会话内真实 run history 已具备。
- V0.2 Web/API 第一轮审阅问题已修复并验证：Settings 默认不持久化 JD/简历原文，Project API 必须显式提供 JD 和简历，错误 envelope 与 HTTP status 对齐，unsupported source kind 会在运行前失败，JD/简历/经历文本均走脱敏边界，Settings provider/model/base URL 可持久化且 API key 不落盘，`.langgraph_api/` 与前端构建产物已加入忽略，`--taste` 文件读取补齐输入文件校验，API/Web 质量门已纳入 CI。

## 现在应该做

- 保持 V0.1/V0.2 收口质量门稳定：pytest、ruff、mypy、LangGraph validate，以及 Web lint/test/typecheck/build。2026-06-17 当前检查均已通过；Web typecheck/build 需要按顺序执行，避免并行生成 `.next/types` 的竞态。
- 继续补充 eval cases，当前已新增 Profile 真实性边界样本；后续继续覆盖更多 Interview 角色适配和 Project evidence 约束。
- Web/API 的 P0/P1 bugfix 已完成，SQLite-backed run history、Settings 长期配置与 per-run 敏感材料边界、运行取消、状态持久化和服务重启恢复也已完成本地第一版；下一步重点不再是修补骨架，而是保持质量门稳定并继续补 eval cases。
- Profile 后续继续坚持“诊断 + 行动计划 + 可粘贴简历文本”的方向，不再回到对小白用户意义较弱的简历档次分层。

## V0.2 Web 工作台

目标：把 CLI 能力包装成可持续使用的在线/本地工作台。

- 技术路线：Next.js 前端 + FastAPI 后端。
- 前端框架和设计方向见 [v0.2-frontend-architecture-and-design.md](v0.2-frontend-architecture-and-design.md)。当前已从纯 mock 预览推进到能调用真实 FastAPI context/run API 的本地工作台。
- FastAPI API contract 与共享 service layer 的实施边界见 [v0.2-api-contract-and-service-layer.md](v0.2-api-contract-and-service-layer.md)。当前已完成本地 API skeleton、queued/background engine runner、SQLite-backed Web run history、错误 envelope/status 对齐、隐私持久化边界和基础 contract tests。
- Dashboard：上传 JD、简历、个人画像、项目资料。
- 在线报告：生成项目研究、Profile 子功能结果、面试准备三类报告；Profile 结果需要分开展示求职准备诊断、简历经历优化和已有项目分析。
- 历史记录：至少保留最近 10 次分析。
- 导出：Markdown、PDF、Notion。
- 配置面板：目标岗位、时间预算、运行深度、taste、provider、model。
- Project discovery：在已接入 LLM Query Planner、Repository Profiler 和 Fit Evaluator 的基础上，继续保持 GitHub evidence pool、证据引用和 repo URL 校验，支持 CV、算法、后端等非 Agent/RAG 方向的项目语义评估。

V0.2 后续任务：

- 运行生命周期：已完成本地 queued/background run、前端轮询、取消、cooperative cancellation 检查点、状态持久化、服务重启恢复和 LLM/provider 请求 timeout 配置；取消 queued/running run 会立即进入 `cancelled` 并释放执行位，已进入 provider/engine 同步调用的线程不会被强杀，但返回后不得发布 artifact 或覆盖取消终态。
- Artifact 闭环：已完成本地第一版 artifact list/read API，前端能浏览生成的 Markdown/JSON 文本，支持复制、单项下载、run 级 Markdown 汇总、Notion-ready Markdown 包和浏览器打印/另存为 PDF；服务端 PDF 生成与 Notion API 直连后置。
- 历史记录：已从 mock history 切到 SQLite-backed 本地 run history，展示最近 10 次运行的 module、mode、状态、时间、target role、provider/model 和 artifact 索引，并支持取消、删除、导出和安全 rerun。
- 文件上传：已完成本地第一版 `uploaded_file` source resolver，覆盖 JD/简历上传、本地文件权限、删除策略、大小限制、选择/拖拽上传、上传中/失败/移除状态、错误提示、Settings 本地上传列表、刷新、单文件删除、绑定为 JD/简历输入、当前用途标注，以及 24 小时/3 天/7 天旧文件清理策略。
- Settings 与隐私：已区分可长期保存的 provider/model/base URL 与 API key；raw input 默认不落盘，API key 不明文回显；前端会显示当前 key 来源并支持清除本次会话 key。本地第一版 local secret store 已完成，支持显式保存/删除 provider key 到 `.career-agent/web-secrets.json`，目录权限 `0700`、文件权限 `0600`，但不等同于 OS keychain 或云端 KMS。
- CI 与发布卫生：已把 API contract tests、API mypy、Web lint/test/typecheck/build 纳入稳定检查；前端 typecheck 与 build 按顺序执行。

## 私有数据能力边界

公开仓库只发布 Project/Profile/Interview、Web/API、本地部署和测试等开源核心。涉及私有数据集、外部信息采集/维护管线、内部运营计划和真实运行数据的模块不随公开仓库发布。

如果未来在公开核心中接入外部信息聚合能力，需要继续遵守这些边界：标注来源和更新时间，不承诺实时开放状态，不预测录用概率，不自动填写或提交任何申请。

## V0.4 线上 Demo

目标：将现有 Web/API 工作台部署为公开可访问 demo，保持无注册登录、短期数据 TTL、用户自带 API key、本地部署优先的信任边界。

- 部署形态：单 VPS + Docker Compose + Caddy + Next.js + FastAPI + SQLite + local uploads/reports。
- Demo 边界：不做账号体系、不做长期用户记忆、不默认保存 raw JD/简历/API key。
- 运行治理：匿名 session 隔离、TTL cleanup、并发/队列限制、错误和隐私提示。
- 公开定位：线上 demo 用于体验完整功能，正式敏感使用仍推荐本地部署。

## 队列与 Worker 扩展

公开核心保留可选 Redis runtime 和 worker 入口，用于把 API 接请求与长耗时 LLM 任务执行拆开。默认本地部署仍可使用 `threadpool` backend；多人 demo 或更高并发场景可切换到 Redis backend。

## V0.6 模拟面试与学习闭环

目标：让面试准备从静态问答变成可反馈训练。

- 动态 mock interview：按 JD、岗位、项目、知识点追问。
- 回答评分：结构、准确性、工程落地、项目证据、风险意识。
- 错题本：记录薄弱知识点和高频错误。
- 间隔复习：按面试时间和薄弱点安排复习。

## V1.0 可部署产品

- 账号体系和用户数据隔离。
- 本地优先或云端部署策略。
- 敏感数据加密、删除和导出能力。
- 成本、延迟、失败率、模型质量监控。
- CI/CD、Docker、错误追踪和运行日志。
