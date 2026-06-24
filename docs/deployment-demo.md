# 线上 Demo 最低成本部署

本文档记录 Career Copilot Agent 的最低成本线上 demo 部署方式：单 VPS + Docker Compose + Caddy HTTPS + SQLite + 宿主机本地 uploads/artifacts + TTL 清理。

这个部署形态面向公开体验，不是长期用户数据平台。默认不需要注册登录，不默认保存 raw JD/简历输入，API key 不写入响应或 history；如果用户显式保存本地 provider key，demo 清理服务也会按短 TTL 删除。
前端会为每个浏览器本地生成匿名 `X-Career-Session-Id`，后端按该 session 分隔 Settings、uploads、history、artifacts 和 local secret store；这不是账号体系，只用于避免公开 demo 用户之间互相看到数据。

## 部署结构

- `caddy`：唯一公网入口，只暴露 `80/443`，负责 HTTPS 和同域反代。
- `web`：Next.js 工作台，容器内监听 `3000`，不直接暴露公网。
- `api`：FastAPI 后端，容器内监听 `8000`，不直接暴露公网。
- `redis`：V0.5 短期运行态和任务队列，容器内监听 `6379`，不直接暴露公网。
- `worker`：V0.5 独立任务执行器，消费 Redis job 并复用现有 FastAPI/engine 业务核心。
- `demo-cleanup`：周期执行 TTL 清理，复用现有 upload 清理逻辑，并清理旧 run metadata、artifacts 和本地 secret store。

同域路由：

- `https://<DEMO_DOMAIN>/api/*` -> `api:8000`
- `https://<DEMO_DOMAIN>/*` -> `web:3000`

宿主机 volume：

- `deploy/state/career-agent` -> `/app/.career-agent`
- `deploy/state/reports` -> `/app/reports`
- Docker named volumes `caddy-data` / `caddy-config` 保存 Caddy 证书和运行状态

带匿名 session header 的浏览器请求会写入：

- `/app/.career-agent/sessions/<session_id>/web-context.json`
- `/app/.career-agent/sessions/<session_id>/uploads/`
- `/app/.career-agent/sessions/<session_id>/web-runs.sqlite3`
- `/app/.career-agent/sessions/<session_id>/web-secrets.json`
- `/app/.career-agent/run-payloads/<session_id>/<run_id>.json`
- `/app/reports/web/sessions/<session_id>/<run_id>/`

无 session header 的本地兼容请求仍使用 legacy 路径 `/app/.career-agent/uploads`、`/app/.career-agent/web-runs.sqlite3` 和 `/app/reports/web/<run_id>/`。

## VPS 初始化

当前线上 demo 建议使用 4vCPU / 8GB 的 Ubuntu LTS VPS。第一阶段仍保持单机 Docker Compose 架构，但 API 会用环境变量限制同一进程内的 worker 数、系统 active run 数和单个匿名 session 的并发，确保 10 人同时提交时可以排队而不是压垮 API。更低规格也能启动，但需要同步调低 `CAREER_COPILOT_RUN_WORKERS` 和 active 上限。

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git ufw

curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
newgrp docker

sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

## 域名 DNS

在 DNS 服务商处添加：

```text
A     demo.example.com     <VPS IPv4>
AAAA  demo.example.com     <VPS IPv6, optional>
```

等 DNS 生效后，Caddy 会自动申请和续期 HTTPS 证书。

## 环境变量

在仓库根目录复制示例文件：

```bash
cp .env.production.example .env.production
```

至少修改：

```dotenv
DEMO_DOMAIN=demo.example.com
```

Next.js 镜像在 Compose 中固定使用同域 API base，因此浏览器会请求 `/api/*`。

可选配置 provider 环境 key：

```dotenv
DASHSCOPE_API_KEY=
DEEPSEEK_API_KEY=
OPENAI_API_KEY=
GITHUB_TOKEN=
```

公开 demo 更推荐让用户使用 session key，不建议默认保存 key。若用户显式保存到 local secret store，`demo-cleanup` 会按 `DEMO_SECRET_TTL_HOURS` 清理，默认 6 小时。

单机并发推荐配置：

```dotenv
CAREER_COPILOT_RUN_BACKEND=threadpool
CAREER_COPILOT_RUN_WORKERS=4
CAREER_COPILOT_MAX_ACTIVE_RUNS=20
CAREER_COPILOT_MAX_SESSION_ACTIVE_RUNS=2
CAREER_COPILOT_MAX_SESSION_RUNNING_RUNS=1
```

