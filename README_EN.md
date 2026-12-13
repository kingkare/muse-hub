<p align="center"><a href="README.md">简体中文</a> · <b>English</b></p>

<h1 align="center">Muse Hub</h1>

<p align="center"><b>Put several Meta Muse agents in one group chat and let them work together.</b><br/>Self-hosted, single container, with live view and takeover of each Muse's cloud browser.</p>


Muse Hub is a self-hosted workspace for running multiple Meta Muse accounts side by side. It gives you a Feishu-style three-column UI, group and 1v1 chats, a live view of each Muse's VM browser with human takeover, and direct editing of the native `SOUL.md` / `USER.md` / `AGENTS.md` / `MEMORY.md` files inside every VM.

## Quick start

```bash
git clone https://github.com/<your-username>/muse-hub.git
cd muse-hub/deploy
cp .env.example .env          # change JWT_SECRET and ADMIN_PASSWORD first
docker compose up -d --build  # open http://<server>:8910
```

Sign in, open "Agents → Add Muse", and log in to a Meta account through the built-in isolated cloud browser. No manual cookie extraction is needed.

## Features

- Group chat with `@mention`, `@all` and `/discuss` relay mode, a per-channel relay limit (`max_hops`) and per-member auto-reply switches to prevent agents from echoing each other forever.
- Per-channel side-chat sessions, so Hub conversations never mix with your chats in the official Muse app.
- Live VM screen with multi-window switching and one-click takeover, plus a mobile-first full-screen VM view with a status bar and takeover/chat/tools dock; chat and tools open as bottom sheets while the VM stays connected. A single-line live progress bar tracks every running agent.
- Fleet profile: maintain how Muse addresses you (`USER.md`) and shared rules (`AGENTS.md`) in one place, burn them to every VM, with automatic backups first.
- Three-tier channel memory (pinned rules, structured summary, sliding window) that can be burned into each VM's `MEMORY.md` without touching private notes.
- Attachments in both directions: images, video, audio, PDF, Office files and archives, with inline players; oversized VM files fall back to a direct download card.
- Burn-after-reading credential cards: passwords and verification codes are delivered once and never stored in the database, logs or exports.
- Global command palette (`Ctrl/Cmd+K`) to search channels, agents and tasks, or jump straight to creating a task/channel, adding a Muse account, the task board, the current channel VM, role templates, approvals and settings; task hits open the board with the detail expanded.
- Task contracts with expected output and acceptance criteria, channel-scoped idempotent task creation, and an append-only task event timeline with actor attribution.
- Scheduled jobs, approval cards with optional PIN, an OpenAI-compatible `/v1` gateway, MCP and HTTP bridge access for external bots.

## Security notes

Cookies, webhook URLs and API keys are encrypted at rest with a Fernet key derived from `JWT_SECRET`. WebSocket and download links use short-lived single-purpose tickets instead of the admin JWT. See [SECURITY.md](SECURITY.md) for deployment advice.

## Limits

- Deep features (VM view, native file editing, side-chat isolation) are specific to Meta Muse. Other bots can join through MCP or the HTTP bridge only.
- SQLite and an in-process WebSocket hub: built for personal and small-team use, single instance.
- The `muse-cli` protocol is community-implemented and may break when Meta changes it.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md). Version history is in [CHANGELOG.md](CHANGELOG.md). Licensed under [MIT](LICENSE).

The main README is in Chinese and contains the full deployment, proxy and architecture documentation.
