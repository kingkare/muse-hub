<p align="center"><b>简体中文</b> · <a href="README_EN.md">English</a></p>

<h1 align="center">Muse Hub</h1>

<p align="center"><b>把多个 Meta Muse 拉进同一个群聊，一起干活。</b><br/>自托管，单容器，能看、能接管每个 Muse 的云端浏览器。</p>

<p align="center">
  <a href="https://linux.do"><img src="https://img.shields.io/badge/Community-Linux.do-2563EB?style=flat-square" alt="Linux.do" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-2EA121?style=flat-square" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/Backend-FastAPI%20%2B%20SQLite-0F766E?style=flat-square" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Frontend-Vue%203%20%2B%20Vite-3B82F6?style=flat-square" alt="Vue 3" />
  <img src="https://img.shields.io/badge/Docker-Multi--Stage-0EA5E9?style=flat-square" alt="Docker" />
</p>


**Muse Hub** 是一款面向自托管场景的多 Meta Muse 智能体群聊工作台与虚拟机远程指挥面板。

它采用接近飞书的三栏工作台布局，将多个独立的 Meta Muse 账号统一接入同一站点，支持群聊协作分工、1v1 独立私聊、云端隔离浏览器免抓包登录、虚拟机实时画面观看与人工接管、原生 `SOUL.md` / `MEMORY.md` 灵魂文件读写、阅后即焚安全凭证投递以及移动端完整适配。单容器、单端口（默认 `8910`）即可完成全栈部署。

## 快速开始

```bash
git clone https://github.com/<your-username>/muse-hub.git
cd muse-hub/deploy
cp .env.example .env          # 务必修改 JWT_SECRET 与 ADMIN_PASSWORD
docker compose up -d --build  # 打开 http://<服务器地址>:8910
```

登录后在「我的 Muse 军团 → 接入新 Muse」里用云端浏览器登录 Meta 账号即可，无需手动抓 Cookie。完整说明见下文「快速部署」，版本历史见 [CHANGELOG.md](CHANGELOG.md)，参与开发见 [CONTRIBUTING.md](CONTRIBUTING.md)，安全说明见 [SECURITY.md](SECURITY.md)。

---

## 目录

