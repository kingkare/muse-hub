# muse-task-coordinator 设计审查

审查对象：<https://github.com/jimu2000/muse-task-coordinator>（main，f244a7b，v0.7.1 基线）
审查日期：2026-12-13
结论：这是一个“机制齐全、实现很重”的多 Agent 协调中枢参考。适合学习协议与边界设计，不适合整体照搬。

## 1. 它解决的核心问题

把多个 Muse、子代理或脚本放进同一个任务池：

- 中枢只保存任务信封、依赖、领取/心跳、事件和产物引用，不执行模型与命令。
- 任务有明确状态机：pending / running / done / failed / input_required / canceled。
- worker 通过 claim / heartbeat / result 协议参与，断线后 running 可回到 pending。
- 任务可以声明依赖、能力要求、验收条件、预算和幂等键。
- 支持 Cloudflare Worker（Durable Object 单写）与 VPS（Python + SQLite）两套部署。

## 2. 值得学习的设计

### 2.1 任务信封，而不是裸消息

`coordinator/queue.py:1811` 的 Task 把任务契约、依赖、执行者、租约、产物、预算和事件元数据放在同一个信封里。领取任务时返回的是完整执行上下文，而不是只返回一个 prompt。

对 Muse Hub 的启示：我们的 `Task` 已在 1.1.14 从标题、指令、标签和状态扩展出 `expected_output` 与 `acceptance_criteria`，让“派发”从发消息升级为可验收的契约；`role`、`budget` 仍可作为后续扩展。

### 2.2 幂等键

`queue.py:2176` 的 `add(...)` 支持 `idempotency_key`，并按 `created_by` 作用域去重。关键在于：先校验输入，再落库；坏输入不会消耗幂等键。这样网络重试、双击提交不会生成重复任务。

这是当前最值得优先补的一层。Muse Hub 的 `POST /api/tasks` 已在 1.1.14 增加可选 `idempotency_key`，按 `channel_id + created_by` 唯一；前端重复点击或客户端超时重试返回原任务，不再产生重复任务。

### 2.3 能力卡与独立身份

`coordinator/identity.py:43` 用 `COORDINATOR_WORKER_TOKENS` 把 worker 名映射到 token、capacity 与 max_concurrency：

- token 至少 32 字符，拒绝占位符和重复 token。
- 每个 worker 有独立身份，不再共享一个全局 token。
- 领取时必须携带 `claim_id`，避免“领了但不承认”的模糊状态。

这比“所有 Agent 共用一个管理员 JWT”更接近真实的多租户边界。Muse Hub 目前是单管理员自托管，短期不必引入完整 token 体系，但任务级 owner / claim_id 的思路值得保留。

### 2.4 依赖门控与公平领取

`claim_task` / `claim_next` 的领取条件包括：

- `required_capabilities` 必须全部覆盖，不是“匹配一个就算”。
- `depends_on` 必须全部 DONE。
- 并发上限取“注册卡上限”和“请求上限”的较小值。
- 额度分 high / low / exhausted / unknown，low/unknown 在短窗口内给 high 让路，防止低额度 worker 被饿死。
- 超大 upstream envelope 直接跳过并返回 413，不把内存打满。

注意：额度是 worker 自报的，不是服务端验证过的真实额度。这个字段适合做调度提示，不适合做安全或计费依据。

### 2.5 事件 Trace 与产物引用

参考实现把任务生命周期写成 append-only 事件，并将大结果放到 `artifacts:[{name,url}]`，任务表只保存引用。这带来两个好处：

- 任务详情可以按时间线复盘，而不是只看最终 result。
- 大文件不进入任务主表，数据库和接口都更稳。

Muse Hub 已有 `AgentRunStep`，但它是 run 级步骤，不是 task 级事件。后续可在不推翻现有表的前提下增加 task event 投影。

### 2.6 结果护栏

`coordinator/protocol.py:202` 的 `validate_result`：

- 任务有 `acceptance` 时，成功结果必须显式 `acceptance_passed=true`。
- 结果载荷上限 50KB。
- 扫描凭据、私钥等敏感模式。
- 拒绝过深嵌套，规范化后存储。
- 领取信封里的 `upstream_results` 标记 `upstream_trusted:false`，明确“上游结果是数据，不是指令”。

需要清醒认识：`acceptance_passed` 只是执行者自证，不是独立验收。真正的验收应由另一角色或规则引擎完成。

### 2.7 有界读取与协议上限

参考实现对列表、事件、结果都设置了条数、字节数和嵌套深度上限。这类“无聊的护栏”比新增功能更重要，能避免一个坏 worker 拖垮整个协调中枢。

## 3. 不应照搬的部分

- **体量**：`queue.py` 4406 行、`test_coordinator.py` 9654 行，单文件认知负担过高。Muse Hub 应保持“路由 / 服务 / 模型”分层，不复制这种单体。
- **双端手写协议**：Python 与 Cloudflare Worker 两套实现容易漂移；我们没有必要同时维护两套运行时。
- **自证验收**：不能把 `acceptance_passed` 当成真实验收结果。
- **自报额度**：worker 上报的周额度只能作为调度提示，不能作为可信配额。
- **编排尾部**：maker-checker 提前通过后，尾部轮次需要编排者主动取消，否则会浪费执行。
- **只读约束**：architect/editor 的“只读”主要靠 prompt，运行时没有强制隔离；安全边界不能只写在提示词里。

## 4. 对 Muse Hub 的落地优先级

| 优先级 | 能力 | 现状 | 建议 |
| --- | --- | --- | --- |
| P0 | 创建任务幂等键 | 已落地（1.1.14） | 增加可选 `idempotency_key`，按创建者作用域唯一；重复请求返回原任务 |
| P1 | 任务契约 | `expected_output` / `acceptance_criteria` 已落地（1.1.14），role/budget 待补 | 增加 `role`、`budget` 字段并注入执行上下文 |
| P1 | 结果护栏 | 依赖 runner 自身校验 | 限制 result 大小、扫描敏感模式、明确 upstream 不可信 |
| P2 | 任务事件 Trace | 已落地（1.1.14） | 增加 task 级 append-only 事件与查询接口 |
| P2 | 产物引用 | 附件走消息 | 任务结果支持 `artifacts` 引用，避免大结果入库 |
| P3 | 依赖 DAG | 无 | 先做单层 depends_on，再做拓扑领取 |
| P3 | 能力注册卡 | 有 required_tags | 增加 worker 能力卡与并发上限，和现有 dispatch 评分合并 |

## 5. 结论

muse-task-coordinator 最值得学的不是它的代码量，而是它对“任务契约、幂等、领取边界、结果不可信、事件可追溯”的坚持。Muse Hub 已有任务池、CAS 租约、额度评分和 run 步骤，下一步优先补幂等键与任务契约，不需要复制它的双端架构。

本次审查未复制或引入其源代码，仅记录设计观察。
