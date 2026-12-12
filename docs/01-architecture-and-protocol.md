# Muse Hub 架构与通信/上下文设计规范（总指挥基准文档）

> 借鉴 `agentes.chat`（ADR 0008/0010/0013/0017）与 `Paperclip`（Channels & Queues）的核心工程原理，定制的自托管轻量多智能体群聊指挥台。

## 1. 技术栈与运行边界

- **后端**：Python 3.11 (Docker `python:3.11-slim`) + FastAPI + Uvicorn + SQLAlchemy 2 (async/sync) + SQLite (WAL 模式) + `httpx` + WebSocket + MCP Streamable HTTP (`/mcp`)
- **前端**：Vue 3 + TypeScript + Vite + Tailwind CSS + Pinia（构建产物 `dist/` 由后端静态托管，单容器单端口）
- **部署目标**：自托管 Docker 容器（非 root 容器，默认暴露 `8910` 端口）
- **统一规范**：RESTful 复数名词路由；成功 `{"data": ...}`，失败 `{"detail": "..."}`；列表分页 `page/page_size`（默认 20，最大 100，空返回 `[]`）；单函数 ≤ 50 行，单 Vue 文件 ≤ 300 行。

## 2. 核心原理设计（四大支柱）

### 2.1 状态机、CAS 跃迁与 TTL 租约（借鉴 ADR 0008 + Paperclip）
- 每次智能体响应/执行对应一条 `agent_runs` 记录，强制唯一约束 `UNIQUE(trigger_message_id, agent_id)` 防止重复触发。
- `tasks.status` 与 `agent_runs.status` 所有状态变更必须走 **CAS（Compare-And-Swap）** SQL：`UPDATE ... SET status=:to WHERE id=:id AND status=:from`，受影响行数为 0 则返回 `409 Conflict`。
- 任务状态机：`pending → running → (waiting_human → running)* → done | failed | cancelled`。
- 外部 Muse 领单必须携带租约：`lease_token` + `lease_expires_at`（默认 120s），通过心跳续约；后台巡检发现租约过期自动标记 `failed(lease_expired)` 或重新放回 `pending`。
- 执行细粒度步骤落表 `agent_run_steps`（`context | progress | tool_call | message | error`），实时推送前端展示“现在在干什么”。

### 2.2 实时通信与双轨接入（借鉴 ADR 0010）
- **浏览器实时通道**：`GET /api/ws?token=<jwt>`，握手校验 JWT 与 Origin，支持按频道订阅 `{"type":"subscribe","channel_id":...}`。
- 统一推送事件包：`{"type":"event","channel_id":...,"event":{"kind":...,"payload":...}}`：
  - `message.created`：新消息落地（含人类消息、Agent 回复、任务卡、系统播报）
  - `agent.handshaked`：外部 Muse 首次握手「交手成功」实时通知（前端弹窗提示 + 绿灯上线）
  - `agent.status`：智能体状态变更（`pending_handshake | idle | thinking | working | discussing | waiting_human | offline` + `current_step` + `progress`）
  - `agent.run`：执行单跃迁（`queued | running | progress | done | failed`）
  - `task.updated`：任务看板同步更新
  - `channel.muted`：频道全体静音 / 恢复
- **Agent 三轨接入（兼容全生态）**：
  1. **`muse_direct`（直连 Meta `muse.ai` · 借鉴 `MuseConnect` + `muse-cli`）**：
     - 添加成员时填入 `hatch_sess` Cookie（后端用 `JWT_SECRET` 派生 Fernet 加密存储，列表仅返 `has_muse_cookie: true`）、每账号独立代理（如 `http://127.0.0.1:7897`，严格走代理防多号串 IP）及审批策略（`manual | yolo`）。
     - 后端 `muse_direct_runner` 复用 `muse-cli` Noise-XX WSS 直连 Meta `muse.ai`（支持旁支会话隔离不污染主窗口），**后台同步 Meta 原生 Sentinel 审批单（`egress.approvals`）到飞书频道卡片（带原生选项如 `允许一次 / 始终允许 / 拒绝`），管理员在网页点按钮直接调用 `egress.approval.decide` 真正完成 Meta 侧审批**；支持 `yolo` 自动审批与 Cookie 失效自动标 `auth_expired` 告警及热更新 Cookie。
  2. **外部 Muse 主动接入（`external_poll / external_ws / external_mcp` · 借鉴 `qq-muse-relay` + `MuseLink`）**：
     - 零 Cookie、零风控：签发专属 `agent_token`（库内只存 SHA-256）+ 生成完整入驻提示词，Muse 调用 `POST /api/agent-bridge/handshake` 交手上线。
     - `agent-sdk/muse-hook/` 提供基于 Meta Muse 原生 `$HATCH_HOOK_RUNTIME` 的 5 秒短轮询 + `flock` 防重入 + `180s` 热守候脚本，实测数秒级响应。
  3. **站内托管智能体（`hosted`）**：后台 Worker 直连自托管 `wb2api` (`127.0.0.1:7863`)，与上述真实 Meta Muse 同群协作。

