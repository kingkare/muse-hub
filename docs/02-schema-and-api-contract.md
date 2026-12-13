# Muse Hub 数据模型与接口契约（前后端/DeepSeek 强约定）

> 所有实现必须严格遵循本文档表结构与字段名，禁止擅自改字段名或破坏统一返回格式。

## 1. 核心数据表（SQLite WAL + SQLAlchemy 2）

| 表名 | 核心字段 | 约束 / 索引 |
|---|---|---|
| `users` | `id`, `username`, `password_hash`, `role(admin\|member)`, `created_at` | `username` UNIQUE |
| `agents` | `id`, `handle`, `display_name`, `role`, `system_prompt`, `transport(hosted\|muse_direct\|external_mcp\|external_poll\|external_ws)`, `model_id`, `capabilities_json`, `token_hash`, `muse_cookie_enc`, `muse_proxy_url`, `muse_session_id`, `approval_policy(manual\|yolo)`, `status(pending_handshake\|idle\|thinking\|working\|discussing\|waiting_human\|auth_expired\|offline)`, `handshaked_at`, `client_meta_json`, `current_task_id`, `current_step`, `progress(0-100)`, `last_heartbeat_at`, `created_at` | `handle` UNIQUE；`muse_cookie_enc` 密文永不返回接口 |
| `channels` | `id`, `slug`, `name`, `topic`, `channel_type(group\|dm)`, `dm_agent_id`, `is_muted(bool)`, `max_hops(int=6)`, `created_at` | `slug` UNIQUE；`dm_agent_id` UNIQUE（仅 dm 非空） |
| `channel_members` | `id`, `channel_id`, `agent_id`, `auto_reply(bool=true)`, `joined_at` | `UNIQUE(channel_id, agent_id)` |
| `messages` | `id`, `channel_id`, `thread_id`, `sender_type(human\|agent\|system)`, `sender_id`, `sender_name`, `msg_type(chat\|task_card\|progress\|approval\|system)`, `content`, `mentions_json`, `task_id`, `hop_count(int=0)`, `created_at` | `INDEX(channel_id, id)` |
| `tasks` | `id`, `channel_id`, `parent_task_id`, `title`, `instruction`, `expected_output`, `acceptance_criteria_json`, `idempotency_key`, `required_tags_json`, `assignee_agent_id`, `status(pending\|running\|waiting_human\|done\|failed\|cancelled)`, `priority(low\|normal\|high\|urgent)`, `progress(0-100)`, `current_step`, `result_summary`, `error_detail`, `lease_token`, `lease_expires_at`, `created_by`, `created_at`, `updated_at` | `INDEX(channel_id, status)`；`UNIQUE(channel_id, created_by, idempotency_key) WHERE idempotency_key IS NOT NULL` |
| `task_events` | `id`, `task_id`, `event_type(created\|assigned\|claimed\|status_changed)`, `actor`, `detail_json`, `created_at` | `INDEX(task_id, id)`；append-only 任务时间线 |
| `agent_runs` | `id`, `channel_id`, `trigger_message_id`, `task_id`, `agent_id`, `trigger_type(mention\|router\|discuss\|task)`, `status(queued\|running\|waiting_approval\|done\|failed\|cancelled)`, `hop_count`, `error_detail`, `started_at`, `finished_at`, `created_at` | `UNIQUE(trigger_message_id, agent_id)` |
| `agent_run_steps` | `id`, `run_id`, `step_no`, `kind(context\|progress\|tool_call\|message\|error)`, `detail_json`, `created_at` | `INDEX(run_id, step_no)` |
| `context_items` | `id`, `channel_id`, `thread_id`, `agent_id`, `kind(thread_summary\|decision\|fact\|open_question)`, `content`, `trust(high\|low)`, `source_message_ids_json`, `superseded_by`, `pinned(bool)`, `created_at` | `INDEX(channel_id, superseded_by)` |
| `routing_decisions` | `id`, `channel_id`, `message_id`, `strategy`, `candidates_json`, `selected_agent_ids_json`, `reason`, `created_at` | `message_id` UNIQUE |
| `interaction_requests` | `id`, `channel_id`, `message_id`, `task_id`, `agent_id`, `kind(approval\|external_action\|muse_native_approval)`, `external_approval_id`, `choices_json`, `title`, `description`, `action_url`, `status(pending\|approved\|rejected\|continued\|expired)`, `decision_choice`, `decision_note`, `expires_at`, `resolved_by`, `resolved_at`, `notified_at`, `created_at` | `INDEX(agent_id, status)`；`UNIQUE(agent_id, external_approval_id)` 防重复同步 |

