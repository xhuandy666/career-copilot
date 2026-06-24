# ADR 0003: V0.2 Web 工作台采用 Next.js + FastAPI

## 状态

Accepted

## 背景

Career Copilot Agent 需要从 CLI/Studio MVP 扩展为长期维护的求职工作台。未来会包含文件上传、历史记录、报告展示、导出、岗位库、投递看板、用户画像记忆和模拟面试。

轻量 Python Web 原型可以更快，但长期前端交互、状态管理、报告展示和协作能力会受限。

## 决策

V0.2 Web 工作台采用：

- 前端：Next.js
- 后端：FastAPI
- Agent/业务能力：继续复用现有 `career_agent` Python 包

Next.js 负责用户界面、文件上传体验、报告浏览、配置面板和未来 dashboard。FastAPI 负责鉴权边界、文件解析、任务触发、报告查询、持久化和调用 Career Copilot 业务服务。

## 后果

收益：

- 前端和后端边界清晰，适合长期扩展。
- Python Agent 能力可以复用，不需要把业务逻辑搬到前端。
- 未来更容易加入异步任务、数据库、权限、导出和观测能力。

代价：

- 初始工程复杂度高于 Streamlit/Gradio。
- 需要维护前后端 API contract。
- 需要尽早设计数据模型、任务状态和错误返回格式。