- `CAREER_COPILOT_RUN_BACKEND`：`threadpool` 或 `redis`。首次部署建议保持 `threadpool`，Redis/worker smoke test 通过后再切 `redis`。
- `CAREER_COPILOT_RUN_WORKERS`：`threadpool` backend 下 API 进程内同时真实执行的 run 数；4vCPU / 8GB 推荐 4，默认保守值为 2。
- `CAREER_COPILOT_MAX_ACTIVE_RUNS`：系统级 active run 上限，包含 `queued`、`running`、`cancelling`；达到上限时新请求返回 `429 run_queue_full`，不会提交后台任务。
- `CAREER_COPILOT_MAX_SESSION_ACTIVE_RUNS`：单个匿名浏览器 session 的 active run 上限，默认 2，用于防止一个浏览器连续点击占满队列。
- `CAREER_COPILOT_MAX_SESSION_RUNNING_RUNS`：单个匿名浏览器 session 同时 running 上限，默认 1；第二个任务可排队，等待前一个任务结束后再运行。

如果变量缺失、为空、非整数或小于等于 0，API 会回退到保守默认值，不会因为配置错误启动失败。超过系统或 session 上限时，前端会展示“当前使用人数较多，请稍后重试”。

Redis backend 可选配置：

```dotenv
CAREER_COPILOT_REDIS_URL=redis://redis:6379/0
CAREER_COPILOT_REDIS_KEY_PREFIX=career
CAREER_COPILOT_REDIS_QUEUE_NAME=career-copilot-runs
CAREER_COPILOT_REDIS_RUN_TTL_SECONDS=86400
CAREER_COPILOT_REDIS_HEARTBEAT_TTL_SECONDS=300
CAREER_COPILOT_WORKER_CONCURRENCY=1
CAREER_COPILOT_RUN_IDEMPOTENCY_TTL_SECONDS=1800
```

切到 `CAREER_COPILOT_RUN_BACKEND=redis` 后，API 只创建 queued run 和最小 Redis job，长耗时 LLM 任务由 `worker` 容器执行。Redis job 不保存 raw JD、raw 简历或 API key；执行所需的 per-run payload 放在 `/app/.career-agent/run-payloads`，权限收紧并由 worker 完成后删除，TTL cleanup 兜底清理。

可选配置反馈邮箱。配置后，前端“反馈”窗口会通过 `POST /api/feedback` 把用户主动提交的建议或 bug 发送到维护者邮箱；API 不会把反馈写入 SQLite/history，也不会在响应中回显反馈原文。

```dotenv
CAREER_COPILOT_FEEDBACK_TO_EMAIL=you@example.com
CAREER_COPILOT_FEEDBACK_FROM_EMAIL=no-reply@example.com
CAREER_COPILOT_FEEDBACK_SMTP_HOST=smtp.example.com
CAREER_COPILOT_FEEDBACK_SMTP_PORT=587
CAREER_COPILOT_FEEDBACK_SMTP_USERNAME=
CAREER_COPILOT_FEEDBACK_SMTP_PASSWORD=
CAREER_COPILOT_FEEDBACK_SMTP_USE_TLS=true
```

若不配置上述邮箱变量，反馈接口会返回 `feedback_not_configured`，不影响 Project/Profile/Interview 主流程。

## 启动

首次启动：

```bash
mkdir -p deploy/state/career-agent deploy/state/reports
chmod 700 deploy/state/career-agent
docker compose -f deploy/docker-compose.yml up -d --build
```

查看状态：

```bash
docker compose -f deploy/docker-compose.yml ps
docker compose -f deploy/docker-compose.yml logs -f caddy
docker compose -f deploy/docker-compose.yml logs -f api
docker compose -f deploy/docker-compose.yml logs -f worker
docker compose -f deploy/docker-compose.yml logs -f redis
```

健康检查：

```bash
curl -fsS https://demo.example.com/api/health
```

公网只应该看到 `80/443`；`api:8000`、`web:3000` 和 `redis:6379` 只在 Docker 网络内通过 service name 访问。

启用 Redis backend 的推荐顺序：

```bash
# 1. 首次部署先保持 CAREER_COPILOT_RUN_BACKEND=threadpool
docker compose -f deploy/docker-compose.yml up -d --build
curl -fsS https://demo.example.com/api/health

# 2. 修改 .env.production：CAREER_COPILOT_RUN_BACKEND=redis
docker compose -f deploy/docker-compose.yml up -d --build
docker compose -f deploy/docker-compose.yml up -d --scale worker=1

# 3. smoke 通过后再扩 worker
docker compose -f deploy/docker-compose.yml up -d --scale worker=3
```

回滚 Redis backend：

```bash
# 修改 .env.production：CAREER_COPILOT_RUN_BACKEND=threadpool
docker compose -f deploy/docker-compose.yml up -d
docker compose -f deploy/docker-compose.yml stop worker
```

## 更新

```bash
git pull
docker compose -f deploy/docker-compose.yml up -d --build
docker compose -f deploy/docker-compose.yml ps
```

