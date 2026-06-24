# 开发环境与运行说明

## 本地安装

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

## 配置 LLM

Career Copilot 当前必须使用真实 API 或本地 OpenAI-compatible 服务。常用配置：

```bash
export OPENAI_API_KEY="..."
export DEEPSEEK_API_KEY="..."
export DASHSCOPE_API_KEY="..."
export MOONSHOT_API_KEY="..."
export ANTHROPIC_API_KEY="..."
export OPENROUTER_API_KEY="..."
```

`project` 模块会调用 GitHub Search API，并继续读取候选仓库 README 与近期 commit。未配置 token 也可以使用公开接口，但 README/commit enrichment 更容易触发未认证限流；建议本地 smoke test 配置：

```bash
export GITHUB_TOKEN="..."
```

CLI 会自动读取仓库根目录的 `.env`。默认 provider 是 `qwen`，对应 `DASHSCOPE_API_KEY` 和默认模型 `qwen-plus`。

不建议把 key 直接放进命令行；命令行参数可能进入 shell history、进程列表或 CI 日志。临时传入 secret 时优先使用 stdin：

```bash
printf "%s\n" "$DEEPSEEK_API_KEY" | career-agent interview \
  --jd jd.txt \
  --llm-provider deepseek \
  --model deepseek-chat \
  --api-key-stdin \
  --out reports/interview
```

GitHub token 也支持 `--github-token-stdin`；judge key 支持 `--judge-api-key-stdin`。

本地模型可使用：

```bash
career-agent interview \
  --topic "LangGraph Memory Tool Use" \
  --llm-provider lmstudio \
  --base-url http://localhost:1234/v1
```

## CLI smoke test

```bash
career-agent all \
  --jd jd.txt \
  --resume resume.md \
  --target-role "Agent开发实习生" \
  --time-budget "4天" \
  --run-depth "smoke-test" \
  --taste "Python, LangGraph, Tool Use, Memory" \
  --llm-provider deepseek \
  --model deepseek-chat \
  --out reports/all
```

真实运行缺少必要 JD/简历时会失败，不会静默使用默认样例。只有演示或测试时显式加 `--allow-default-inputs`，才会使用内置保守假设。

简历中的邮箱和中国大陆手机号会默认脱敏后再进入 LLM payload。确实需要把联系方式原文发给远端模型时，必须显式加 `--allow-remote-pii` 或 `--no-redact-pii`。

单独验证 GitHub discovery 项目模块：

```bash
career-agent project \
  --jd jd.txt \
  --resume resume.md \
  --target-role "Agent开发实习生" \
  --taste "Python, LangGraph, Tool Use, Memory, RAG" \
  --github-max-results 10 \
  --github-enrich-max-repos 5 \
  --out reports/project
```

`--github-max-results` 控制 GitHub Search 返回多少个原始候选；`--github-enrich-max-repos` 控制对前几个候选继续读取 README 和近期 commit，并生成 `github_project_evidence.json`。单个 GitHub query 失败时会继续尝试后续 query；README 和 commit 都读取失败的仓库不会进入可推荐 evidence。随后系统会生成 `repository_profiles.json` 和 `project_fit_evaluations.json`，分别记录仓库事实画像和用户匹配评估。LLM 的最终推荐只允许来自这个二次证据池，且 profile/evaluation/ranking 的 repo URL 与证据引用都必须通过校验。

开发 GitHub discovery 时要区分三层职责：`github_search.py` 中的规则型打分只能作为 evidence quality、repository health 和粗略 time-budget 风险提示；Repository Profiler 只描述仓库用途、领域、能力和证据强度；Fit Evaluator 才判断“这个项目是否适合目标岗位、是否能补强简历、是否值得投入时间、是否能面试讲清”。所有判断都由 `engine.py` / `schemas.py` 做 evidence、URL 和字段校验。

运行静态评测集检查：

```bash
career-agent evals --cases evals/cases --out reports/evals
```

当前静态 eval runner 不调用真实 LLM，只检查固定样本是否完整，并输出 `summary.json` 与 `summary.md`。

运行真实模块评测：

```bash
career-agent evals-run \
  --cases evals/cases \
  --out reports/evals-run \
  --llm-provider qwen \
  --model qwen-plus
```

`evals-run` 会逐个读取 eval case，把其中的 JD、简历、目标岗位、时间预算、运行深度和 taste 输入真实 project/profile/interview 模块。输出目录会包含总览摘要和每个 case 的模块报告；如果 case 包含 project 模块，它也会调用 GitHub discovery，因此建议配置 `GITHUB_TOKEN` 以降低限流风险。`summary.json` 会记录 suite-level `workflow_steps`，每个 case 也会记录 `run_modules -> run_quality_checks -> run_judge/skip_judge`。

如果希望额外使用 LLM-as-judge 评审报告质量，可以传入独立的 judge provider：

