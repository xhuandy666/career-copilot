# 风险与技术债清单

## 产品风险

- 岗位和公司信息可能过时：当前没有实时岗位数据源，输出必须标注不确定性。
- 公司分层存在主观性：需要用户可调整规则，并保留理由。
- LLM 可能幻觉：项目推荐、岗位建议、面试答案都需要证据和风险提示。
- 范围膨胀：Web、岗位库、模拟面试、记忆、导出、部署都很有价值，但不能同时做。

## 技术风险

- LLM JSON/tool calling 稳定性：不同 provider 对 JSON mode 支持不同。当前已有 JSON repair、一次 transient retry 和 `fallback_provider` 链路，但 tool-calling 仍是配置占位，未来需要真实工具调用策略。
- 隐私风险：简历、JD、投递状态、面试反馈都属于敏感信息。当前 CLI 默认脱敏联系方式、history DB 使用 `0600` 权限并清洗常见 secret；未来 Web/持久化仍必须有删除、导出、加密和账号隔离能力。
- Studio 图已从单节点升级为模块化多节点 workflow，但仍没有真正的 tool-calling、反思、长期记忆或人工确认节点。
- CI 需要保持与本地验证一致：pytest、ruff、LangGraph validate 都应持续在标准 Python CI 中运行。

## 当前技术债

- 测试已按职责拆分；后续需要防止单个测试文件再次膨胀。
- `LLMConfig.fallback_provider` 已接入结构化 LLM 任务；后续需要补更细的 fallback 策略、成本/延迟记录和 provider 级质量指标。
- `search_provider` 在 Studio 配置中暴露，但 Career Copilot 主流程还没有使用搜索服务。
- GitHub discovery 已引入 LLM Query Planner，但静态 `TAG_QUERY_PHRASES` / `_fallback_phrases` 仍承担 fallback 与边界兜底；需要持续用非 Agent/RAG eval case 验证 query 质量。
- GitHub discovery 当前的 `_score_time_budget_modifiability` 仍是关键词和元数据启发式，只能说明证据完整度、仓库健康度和粗略改造风险，不能真正理解项目语义、用户背景、岗位匹配和面试价值；后续需要 LLM Repository Profiler / Fit Evaluator 接管 evidence-backed 语义评分。
- Schema 校验已经覆盖 project/profile/interview 输出，project 还校验 repo URL 和 main project 一致性；仍需要持续扩展失败样本和真实 eval case。

## 缓解策略

- 每个新增模块先写输入输出和失败模式，再写实现。
- 对 LLM 相关行为使用 mock 测试和固定样本评测双保险。
- 对 Agent 判断层坚持“规则负责边界，LLM 负责理解”：规则保留证据来源、URL 白名单、schema 校验、敏感数据和失败处理；LLM 负责语义理解、用户匹配、排序解释和可执行改造路线。
- V0.2 先做 Web 工作台和历史记录，不急着做自动岗位抓取。
- 引入持久化前先定数据模型和隐私策略。
- 对核心架构变化使用 ADR 记录背景、取舍和后果。
