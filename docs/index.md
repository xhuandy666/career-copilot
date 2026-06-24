# Career Copilot Agent 工程文档

这个目录用于保存项目长期迭代所需的产品、架构、开发、测试和决策资料。原则是：代码回答“现在怎么运行”，文档回答“为什么这么做、未来怎么扩展、团队如何协作”。

## 文档地图

- [../AGENTS.md](../AGENTS.md)：AI 协作者和新成员开工前必读纪律摘要。
- [vision.md](vision.md)：项目愿景、目标用户、当前 MVP 与非目标。
- [v0.1-baseline.md](v0.1-baseline.md)：当前 V0.1 本地 MVP 的能力快照和边界。
- [project-audit-2026-06-04.md](project-audit-2026-06-04.md)：基于当前代码和 Notion 规划的项目调研。
- [engineering-plan.md](engineering-plan.md)：阶段性工程建设计划和需要澄清的问题。
- [roadmap.md](roadmap.md)：阶段路线图，区分现在要做、下一阶段做、之后再做。
- [architecture.md](architecture.md)：当前架构、模块边界、数据流和扩展点。
- [v0.2-frontend-architecture-and-design.md](v0.2-frontend-architecture-and-design.md)：V0.2 Web 工作台前端框架、信息架构、API contract 方向和设计系统约束。
- [v0.2-api-contract-and-service-layer.md](v0.2-api-contract-and-service-layer.md)：V0.2 FastAPI contract、共享 service layer、run 状态、错误 envelope 和实施阶段。
- [v0.2-web-api-review-2026-06-17.md](v0.2-web-api-review-2026-06-17.md)：V0.2 Web/API multi-agent 审阅发现、问题影响和修改方案。
- [directory-structure.md](directory-structure.md)：目录结构说明。
- [development.md](development.md)：开发环境、CLI、LangGraph Studio、验证命令。
- [deployment-demo.md](deployment-demo.md)：单 VPS + Docker Compose + Caddy + SQLite 的最低成本线上 demo 部署与 TTL 清理说明。
- [testing-strategy.md](testing-strategy.md)：测试分层、mock LLM、smoke test 和未来评测。
- [contributing.md](contributing.md)：分支、提交、PR、代码规范和变更流程。
- [risks-and-tech-debt.md](risks-and-tech-debt.md)：主要风险、技术债和缓解策略。
- [adr/](adr/)：架构决策记录，包括 LLM 必需、CLI/Studio 双入口、V0.2 Web 路线、LLM-backed Project discovery，以及 Repository Profiler / Fit Evaluator 设计。

## 当前维护原则

- 先保证 CLI 和 LangGraph Studio 两个入口稳定，再扩展 Web 工作台。
- 新模块必须能说明输入、输出、失败模式、测试方式和隐私边界。
- 大范围重构、新依赖、持久化方案、核心图结构变化，需要先写方案或 ADR。
- 业务判断必须标注不确定性，不承诺录用概率，不捏造实时岗位开放状态。
- 判断型 Agent 能力不能只靠关键词启发式冒充理解；规则负责证据、边界和校验，LLM 负责语义理解、用户匹配、排序解释和改造规划。
- 本公开仓库不包含私有数据集、招聘信息采集/维护管线、内部路线规划文档或真实运行数据。