```bash
career-agent evals-run \
  --cases evals/cases \
  --out reports/evals-judged \
  --llm-provider qwen \
  --model qwen-plus \
  --judge-provider deepseek \
  --judge-model deepseek-chat
```

启用 judge 后，每个 case 会多写出 `judge.json` 和 `judge.md`，总 `summary.json` 中也会包含 judge 的 verdict 与 overall score。judge 会产生额外 LLM 调用成本。

## 本地历史记录

默认情况下，CLI 会把每次运行的元数据写入 SQLite：

```text
.career-agent/history.sqlite3
```

查看历史：

```bash
career-agent history list
career-agent history latest
career-agent history show <run_id>
```

指定数据库路径：

```bash
career-agent interview \
  --jd jd.txt \
  --out reports/interview \
  --history-db /path/to/history.sqlite3
```

关闭单次记录：

```bash
career-agent interview --jd jd.txt --out reports/interview --no-history
```

复用历史配置：

```bash
career-agent project \
  --reuse-history \
  --taste "Python, LangGraph, RAG" \
  --out reports/project-next
```

`--reuse-history` 会从本地偏好中补齐缺失参数，包括目标岗位、时间预算、运行深度、company scope、questions、taste、provider/model、GitHub 搜索参数，以及文件路径形式的 JD/简历。显式传入的参数优先；例如上面的 `--taste` 会覆盖历史 taste。API key 不会写入历史，也不会被复用。

管理历史：

```bash
career-agent history export --out reports/history-export.json
career-agent history delete <run_id>
career-agent history clear --yes
```

管理偏好：

```bash
career-agent prefs list
career-agent prefs set target_role "Agent开发实习生"
career-agent prefs unset target_role
career-agent prefs clear --yes
```

复现历史运行：

```bash
printf "%s\n" "$DEEPSEEK_API_KEY" | career-agent rerun <run_id> --api-key-stdin --out reports/rerun
```

`rerun` 当前支持 `project`、`profile`、`interview`、`all`。它会从历史 metadata 中取安全参数和文件路径，再重新调用原始模块。API key、GitHub token、JD/简历原文不会被默认保存或复用；如果原始运行不是文件路径输入，rerun 时请显式传入 `--jd`、`--resume` 或 `--profile`。需要临时传 key 时使用 `--api-key-stdin`。

隐私边界：当前历史库只保存运行配置、状态、输出目录、provider/model、错误原因、报告文件路径和安全复现 metadata，不默认保存完整简历正文或 JD 正文。历史库文件权限会设置为 `0600`；error、metadata、偏好和导出内容会清洗常见 API key、GitHub token 和 URL userinfo。后续如果要保存用户画像、简历版本或投递记录，应继续保持删除、导出和最小化保存能力。

## LangGraph Studio

```bash
langgraph dev
```

Studio 中可以运行：

- `project_research_graph`
- `profile_targeting_graph`
- `interview_prep_graph`

配置面板暴露目标岗位、时间预算、运行深度、taste、公司范围、问题数量、provider、model、base URL、search provider、PII 脱敏开关，以及 GitHub token、GitHub 搜索数量、GitHub enrichment 数量和搜索超时。Graph 输出会带 `status` 和 `data.workflow_steps`；业务失败返回 `status="failed"` 和 `error`。

当前 Studio workflow：

```text
project_research_graph:
  plan_search -> search_github -> enrich_evidence -> profile_repositories -> evaluate_fit -> rank_projects

profile_targeting_graph:
  job_readiness_plan -> resume_experience_rewrite -> resume_project_analysis

interview_prep_graph:
  generate_interview -> validate_interview -> render_interview
```

## V0.2 Web 工作台预览

前端预览位于 `web/`，使用 Next.js App Router、TypeScript 和 Tailwind CSS。当前版本已经接入本地 FastAPI context/run API：Project、Profile、Interview 点击运行后会创建 run 并轮询状态，History 会读取当前 API 会话内的真实 run metadata；未运行时仍保留 mock/contract 数据作为 idle 展示。

```bash
cd web
pnpm install
pnpm dev
```

当前 Codex 环境可能没有全局 `node`/`npm`。可以用 bundled Node 显式运行 pnpm：

```bash
cd web
SHELL=/bin/zsh \
  PNPM_HOME=/Users/xhuandy/Documents/Codex/projects/bin \
  PATH="/Users/xhuandy/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin:/Users/xhuandy/Documents/Codex/projects/bin:$PATH" \
  pnpm install
```

常用前端检查：

```bash
cd web
pnpm typecheck
pnpm build
```

继续扩展 Web/API 前，需要保持 FastAPI request/response envelope、任务状态、错误对象、artifact 索引和隐私策略一致。不要让 Next.js 直接拼 CLI 参数或绕过 `career_agent` 共享业务层。

## V0.2 FastAPI 本地骨架

后端 API 位于 `api/career_copilot_api/`。当前它实现的是 contract-first skeleton + 本地 queued/background engine runner：