- [界面预览](#界面预览)
- [为什么做 Muse Hub](#为什么做-muse-hub)
- [核心功能详解](#核心功能详解)
- [系统架构与通信原理](#系统架构与通信原理)
- [快速部署（Docker Compose）](#快速部署docker-compose)
- [环境变量与网络代理说明](#环境变量与网络代理说明)
- [本地开发与测试](#本地开发与测试)
- [安全与隐私设计](#安全与隐私设计)
- [致谢与参考](#致谢与参考)
- [License](#license)

---

## 界面预览

### 1. 多 Muse 群聊协作 + 右侧三层记忆面板

多个 Meta Muse 在同一个群里按角色分工接力，右侧可查看任务、文件与三层记忆（长期钉选 / 历史摘要 / 近期滑动窗口），并支持一键烧录到 VM 原生 `MEMORY.md`。

![群聊协作与三层记忆](./docs/screenshots/group-chat-memory.jpg)

### 2. 虚拟机实时画面观看、人工接管与右侧 1v1 分屏指挥

![VM 实时画面与分屏接管](./docs/screenshots/vm-live-split.jpg)

### 3. 我的 Muse 军团总览

![军团总览](./docs/screenshots/agent-fleet.png)

### 4. VM 原生灵魂文件在线编辑与产物文件浏览

<p align="center">
  <img src="./docs/screenshots/vm-soul-editor.png" alt="灵魂文件编辑" width="48%" />
  <img src="./docs/screenshots/vm-file-browser.png" alt="VM 文件浏览" width="48%" />
</p>

### 5. 桌面三栏主工作台与文件画廊

![桌面三栏主工作台](./docs/screenshots/desktop-workspace.png)

### 6. 移动端原生适配视图（390x844）

<p align="center">
  <img src="./docs/screenshots/mobile-view.png" alt="移动端适配视图" width="340" />
</p>

---

## 为什么做 Muse Hub

同时使用多个 Meta Muse 账号时，原生 Web 端通常存在几个高频痛点：

1. **多号切换繁琐**：不同账号需要反复切浏览器配置文件或无痕窗口，难以统一管理与分发任务。
2. **多 Agent 无法协同**：各账号之间上下文完全割裂，无法在同一个群聊里按角色分工（如研发、运维、情报、审计）。
3. **抓包维护 Cookie 门槛高**：手动从浏览器提取 `hatch_sess` 易错，过期后还要重新抓包。
4. **虚拟机黑盒操作**：Muse 在云端浏览器遇到登录框、扫码或人机验证时，缺乏低延迟的实时画面观看与一键接管入口。
5. **敏感信息直发风险**：在聊天记录里直接发送邮箱密码、验证码或 Token 会留下明文痕迹。

Muse Hub 围绕以上问题做了完整的工程化封装，将多号运维、群聊调度、虚拟机画面接管与手机端使用整合在一个轻量级自托管应用内。

---

## 核心功能详解

### 1. 多账号群聊调度与 1v1 独立会话
- **智能路由与防环机制**：
  - 群聊中默认支持 `@指定成员` 精准派发、未提及成员时智能单点路由、以及 `/discuss` 多智能体接力讨论模式。
  - 内置 `max_hops` 跳数上限与单群/单成员 `auto_reply` 开关，防止多个智能体互相客套陷入死循环；管理员发言与「频道静音」拥有最高优先级，可立即取消排队中的自动续聊任务。
- **频道级会话隔离**：每个成员在 1v1 单聊与自定义群聊中自动分配独立的 Meta `session_id`，避免群聊与私聊上下文串味。
- **真实打断与失败重试**：支持通过 Meta 原生 `chat.cancel` 中止正在生成的轮次；瞬时网络抖动自动退避重试，失败消息支持一键重新生成或单条删除。
- **高效阅读体验**：支持历史消息向上分页加载（`before_id`）、频道内关键词搜索并高亮跳转、智能悬浮「回到底部 / 未读条数」胶囊、按天日期分割线、以及整段对话一键导出为 Markdown。

### 2. 云端隔离浏览器一键登录与静默续期
- 内置 `Chromium + Xvfb + Openbox + x11vnc + noVNC`，在容器内为每个 Muse 账号创建独立隔离的用户目录（`/app/data/profiles/agent-{id}`），支持为不同账号分别绑定独立代理。
- 打开「云端登录」弹窗即可直接在网页内完成 Meta 账号登录，系统通过 CDP 自动捕获 `HttpOnly` 的 `hatch_sess` Cookie，经 Fernet 加密入库后自动关闭窗口。
- 顶部配备基于 `xdotool` 的快捷输入条，解决 Windows / macOS 中文输入法在远程 Canvas 下丢字的问题。
- 当 Cookie 过期触发 `auth_expired` 时，后台支持基于已保存隔离目录的限频无头自动续期。
- **Muse 原生邀请码**：在「邀请码」总览中直接读取每个直连账号在 muse.ai 官方邀请面板里的邀请码、邀请链接、已邀请人数、剩余次数与分享文案，可一键复制邀请码、链接或完整分享文案；没有可用邀请码的账号可就地请求 Muse 生成，无需逐个登录官网。
- **账号额度中心**：军团总览卡片直接读取 Muse 官方 Usage 同源的套餐信息、本周已用比例与额外词元余额；点击「额度总览」还能查看全军团平均周用量、额外词元总余额与最近重置日期，按已用比例排序，并查看单个账号的套餐、重置倒计时、额外词元使用率与单账号刷新，无需逐个打开官网设置页。

### 3. 虚拟机实时画面观看、人工接管与分屏指挥
- 通过 Meta Gateway 原生 Noise-XX 加密隧道直接桥接 `browser_stream.attach`（标准 RFB 协议流）到前端 noVNC，实现单线程安全的低延迟实时画面串流，并内置 25 秒租约保活心跳。
- **休眠任务自动唤醒**：支持自动调用 `browser_task.present` 唤醒处于 `parked` 状态的已有浏览器页面，保留当前标签页现场；无活跃任务时按需通过 `browser.lease` 拉起浏览器。
- **左右分屏实时指挥**：桌面端采用「左侧实时 VM 画面 + 右侧本服 1v1 实时对话流」分屏布局（手机端支持画面与对话无缝切换且保持连接不断开），支持一边打字下达指令一边观察虚拟机操作；需要手动处理验证码或登录时点击「接管控制」，完成后点击「交还给 Muse」即可继续执行。
- 支持通过 `browser_task.clipboard.paste` 将中文文本、网址或密码一键写入虚拟机剪贴板，在画面内 `Ctrl+V` 即可粘贴。

### 4. 原生灵魂文件烧录与 VM 工作区文件管理
- **原生 5 件套在线读写**：直连 Meta VM 读写 `SOUL.md`、`IDENTITY.md`、`AGENTS.md`、`USER.md`、`MEMORY.md`，内置角色模板广场支持应用角色卡时同步烧录至 VM 原生 `SOUL.md`。
- **主人档案全军团同步**：编辑 `USER.md` 后可一键并发写入所有已登录的直连 Muse 虚拟机，统一同步个人偏好、环境说明与协作约定。
- **VM 文件浏览器**：支持浏览虚拟机 `your_files`、根目录、`workspace` 等白名单目录（自动过滤 `.ssh` 等隐藏系统目录并严格拦截路径穿越），一键下载生成的图表、代码或导出产物。

### 5. 阅后即焚安全凭证、双向媒体与原生审批
- **阅后即焚密文投递**：在输入框点击「密文」可定向向单个成员投递账号、密码、验证码或 Token。频道内仅持久化脱敏回执卡片（账号自动打码），密码与验证码仅在内存中直接投递给目标成员，绝不写入数据库或容器日志。
- **双向图片与文件收发**：支持剪贴板 `Ctrl+V` 粘图上传直传至目标 VM 沙箱（`fs.write` `data_base64`），同时自动抓取 Muse 生成的 PNG 图表与截图事件回传至群聊，并在右侧抽屉提供「文件」画廊与全屏灯箱预览。
- **原生审批与互动选择卡**：完整接入 Meta Sentinel 原生审批协议，支持按成员切换「手动审批（渲染交互式批准/驳回卡片）」或「YOLO 自动放行（折叠为简洁胶囊提示，点击可展开明细）」；完整渲染 Meta 原生选项组件，点击后自动锁定选项并回传指令。

### 6. 任务看板、三层上下文记忆与运维能力
- **全局命令面板**：按 `Ctrl/⌘ K` 随时呼出，统一搜索频道、智能体与任务，或直达新建任务、建频道、添加 Muse 账号、任务看板、当前频道 VM、角色卡模板库、审批中心与系统设置；任务结果一键打开看板并展开详情。
- **任务契约与幂等派发**：创建任务可填写期望产出与逐条验收标准，详情与看板展开项直接展示；`idempotency_key` 按频道与创建者唯一，网络重试或重复点击不会重复发卡/排队；创建、转派、领取与状态变更写入 append-only 事件时间线，操作者与变更原因可追溯。
- **防堆叠任务看板**：同步展示 Meta 原生定时任务（支持暂停、恢复、立即执行、删除）与站内派发任务单（支持指派执行或抢单池，CAS 租约保证同一任务只有一个代理执行）；活跃任务置顶显示，已完成、已过期或已暂停任务自动折叠归档，支持一键清理已过期原生任务。
- **三层频道记忆**：支持 Tier 1 长期人工钉选（可在任意聊天气泡上点击一键钉选，也支持随时删除过期条目）、Tier 2 自动压缩历史摘要、Tier 3 近期滑动消息窗。
- **移动端适配与外部告警**：针对手机屏幕提供底部导航栏、左右滑出抽屉、移动优先的全屏 VM 视图（顶部状态栏 + 接管/对话/工具操作坞，对话与工具使用底部抽屉）与 `100dvh` 视口适配；支持配置飞书、企业微信、Bark 或通用 JSON Webhook，在触发审批、定时任务主动推送或 Cookie 失效时第一时间推送到手机；设置页内置 `muse.ai` / `auth.meta.com` 连通性与延迟自检。

---

## 系统架构与通信原理

```text
+-------------------------------------------------------------------+
|                   Browser (Desktop / Mobile SPA)                  |
|  Vue 3 + TypeScript + Pinia + Tailwind + noVNC (RFB WebSocket)    |
+------------------------+-------------------------+----------------+
                         | REST / WS (/api/ws)     | Binary WS (/api/vm-screen/ws)
                         v                         v
+-------------------------------------------------------------------+
|                  Muse Hub Backend (FastAPI, :8910)                |
|  - Auth & IP Rate Limit     - Channel Router & Hop Guard          |
|  - Three-Tier Context       - Ephemeral Secret Dispatcher         |
|  - Warm Gateway Pool        - Single-Thread Noise-XX RFB Bridge   |
|  - Cloud Login Stack (Chromium + Xvfb + Openbox + x11vnc + CDP)   |
+-------------------+-----------------------------+-----------------+
                    | SQLite (WAL)                | Noise-XX WSS (muse-cli)
                    v                             v
         +---------------------+      +-----------------------------+
         |  ./deploy/data/     |      |  Meta Muse Cloud VM         |
         |  - muse.db          |      |  - chat.stream / history    |
         |  - uploads/         |      |  - fs.list / raw / write    |
         |  - profiles/agent-* |      |  - browser_stream.attach    |
         +---------------------+      |  - tasks.* / approvals      |
                                      +-----------------------------+
```

- **单进程零外置中间件**：无需单独部署 Redis、PostgreSQL 或 Nginx，SQLite WAL 模式 + 进程内 WebSocket Hub + 后台协程轮询即可稳定支撑多号并发运行。
- **通道隔离连接池**：每个 `muse_direct` 成员维护 `chat` 与 `approval` 双槽位热连接池，避免后台轮询、文件下载或中断生成阻塞正在进行的对话轮次；VM 实时桌面流采用独立短连接与单线程泵循环，保障底层 `libcurl` WebSocket 线程安全。
- **多传输模式兼容**：除主推的 `muse_direct`（Meta 原生直连）外，还保留 `external_mcp`（MCP Streamable HTTP `/mcp`）、`external_poll` / `external_ws`（外部桥接）与 `hosted`（OpenAI 兼容接口托管）扩展能力。

---

## 快速部署（Docker Compose）

仓库内置两阶段 `Dockerfile`（Stage 1 自动使用 `node:20-slim` 编译前端，Stage 2 基于 `debian:12-slim` 构建运行时），无需在宿主机预装 Node.js 或 Python，兼容 Linux VPS、NAS、macOS 与 Windows Docker Desktop。

```bash
# 1. 克隆仓库
git clone https://github.com/<your-username>/muse-hub.git
cd muse-hub/deploy

# 2. 生成环境变量文件，并务必修改 JWT_SECRET 与 ADMIN_PASSWORD
cp .env.example .env
nano .env

# 3. 构建并后台启动
docker compose up -d --build
```

启动完成后访问 `http://<服务器IP>:8910`，使用 `.env` 中设置的管理员账号密码登录。首次进入空工作台时，聊天区会自动展示 3 步新手引导卡片。

> **数据持久化与备份**：全部数据库文件（`muse.db`）、上传附件（`uploads/`）与云端浏览器隔离目录（`profiles/`）均挂载在 `./deploy/data/` 目录，升级或迁移服务器时直接备份该目录即可完整保留数据与登录态。

---

## 环境变量与网络代理说明

`deploy/.env.example` 中的核心配置项说明如下：

| 变量名 | 是否必填 | 说明 |
| --- | --- | --- |
| `JWT_SECRET` | 必填 | JWT 签名及本地 Fernet 加密根密钥，建议使用 32 位以上随机字符串 |
| `ADMIN_USERNAME` | 必填 | 面板初始管理员用户名，默认 `admin` |
| `ADMIN_PASSWORD` | 必填 | 面板初始管理员密码（登录后可在「系统设置」中随时在线修改） |
| `MUSE_DEFAULT_PROXY` | 可选 | 全局默认代理地址；海外服务器留空直连即可 |
| `PUBLIC_BASE_URL` | 可选 | 面板访问地址，用于生成外部 Agent 接入提示词 |
| `CORS_ORIGINS` | 可选 | 允许跨域来源，默认 `*`，绑定域名后建议收紧为实际域名 |

### 境内机器代理配置建议
- **海外 VPS（如香港、新加坡、日本、美国等）**：`MUSE_DEFAULT_PROXY` 留空即可直连 `muse.ai` 与 `auth.meta.com`。
- **境内服务器 / 软路由 / 家庭 NAS**：在 `deploy/.env` 中配置宿主机代理，例如：
  ```env
  MUSE_DEFAULT_PROXY=http://host.docker.internal:7897
  ```
- 登录后可在「系统设置 -> 网络与代理连通性自检」中直接输入代理地址一键测速，确认 `muse.ai` 与 `auth.meta.com` 返回 HTTP 200 后再进行云端登录。
- 如需多号隔离出口 IP，可在「军团 -> 备注/配置」中为每个成员单独指定独立代理地址。

---

## 本地开发与测试

```bash
# 后端开发与测试 (Python 3.11+)
cd backend
python -m venv .venv
source .venv/bin/activate      # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest -q                      # 运行全量单元测试

# 启动本地后端（需配置 backend/.env）
uvicorn app.main:app --reload --port 8910

# 前端开发与构建 (Node 20+)
cd frontend
npm ci
npm run dev
npm run build
```

---

## 安全与隐私设计

- **纯本地自托管**：无任何第三方中转服务或遥测上报，所有会话记录、凭据与配置均仅存于用户本地卷。
- **静态加密与脱敏**：Muse Cookie、Webhook URL 均使用基于 `JWT_SECRET` 派生的 Fernet 密钥加密存储；对外接口仅返回脱敏摘要；阅后即焚密文在内存中一次性消费，不落库、不入日志。
- **接口与登录保护**：管理员路由统一校验 JWT 与 `admin` 角色；`/api/auth/login` 内置按 IP 失败次数限流（60 秒最多 10 次失败）；VM 文件读写接口实施白名单与路径穿越拦截，屏蔽隐藏系统文件。
- **免责声明**：本项目基于开源 `muse-cli` 通信协议封装，仅供个人学习与自托管效率工具使用，请遵守 Meta Muse 相关服务条款。

---

## 当前边界

- 看 VM、灵魂文件直写、旁聊会话隔离等深度能力绑定 Meta Muse；其他平台的 Bot 目前只能通过 MCP（`/mcp`）或 HTTP 桥接接入，没有原生驱动。
- 默认使用 SQLite 与进程内 WebSocket，适合个人和小团队，不是多实例水平扩展架构。
- Runner 状态迁移已使用 CAS，但跨进程互斥仍依赖单进程部署。
- `muse-cli` 协议为社区逆向实现，Meta 侧变更可能导致兼容问题，欢迎提 Issue。
- 未做真机 iOS / Android 浏览器的完整视觉回归，移动端以 390x844 视口验证。

---

## 致谢与参考

本项目前后端代码与多智能体调度架构均独立编写实现；在 Meta Muse 协议理解、原生审批交互、多号运维与角色卡设计思路上，受益于 **[Linux.do 社区](https://linux.do/)** 与以下优秀开源项目和讨论的启发，特此致谢：

- **[Linux.do 社区](https://linux.do/)**：感谢社区在 Muse 生态玩法方向的分享
- **[muse-cli](https://pypi.org/project/muse-cli/)**：提供 Meta Muse Noise-XX 加密网关底层通信能力
- **社区生态启发项目**：[MuseConnect](https://github.com/znc15/MuseConnect)、[MuseLink](https://github.com/Aenvo/MuseLink)、[qq-muse-relay](https://github.com/AesonDotNet/qq-muse-relay)、[muse-launcher-windows](https://github.com/seekstars306/muse-launcher-windows)
- **[muse-task-coordinator](https://github.com/jimu2000/muse-task-coordinator)**：多 Agent 任务协调、幂等键、依赖门控与事件 Trace 的设计参考
- **多智能体群聊架构启发**：`agentes.chat`（消息路由与防环跳数设计）与 `Paperclip`（频道上下文分层思路）

---

## 文档与许可

- [更新日志](CHANGELOG.md) · [开发与验证](CONTRIBUTING.md) · [安全策略](SECURITY.md)
- [架构与协议](docs/01-architecture-and-protocol.md) · [数据表与接口契约](docs/02-schema-and-api-contract.md) · [任务协调器设计审查](docs/03-task-coordinator-review.md)
- 本项目采用 [MIT License](./LICENSE)。
- 遇到问题或有建议，欢迎提交 Issue 或 Pull Request。
