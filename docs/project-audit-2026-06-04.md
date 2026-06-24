# 项目调研记录 2026-06-04

本记录基于当前仓库代码、README、配置、测试、GitHub workflow，以及 Notion 页面《Career Copilot Agent 未来扩展需求文档》整理。

> 注：这是 2026-06-04 的历史调研快照。当前最新能力请以 `docs/v0.1-baseline.md`、`docs/roadmap.md` 和 `docs/architecture.md` 为准；例如 Studio graph 后续已从单节点升级为多节点 workflow。

## 当前技术栈

- 语言：Python 3.10+，当前虚拟环境为 Python 3.12，LangGraph 配置指定 Python 3.11。
- Agent 编排：LangGraph，当时 Career Copilot 三个 Studio graph 都是单节点图。
- LLM 适配：stdlib `urllib` 轻量实现，支持 OpenAI-compatible providers 和 Anthropic。
- 输入解析：Markdown/TXT/PDF/DOCX，PDF 依赖 `pypdf`，DOCX 依赖 `python-docx` 并有 zip XML fallback。
- CLI：`argparse`，console script 为 `career-agent`。
- 测试：pytest + unittest 风格，mock `LLMClient.generate`。
- 代码规范：ruff。
- 部署/运行：Dockerfile 启动 LangGraph dev server，GitHub workflows 包含 Docker build、Dependabot、Claude Code 相关 workflow。
- 仓库状态：当前主线聚焦 Career Copilot 的求职 Agent 工作流，未使用的历史实验代码已从主线清理。

## 当前核心功能

- 项目研究：输入 JD、简历、目标岗位、时间预算、运行深度、taste，输出候选项目、ranking、简历 bullet、项目 Q&A。
- 简历定位：输入简历、目标岗位、公司范围，输出候选人层次、公司/岗位分层、投递策略。
- 面试准备：输入 JD 或 topic、目标岗位、问题数量，输出原理与工程精讲、高频追问、回答清单和结构化问题列表。
- LLM 配置：支持 OpenAI、Anthropic、DeepSeek、Qwen、Kimi、OpenRouter、Ollama、LMStudio、自定义 OpenAI-compatible provider。

## 当前模块边界判断

`career_agent` 主包的边界基本清楚：CLI/Studio 负责入口，`engine` 负责业务编排，`llm_tasks` 负责结构化 LLM 任务，`llm` 负责 provider 适配，`io` 负责文件读写，`taste` 和 `defaults` 负责偏好与默认值。

这个结构可以支撑 V0.2 前的继续迭代，但还不足以直接承载 Web 工作台、长期记忆、岗位库和多模型路由。后续需要逐步引入领域模型、持久化层、服务层和更细的 graph 节点。

## 与 Notion 规划的匹配度

匹配：

- MVP 三个 Agent 工作流已对应 Notion 的 V0.1。
- 多 provider 配置已覆盖规划中的主流模型路线。
- CLI 和 Studio 双入口已具备。
- 测试覆盖了 mock adapter、文件解析、问题数量和缺少 LLM 的失败路径。

缺口：

- 尚无 Web 工作台、文件上传、历史记录、导出 PDF/Notion。
- 尚无岗位数据库、投递看板、公司分层规则配置。
- 尚无用户画像记忆、长期简历版本、缺口追踪。
- 尚无动态模拟面试、回答评分、错题本、间隔复习。
- 尚无真实多模型 fallback、成本/延迟/失败率记录。
- 尚无 pytest/ruff 标准 GitHub Actions。

## 主要风险

- LLM 输出质量和 JSON 稳定性决定用户体验，需要更严格 schema、retry 和评测样本。
- 简历和投递数据敏感，未来持久化前必须先定隐私、删除、导出策略。
- 当时 Studio graph 是单节点，展示不了复杂 Agent 的规划、工具调用、反思和记忆；后续版本已先完成 Project/Profile/Interview 多节点 workflow。

## 结论

当前项目已经是可运行 MVP，但还不是大型长期项目的完整工程形态。最佳下一步不是立刻大重构，而是先建立文档、测试、决策记录和风险台账，再围绕 V0.2 Web 工作台做小步架构扩展。