- `GET /api/health`
- `GET /api/context/default`
- `PUT /api/context/default`
- `POST /api/files`
- `DELETE /api/files/{file_id}`
- `POST /api/runs`
- `GET /api/runs`
- `GET /api/runs/export`
- `GET /api/runs/{run_id}`
- `POST /api/runs/{run_id}/cancel`
- `POST /api/runs/{run_id}/rerun`
- `DELETE /api/runs/{run_id}`
- `GET /api/runs/{run_id}/artifacts`
- `GET /api/runs/{run_id}/artifacts/{artifact_name}`

`PUT /api/context/default` 只保存 Settings，不触发 workflow。`POST /api/runs` 当前会先做第一阶输入校验；输入满足时创建 `queued` run 并立即返回，后台线程再调用 `career_agent.engine` 的 Project/Profile/Interview 写报告函数，将结果写入 `reports/web/<run_id>/`。前端通过 `GET /api/runs/{run_id}` 轮询到 `succeeded`、`failed` 或 `cancelled` envelope；取消 running run 时会先进入 `cancelling` 中间态。

当前 API runner 仍是本地开发版：live run 由本地线程执行，run envelope 和安全 request snapshot 会写入当前存储作用域的 `web-runs.sqlite3`，用于 History、artifact 恢复、取消、删除、导出和安全 rerun。前端会自动发送匿名 `X-Career-Session-Id`，因此浏览器使用时 Settings、uploads、history、artifacts 和 local secrets 会分到 `.career-agent/sessions/<session_id>/` 与 `reports/web/sessions/<session_id>/`；无该 header 的本地兼容请求仍使用 `.career-agent/web-runs.sqlite3`、`.career-agent/uploads/` 和 `reports/web/<run_id>/`。服务重启后遗留的 `queued/running/cancelling` run 会恢复为 `cancelled`，错误码为 `run_interrupted`。Settings 中的 timeout 会映射到 LLM/provider 请求等待时间；取消会在输入解析、engine 调用前后和 artifact 发布前做 cooperative cancellation 检查，但不等同于强杀已经在执行的后台线程。上传文件支持 `.txt/.md/.pdf/.docx`、5MB 限制、`0600` 文件权限和删除接口。显式保存的本地 provider key 会写入当前 session 的 `web-secrets.json`，目录权限 `0700`、文件权限 `0600`，API 响应只返回 metadata、不回显明文；该本地 JSON store 不等同于 OS keychain。Artifact 页面支持 Markdown 汇总、Notion-ready Markdown 包和浏览器打印/另存为 PDF；服务端 PDF 生成与 Notion API 直连仍在后续阶段。

安装 API 依赖：

```bash
.venv/bin/python -m pip install -e ".[dev,api]"
```

启动本地 API：

```bash
PYTHONPATH=src:api .venv/bin/python -m uvicorn career_copilot_api.main:create_app \
  --factory \
  --host 127.0.0.1 \
  --port 8000
```

合同测试：

```bash
.venv/bin/python -m pytest tests/test_api_contract.py -q
.venv/bin/ruff check api tests/test_api_contract.py pyproject.toml
```

## 验证命令

```bash
.venv/bin/python -m pytest -q
.venv/bin/ruff check src/career_agent tests
.venv/bin/python -m mypy src/career_agent
.venv/bin/langgraph validate
```

GitHub Actions 中的 `Python CI` workflow 会运行同一组质量门：pytest、ruff、mypy 和 LangGraph validate。涉及 API 变更时，还需要运行 `tests/test_api_contract.py` 并 lint `api/`。

如果没有安装 editable 包，也可以依赖 `pyproject.toml` 中的 pytest `pythonpath = ["src", "api"]` 直接运行测试。

## 常见问题

- 报错缺少 API key：设置对应 provider 的环境变量，或使用 `--api-key-stdin`。
- 本地模型连接失败：确认 Ollama/LMStudio 服务已启动，并用 `--base-url` 覆盖地址。
- PDF/DOCX 简历解析失败：先导出为 Markdown 或 TXT 再运行。
- LLM 返回 JSON 解析失败：降低 temperature，开启 JSON mode，或换更稳定的模型。
- `project` 报 GitHub 搜索失败或没有候选项目：检查网络、`GITHUB_TOKEN`、GitHub API 限流，或调整 JD/taste 让搜索 query 更具体。
- `github_project_evidence.json` 为空或少于搜索结果：README 和 commit 都读取失败的仓库会被过滤，因为它们不足以支撑项目推荐证据链。检查 `GITHUB_TOKEN`、网络、限流，或增大 `--github-max-results` / `--github-enrich-max-repos`。
- `langgraph` 报 `bad interpreter`：通常是移动项目目录后 `.venv` 中的 console script 仍指向旧路径。最干净的修复方式是删除并重建 `.venv`，或重新安装对应 CLI 工具。
