# ADR 0002: 保留 CLI 与 LangGraph Studio 双入口

## 状态

Accepted

## 背景

Career Copilot 同时有真实使用和展示 Agent 状态流的需求。CLI 适合稳定生成报告和脚本化使用，LangGraph Studio 适合观察 graph、配置和未来工具调用过程。

## 决策

项目保留两个入口：

- CLI：`career-agent project/profile/interview/all`，用于真实使用和 smoke test。
- LangGraph Studio：注册 `project_research_graph`、`profile_targeting_graph`、`interview_prep_graph`，用于展示状态流和后续多节点 Agent。

两个入口共享 `CareerInputs`、`engine`、`llm_tasks`、`llm` 和 `io`。

## 后果

收益：

- CLI 优先保证实用性。
- Studio 便于解释 Agent 过程和演示未来规划、工具、记忆、反思节点。
- 共享业务层减少重复逻辑。

代价：

- 新功能需要同时考虑 CLI 参数和 Studio 配置。
- graph state 和 CLI 输出格式要保持一致。
- Studio graph 已按模块拆成多节点 workflow；后续增加 tool-calling、反思、记忆或人工确认时，需要继续保持 CLI 业务输出与 Studio graph state 一致。