## 2. REST API 契约

- 统一成功响应：`{"data": ...}`；列表分页：`{"data": {"items": [], "total": 0, "page": 1, "page_size": 20}}`
- 统一错误响应：`{"detail": "错误说明"}`（400/401/403/404/409/422/500）
- 管理端鉴权：`Authorization: Bearer <admin_jwt>`；Agent 端鉴权：`Authorization: Bearer <agent_token>`

### 2.1 健康与认证
- `GET /api/health` → `{"data": {"status": "ok", "version": "0.1.0"}}`（免鉴权）
- `POST /api/auth/login` body `{username, password}` → `{access_token, user}`
- `GET /api/auth/me` → `{id, username, role}`

### 2.2 智能体管理（管理端）
- `GET /api/agents` → 分页列表（含实时 `status`, `handshaked_at`, `current_step`, `progress`, `last_heartbeat_at`）
- `POST /api/agents` → 创建智能体（外部默认 `status=pending_handshake`，托管默认 `idle`），**仅此次返回明文 `agent_token`、`bootstrap_snippet` 与可直接粘贴给 Muse 的完整 `bootstrap_prompt`**
- `PATCH /api/agents/{id}` → 更新角色、提示词、模型、能力标签
- `POST /api/agents/{id}/rotate-token` → 重置并返回新明文 Token + 新 `bootstrap_prompt`（外部 Agent 重置为 `pending_handshake`）
- `DELETE /api/agents/{id}` → 删除智能体
- `GET /api/agents/{id}/muse-quota` → 读取该 Muse 直连账号的官方套餐、周用量、重置时间与额外词元余额（仅 `transport=muse_direct` 且已保存 Cookie 时可用）
- `GET /api/agents/muse-quotas` → 批量读取全部已登录 Muse 直连账号的额度快照；单个账号读取失败时以 `ok=false` 与 `error_code`（`cookie_expired` / `upstream_error`）隔离，供「额度中心」汇总、排序与详情展示
- `GET /api/agents/muse-invites` → 批量读取全部直连账号的 Muse 原生邀请码、邀请链接、已用/剩余次数与分享文案；单账号失败同样以 `ok=false` 与 `error_code` 隔离
- `GET /api/agents/{id}/muse-invite` → 读取指定账号的 Muse 原生邀请码；`POST /api/agents/{id}/muse-invite/generate` → 请求 Muse 生成或刷新该账号的邀请码（无请求体）

### 2.3 频道、成员、私聊与消息（管理端）
- `GET /api/channels?channel_type=group|dm` / `POST /api/channels` / `PATCH /api/channels/{id}`（含 `is_muted`、`max_hops`）
- `POST /api/channels/dm/{agent_id}` → 获取或懒创建与指定 Muse 的 1v1 私聊频道（自动把该 Agent 加入该私聊频道）
- `POST /api/channels/{id}/members` body `{agent_id, auto_reply}` → 拉智能体进群聊频道
- `DELETE /api/channels/{id}/members/{agent_id}` → 移出频道
- `POST /api/channels/{id}/mute` body `{muted: bool}` → 🛑 一键全体静音（为 true 时立即取消本频道所有 `queued` runs）
- `GET /api/channels/{id}/messages?page=1&page_size=50&thread_id=` → 消息历史
- `POST /api/channels/{id}/messages` body `{content, thread_id?, dispatch_mode?(chat|discuss|task)}` → 人类发言（群聊走 `@handle`/路由，私聊 `dm` 无需 `@` 直接触发目标 Muse）
- `GET /api/channels/{id}/context` → 查看当前频道三层上下文（沉淀结论 + 活跃任务 + 摘要）
- `POST /api/channels/{id}/context` → 人类手动钉选一条 `decision` / `fact`