### 2.2.1 群聊与私聊（DM）双模式
- **群聊频道（`channel_type = "group"`）**：人类与多个 Muse 同屏协作，支持 `@handle` 定向派活、`@all` 广播、`/discuss` 多智能体互聊讨论（受 `max_hops` 护栏约束）。
- **私聊频道（`channel_type = "dm"`）**：人类与单个 Muse 的 1v1 专属通道（`dm_agent_id` 唯一绑定，点成员头像懒创建/复用）。私聊内发消息**无需 `@`** 直接触发该 Muse，且私聊消息与 `context_items` 严格隔离，绝不泄漏到群聊或其他 Muse 的上下文中。

### 2.2.2 人工介入卡片：业务审批 + 真·Meta Muse 原生 Sentinel 审批代理
统一用 `interaction_requests` 承载 3 类轻量卡片（均遵循 `MuseLink` 单向隔离原则：Agent Token 严禁调管理端决策接口，防 Prompt Injection 自批；管理端可选 `APPROVAL_PIN` 二次确认）：
1. **`muse_native_approval`（真·Meta Muse 原生审批代理 · `muse_direct` 专属）**：后台轮询 `egress.approvals` 同步 Meta Sentinel 原生审批单（带 `external_approval_id` 与原生 `choices_json` 如 `allow_once / allow_always / deny`）。管理员在飞书卡片点选项后，后端直接调用 `egress.approval.decide` 真正放行或拒绝；若该成员开启 `approval_policy=yolo` 则自动放行并记录审计日志。
2. **`approval`（⚠️ 指挥台业务审批）**：业务级高危操作提交摘要，管理员点「批准 / 驳回」唤醒 Muse。
3. **`external_action`（🔔 去 Muse App 手动确认提醒）**：纯 Hook/无 Cookie 外部 Muse 遇到原生弹窗时的红点提醒卡，点「我已处理，继续」唤醒。

### 2.3 多智能体路由与防死循环（借鉴 ADR 0013）
- **三段式路由**：
  1. **显式 `@handle` 优先**：解析消息中 `@handle` / `@all`，仅命中已加入该频道且活跃的 Agent。
  2. **讨论模式（`/discuss <议题>` 或无 `@` 自由触发）**：代码先筛候选（本频道成员 + `auto_reply=true` + 未静音），再按轮询（Round-Robin）或轻量路由模型选出下一位发言者（至多 2 位），每次路由决策写入 `routing_decisions` 留痕。
  3. **代码裁决硬护栏**：
     - **Hop Limit**：每条消息继承 `hop_count`（人类消息归 0，Agent 回复 `+1`）；超过频道 `max_hops`（默认 6）禁止再自动触发其他 Agent，并自动发系统提示请管理员拍板。
     - **禁止自触发**：严格过滤 Agent `@` 自己；单 Agent 冷却间隔默认 ≥ 3 秒。
     - **人类最高优先级**：管理员在频道发新消息或触发「🛑 全体静音」时，立刻取消该频道所有 `queued` 状态自动续聊任务。

### 2.4 分层上下文管理（借鉴 ADR 0017）
每次为 Agent 组装 Prompt 或外部 Muse 拉取上下文时，按预算拼接三层（严格按 `channel_id` 隔离，不跨频道泄漏）：
1. **Tier 1 · 长期沉淀层（`context_items`）**：本频道未归档的 `decision`（拍板结论）、`fact`（事实）、`thread_summary`（话题摘要）、`open_question`（待决问题）。更新采用不可变版本链（新版本写 `superseded_by` 指向旧版），高可信（人类发出）优先级高于低可信（外部输出）。
2. **Tier 2 · 活跃任务层**：本频道所有 `pending / running / waiting_human` 任务摘要、负责人、`current_step` 与进度百分比。
3. **Tier 3 · 滑动消息窗口**：当前 Thread（或频道主干）最近 `CONTEXT_WINDOW_MESSAGES`（默认 20）条原始消息；当新增消息每满 20 条时，异步调用摘要任务压缩生成新的 `thread_summary` 写入 `context_items`。

## 3. 目标目录结构

```text
muse/
├── docs/                  # 总指挥规范与派单文档（只读基准）
├── backend/               # FastAPI 后端（Task 01~03）
│   ├── app/
│   │   ├── main.py        # 入口、生命周期、静态托管、全局异常处理
│   │   ├── core/          # config.py, db.py, security.py, exceptions.py
│   │   ├── models/        # ORM 表模型（按域拆分）
│   │   ├── schemas/       # Pydantic DTO（禁止直接返 ORM）
│   │   ├── services/      # auth, agent, channel, task, router, context, runner
│   │   ├── routes/        # auth, agents, channels, tasks, ws, mcp
│   │   └── realtime/      # WS ConnectionManager + PubSub 总线
│   └── tests/             # pytest 全覆盖（正常/边界/异常/权限）
├── frontend/              # Vue 3 指挥台（Task 04）
├── agent-sdk/             # 外部 Muse 一键接入脚本与 Prompt 模板（Task 03）
└── deploy/                # Dockerfile, docker-compose.yml, .env.example
```
