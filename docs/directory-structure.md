# 目录结构说明

```text
.
├── src/
│   ├── career_agent/
│   │   ├── cli.py              # CLI 入口
│   │   ├── defaults.py         # 默认配置
│   │   ├── engine.py           # 三个核心工作流编排
│   │   ├── io.py               # 输入解析和报告写入
│   │   ├── llm.py              # LLM provider 配置和适配器
│   │   ├── llm_tasks.py        # 结构化 LLM 任务 prompt
│   │   ├── schemas.py          # LLM 输出结构化校验
│   │   ├── storage.py          # SQLite 历史、偏好、artifact 索引
│   │   ├── studio.py           # LangGraph Studio graph 注册
│   │   └── taste.py            # taste 归一化
├── api/
│   └── career_copilot_api/
│       ├── main.py             # FastAPI app factory
│       ├── routes/             # health/context/runs routes
│       ├── schemas/            # V0.2 API request/response contracts
│       └── services/           # local context 与 queued run service
├── tests/
│   ├── test_cli.py             # CLI 参数、历史、偏好、rerun smoke
│   ├── test_api_contract.py    # V0.2 FastAPI contract skeleton
│   ├── test_engine.py          # project/profile/interview 工作流
│   ├── test_evals.py           # eval cases、live runner、LLM-as-judge
│   ├── test_github_search.py   # GitHub discovery 与 evidence enrichment
│   ├── test_io.py              # 简历格式解析
│   ├── test_llm.py             # provider 配置解析
│   ├── test_schemas.py         # Pydantic 输出契约
│   ├── test_storage.py         # SQLite 历史与偏好
│   ├── test_studio.py          # LangGraph Studio graph smoke
│   └── test_taste.py           # taste 归一化
├── evals/                      # 固定评测样本
├── web/                        # V0.2 Next.js 前端工作台预览
│   ├── app/                    # App Router 页面和全局样式
│   ├── components/             # 工作台 UI 和基础组件
│   └── lib/                    # 前端 API client、contract types 与 mock data
├── examples/                   # 本地 smoke 输入示例
├── docs/                       # 工程文档和 ADR
├── .github/workflows/          # CI 和协作自动化
├── langgraph.json              # Studio graph 配置
├── pyproject.toml              # 包、依赖、ruff、pytest 配置
├── Dockerfile                  # LangGraph dev server 容器入口
└── README.md                   # 项目主页和快速开始
```

## 当前观察

- `career_agent` 已经形成比较清晰的 MVP 边界，适合继续演进。
- `api/career_copilot_api` 当前是 V0.2 FastAPI contract skeleton + 本地 queued/background engine runner，支持 Settings 保存、文件上传、run 创建、run 查询、当前会话 history list、真实报告写入和 artifact 索引；SQLite-backed run history、取消和服务重启恢复仍在后续阶段。
- `web/` 当前已接入真实 FastAPI context/run/file API，Project/Profile/Interview 支持显式运行与轮询，Settings 支持上传 JD/简历文件，History 读取当前 API 会话内的真实 run metadata；未运行时仍保留 mock/contract 数据作为 idle 展示。
- 测试已经按职责拆分。后续新增模块时，优先放入对应测试文件；如果新模块边界清晰，再新增同名测试文件。
- `reports/` 是运行产物，不应提交到仓库。
