# Career Copilot Agent

Career Copilot Agent 是一个面向 AI/Agent/LLM 应用开发、RAG、工程型算法实习求职者的本地优先求职 Agent 工作台。它把 JD、简历、目标岗位、时间预算、运行深度和个人偏好转化为可投递、可面试、能讲清的求职材料。

## Open-source Scope

这个公开仓库包含 Project/Profile/Interview 三条核心工作流、CLI、LangGraph Studio、本地 Web 工作台、FastAPI 后端、测试与安全的本地部署示例。

公开仓库不包含私有数据集、招聘信息采集/维护管线、内部路线规划文档、真实 API key、真实简历/JD、线上运行状态、报告产物或部署密钥。

## Core Modules

- Project Research：根据 JD、目标岗位和偏好搜索 GitHub 开源仓库，读取 README 与近期 commit，形成 evidence pool，再由 LLM 生成项目推荐、改造路径、简历 bullet 和面试讲法。推荐的仓库 URL 必须来自真实证据池。
- Profile Workbench：基于最新简历和目标岗位输出求职准备诊断、7/14/30 天行动计划、可粘贴的简历经历改写版本，以及已有项目的主推顺序、证据缺口、补强路线和面试讲法。
- Interview Prep：围绕 JD 或知识点生成系统讲解、工程细节和高频追问，也支持基于简历与目标岗位的模拟面试。

系统不会硬编码目标岗位、时间预算、taste、运行深度或 LLM provider。没有配置 LLM provider 时不会生成离线模板报告。

## Privacy Boundaries

- 简历、JD、API key 和报告内容都应视为敏感数据。
- CLI 默认只记录运行元数据、配置摘要、输出路径和错误原因，不默认保存完整简历/JD 正文。
- Web/API 默认不持久化 raw JD/简历，上传文件、本地 run history 和 local secret store 都写入 `.career-agent/`，该目录默认被 `.gitignore` 忽略。
- API key 不在响应、history 或导出内容中明文回显。
- 正式敏感使用建议本地部署或本机运行。

## Quick Start

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev,api]"
```

复制示例环境文件，然后填入至少一个 LLM provider key：

```bash
cp .env.example .env
```

支持的 provider：

```text
openai, anthropic, deepseek, qwen, kimi, openrouter, ollama, lmstudio, custom_openai_compatible
```

常用环境变量：

```bash
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
DEEPSEEK_API_KEY=
DASHSCOPE_API_KEY=
MOONSHOT_API_KEY=
OPENROUTER_API_KEY=
CUSTOM_LLM_BASE_URL=
CUSTOM_LLM_API_KEY=
GITHUB_TOKEN=
```

不建议把 API key 直接写进命令行；临时传入 secret 时可以优先使用 stdin：

```bash
printf "%s\n" "$DEEPSEEK_API_KEY" | career-agent interview \
  --jd jd.txt \
  --llm-provider deepseek \
  --api-key-stdin \
  --out reports/interview
```

## CLI Usage

生成全部报告：

```bash
career-agent all \
  --jd jd.txt \
  --resume resume.pdf \
  --target-role "Agent开发实习生" \
  --time-budget "4天" \
  --run-depth "smoke-test" \
  --taste "Python, LangGraph, Tool Use, Memory" \
  --llm-provider deepseek \
  --model deepseek-chat \
  --out reports/all
```

单独运行模块：

```bash
career-agent project --jd jd.txt --resume resume.md --github-max-results 10 --github-enrich-max-repos 5 --out reports/project
career-agent profile --resume resume.md --target-role "Agent开发实习生" --out reports/profile
career-agent profile --resume resume.md --profile-mode rewrite --experience project-experience.md --target-role "Agent开发实习生" --out reports/profile-rewrite
career-agent interview --jd jd.txt --questions 10 --out reports/interview
career-agent interview --topic "LangGraph Memory Tool Use" --questions 15 --out reports/interview
career-agent evals --cases evals/cases --out reports/evals
career-agent evals-run --cases evals/cases --out reports/evals-run --llm-provider qwen --model qwen-plus
```

本地历史和偏好：

```bash
career-agent history list
career-agent history latest
career-agent history show <run_id>
career-agent history export --out reports/history-export.json
career-agent history delete <run_id>
career-agent history clear --yes
career-agent prefs list
career-agent prefs set target_role "Agent开发实习生"
career-agent prefs unset target_role
career-agent prefs clear --yes
```

## LangGraph Studio

`langgraph.json` 注册了 3 个 Studio graphs：

```text
project_research_graph
profile_targeting_graph
interview_prep_graph
```

启动 Studio：

```bash
langgraph dev
```

图结构：

```text
project_research_graph:
  plan_search -> search_github -> enrich_evidence -> profile_repositories -> evaluate_fit -> rank_projects

profile_targeting_graph:
  job_readiness_plan -> resume_experience_rewrite -> resume_project_analysis

interview_prep_graph:
  generate_interview -> validate_interview -> render_interview
```

## Web Workbench

启动 FastAPI：

```bash
PYTHONPATH=src:api .venv/bin/python -m uvicorn career_copilot_api.main:create_app --factory --host 127.0.0.1 --port 8000
```

启动 Next.js：

```bash
cd web
pnpm install
pnpm dev
```

前端默认通过 `NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000` 访问后端。当前 Web 工作台包含 Home、Project、Profile、Interview、History、Settings，支持上传文件、保存本地设置、创建 run、轮询状态、浏览 artifacts、复制/下载 Markdown、导出 history 和安全 rerun。

## Demo Deployment

公开 demo 的最低成本形态是单 VPS + Docker Compose + Caddy HTTPS + SQLite + 本地 uploads/artifacts + TTL cleanup。详见 [docs/deployment-demo.md](docs/deployment-demo.md)。

这个部署形态面向体验，不是长期用户数据平台：默认无注册登录、无长期记忆、短期 TTL 清理、用户自带 API key，正式敏感使用仍推荐本地部署。

## Documentation

- [docs/index.md](docs/index.md)：文档地图。
- [docs/vision.md](docs/vision.md)：愿景、用户和边界。
- [docs/architecture.md](docs/architecture.md)：架构、模块边界和数据流。
- [docs/roadmap.md](docs/roadmap.md)：公开核心路线图。
- [docs/testing-strategy.md](docs/testing-strategy.md)：测试策略。
- [docs/contributing.md](docs/contributing.md)：贡献指南。
- [docs/risks-and-tech-debt.md](docs/risks-and-tech-debt.md)：风险与技术债。
- [docs/adr/](docs/adr/)：架构决策记录。

## Verification

```bash
.venv/bin/python -m pytest -q
.venv/bin/ruff check src/career_agent api tests
.venv/bin/python -m mypy src/career_agent api
.venv/bin/langgraph validate
cd web && pnpm lint && pnpm test && pnpm typecheck && pnpm build
```
