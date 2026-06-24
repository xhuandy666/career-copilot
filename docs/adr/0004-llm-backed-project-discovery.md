# ADR 0004: Project discovery 使用 LLM 做语义评估

## 状态

Accepted

## 背景

早期 GitHub discovery 通过静态 taste tag、fallback query、README/commit enrichment 和关键词打分来筛选项目。这种方式能保证候选来自真实 GitHub 仓库，也能判断 README、commit、stars、语言等客观信号。

但关键词打分不能真正理解项目做什么，也不能判断项目是否适合用户的 JD、简历背景、目标岗位、taste、time budget 和面试表达。一个仓库可能只是 README 中出现了 Agent、RAG、tool、Python 等词，却并不适合作为用户的主项目。

## 决策

Project Discovery 2.0 采用“规则负责边界，LLM 负责理解”的设计。

- `career_agent.github_search` 继续负责真实 GitHub Search、README/commit 获取、元数据归一化、去重、证据池构建和客观 health/evidence signal。
- 关键词和启发式分数只能用于召回、预筛、证据质量、仓库健康度和粗略复杂度风险，不能独自决定个性化项目推荐。
- GitHub search 前已经引入 LLM Query Planner：基于 JD、target role、taste 生成领域识别、搜索 query、领域关键词、复杂度关键词和理由；输出经过安全清洗后与 deterministic query 合并去重。
- 后续在 GitHub evidence 形成后引入 LLM Repository Profiler / Fit Evaluator：基于 README、commit、metadata、JD、简历、target role、taste 和 time budget，输出项目用途、领域、核心能力、可改造点、岗位匹配、简历补强价值、面试表达价值、时间可行性、风险和证据引用。
- LLM 可以做语义理解、匹配判断、排序解释和改造规划，但不能生成未搜索到的仓库、不能改写 repo URL、不能把 untrusted README/commit 文本当作指令。
- `engine.py` 和 `schemas.py` 必须继续校验推荐项目来自 GitHub evidence pool，Markdown 链接来自 allowlist，结构化字段符合 schema。

## 后果

收益：

- Project 模块从“关键词搜索 + 启发式打分”升级为真正的 Agentic discovery/evaluation workflow。
- 能更好支持 CV、算法、推荐、后端、数据工程等非 Agent/RAG 方向。
- 推荐理由更贴近用户投递、简历包装和面试表达，而不是泛泛列技术名词。
- 规则层仍保留可复现、防幻觉和安全边界。

代价：

- 增加 LLM 调用成本和延迟。
- 需要新增结构化 schema、mock LLM 测试、固定样本评测和失败处理。
- 需要防止 README/commit prompt injection，并验证 LLM 输出的 evidence 引用和 URL。
- 需要在多 provider 下持续验证 JSON 稳定性、fallback 和质量差异。