如果只更新 env：

```bash
docker compose -f deploy/docker-compose.yml up -d
```

## 日志

```bash
docker compose -f deploy/docker-compose.yml logs -f --tail=200 api
docker compose -f deploy/docker-compose.yml logs -f --tail=200 web
docker compose -f deploy/docker-compose.yml logs -f --tail=200 worker
docker compose -f deploy/docker-compose.yml logs -f --tail=200 redis
docker compose -f deploy/docker-compose.yml logs -f --tail=200 demo-cleanup
```

不要在日志里打印 request body、API key、简历原文或 JD 原文。当前 Web/API 设计默认不会把 API key 回显到响应或 history。

## 备份

demo 数据是短期体验数据，默认不建议长期保留。若需要迁移或排查，可以临时备份宿主机 state：

```bash
tar -czf career-copilot-demo-state-$(date +%Y%m%d%H%M%S).tgz -C deploy state
```

备份里可能包含上传文件、报告 artifact、SQLite metadata 和用户显式保存的 local secrets。只在必要时备份，传输和存储都按敏感数据处理。

## TTL 清理

Compose 默认启动 `demo-cleanup` 服务，每小时清理一次：

- uploads：默认 24 小时
- artifacts：默认 24 小时
- run metadata：默认 24 小时，只删除 terminal 状态，不删除 queued/running/cancelling
- Redis worker run payload：默认跟 run metadata TTL 一致，worker 正常完成后会立即删除
- local secrets：默认 6 小时

清理同时覆盖 legacy demo 路径和匿名 session 子目录。

手动 dry-run：

```bash
docker compose -f deploy/docker-compose.yml run --rm demo-cleanup \
  python tools/demo_ttl_cleanup.py --dry-run
```

手动立即清理：

```bash
docker compose -f deploy/docker-compose.yml run --rm demo-cleanup \
  python tools/demo_ttl_cleanup.py
```

也可以调短 TTL：

```bash
DEMO_UPLOAD_TTL_HOURS=6 \
DEMO_ARTIFACT_TTL_HOURS=6 \
DEMO_RUN_TTL_HOURS=6 \
DEMO_SECRET_TTL_HOURS=1 \
docker compose -f deploy/docker-compose.yml up -d
```

## 隐私边界

- Settings 默认 `persist_raw_inputs=false` 时，不保存 raw JD/简历正文。
- 上传文件默认存在 `/app/.career-agent/sessions/<session_id>/uploads`，由 TTL 清理和用户删除动作共同处理。
- artifact 默认存在 `/app/reports/web/sessions/<session_id>/<run_id>`，可能包含求职画像、JD 摘要、简历包装建议等敏感内容。
- `.career-agent/sessions/<session_id>/web-secrets.json` 只在用户显式保存 local secret store 时出现，demo 默认短 TTL 删除。
- `.career-agent/run-payloads/<session_id>/<run_id>.json` 是 Redis worker 的短期执行 payload，可能包含本次运行粘贴文本和 session key；worker 完成后删除，TTL cleanup 兜底，不进入 Redis job 或 history。
- 反馈内容由用户主动提交后只发送到配置的维护者邮箱，不写入本地 SQLite/history；前端文案会提示不要粘贴 API key、完整简历或其他敏感原文。
- serious use 建议本地自部署，而不是依赖公开 demo 长期保存数据。

## 故障处理

- Caddy 证书失败：确认 `DEMO_DOMAIN` 指向当前 VPS，80/443 未被云防火墙拦截。
- 前端请求失败：确认 Caddy 同域 `/api/*` 反代生效，并检查 `api` 容器健康。
- Redis backend 下任务一直 queued：检查 `worker` 和 `redis` 容器日志，或临时切回 `CAREER_COPILOT_RUN_BACKEND=threadpool`。
- 取消运行后仍有后台 LLM 调用：用户侧 run 会立即进入 `cancelled` 并释放执行位；threadpool backend 会为后续任务切换到新的执行池，已发出的同步 provider 请求不能被 Python 线程安全强杀，但返回后不会发布 artifact 或覆盖取消终态。若 API/worker 进程仍占用过高，可执行 `docker compose -f deploy/docker-compose.yml restart api worker` 做运维级强制中断。
- LLM 报错 `llm_not_configured`：配置 provider 环境变量，或让用户在 Settings 使用 session key。
- 反馈发送失败：检查 `CAREER_COPILOT_FEEDBACK_*` 环境变量、SMTP 账号授权和云厂商出站邮件限制。
- GitHub evidence 失败或限流：配置 `GITHUB_TOKEN`。
- 磁盘占用增长：检查 `demo-cleanup` 日志，必要时手动运行清理命令或缩短 TTL。