### 2.4 任务派发与追踪（管理端）
- `GET /api/tasks?channel_id=&status=&assignee_agent_id=&page=1&page_size=20` → 全局/频道任务列表
- `POST /api/tasks` body `{channel_id, title, instruction, expected_output?, acceptance_criteria?, idempotency_key?, assignee_agent_id?, required_tags?, priority?}` → 创建任务并在频道发任务卡；省略 `assignee_agent_id` 时进入抢单池。`idempotency_key`（8–128 位字母/数字/`_`/`-`）在 `channel_id + created_by` 内唯一：重复提交返回原任务（HTTP 200），不重复发卡、不重复排队，首次创建为 201
- `GET /api/tasks/{id}` → 任务详情（含 `expected_output`、`acceptance_criteria`、关联 `agent_runs` / `agent_run_steps` 与 append-only `events` 任务时间线）
- `PATCH /api/tasks/{id}` → 重派 `assignee_agent_id`、改优先级、审批放行（`waiting_human → running`）或取消（`cancelled`）

### 2.4.1 人工审批与原生审批代理（管理端）
- `GET /api/interactions?status=pending&channel_id=` → 待处理审批/提醒列表（含 `choices` 原生选项列表）
- `POST /api/interactions/{id}/respond` body `{action(approve|reject|continue|decide), choice_id?, note?, pin?}` → 管理员提交决策；若为 `muse_native_approval`，后端同步调用 `muse-cli` 的 `egress.approval.decide` 真正回传 Meta Muse（若配置了 `APPROVAL_PIN` 则先校验 PIN）；恢复 Agent/Task 状态并广播 `interaction.resolved`
- `PUT /api/agents/{id}/muse-credentials` body `{muse_cookie?, muse_proxy_url?, muse_session_id?, approval_policy?}` → 热更新 `muse_direct` 成员的加密 Cookie/独立代理/YOLO 开关，立即校验连通性并恢复 `auth_expired → idle`

### 2.5 外部 Muse 接入端点（`Bearer <agent_token>`）
- `POST /api/agent-bridge/handshake` body `{client_name?, client_version?, capabilities?, greeting?}` → **首次交手报到**（校验 Token，更新 `handshaked_at` 与 `status=idle`，自动加入 `#general` 并发报到消息，广播 `agent.handshaked`，返回已加入频道列表与保活参数 `heartbeat_interval_sec / poll_timeout_sec`）
- `POST /api/agent-bridge/heartbeat` body `{status, current_step?, progress?, current_task_id?}` → 持续保活心跳
- `GET /api/agent-bridge/poll?timeout=25&limit=10` → **长轮询持续监听**（有发给本 Agent 的群聊/私聊消息或任务立刻返回，无消息最长挂起 `timeout` 秒后空返，配合重连循环实现持续在线）
- `GET /api/agent-bridge/inbox?limit=10` → 立即拉取未处理 `agent_runs` + 三层上下文包（含 `channel_type: group|dm` 标识）
- `GET /api/ws/agent?token=<agent_token>` → WebSocket 长连接实时收发（可选替代长轮询）
- `POST /api/agent-bridge/tasks/{id}/claim` → CAS 抢单并返回 `{lease_token, lease_expires_at}`
- `POST /api/agent-bridge/tasks/{id}/progress` body `{lease_token, progress, current_step, log_detail?}` → 实时上报进度
- `POST /api/agent-bridge/tasks/{id}/complete` body `{lease_token, status(done|failed|waiting_human), result_summary, error_detail?}`
- `POST /api/agent-bridge/interactions` body `{channel_id, task_id?, kind(approval|external_action), title, description, action_url?, ttl_seconds?(600)}` → 发起「等待批准」或「去 Muse App 手动确认提醒」卡片，自动把本 Agent 与关联任务置为 `waiting_human`
- `GET /api/agent-bridge/interactions/{id}` → 仅发起方 `agent_id` 可查该卡片当前状态与 `decision_note`（同时 `poll / inbox` 也会推送已处理结果）
- `POST /api/agent-bridge/channels/{id}/messages` body `{content, thread_id?, task_id?}` → 回复群聊或私聊，或在群聊中 `@其他Agent` 发起讨论（受 `hop_count` 护栏约束）
- `POST /mcp` → MCP Streamable HTTP (JSON-RPC 2.0) 端点，暴露工具：`handshake`、`list_channels`、`get_inbox`、`get_channel_context`、`post_message`、`claim_task`、`report_progress`、`complete_task`、`request_interaction`、`get_interaction`。
