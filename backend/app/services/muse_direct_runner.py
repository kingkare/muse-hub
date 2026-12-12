"""Background worker for muse_direct agents and Meta Sentinel approvals."""

import asyncio
import inspect
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import func, or_, select, update

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.exceptions import ConflictError, ForbiddenError
from app.models import Agent, AgentRun, AgentRunStep, Channel, ChannelMember, InteractionRequest, Message, Task
from app.models.base import utcnow
from app.realtime.hub import manager
from app.schemas.bridge import AgentMessageIn, TaskCompleteIn
from app.services import (
    bridge_service, cloud_login_cdp, context_service, error_text, media_service, muse_direct_client,
    notification_service, task_service,
)
from app.services.bootstrap import recover_orphaned_runs

logger = logging.getLogger("muse.muse_direct_runner")
_refresh_cooldown: dict[int, float] = {}
_seen_task_runs: dict[int, set[str]] = {}
_session_seen_seq: dict[tuple[int, str], int] = {}
_agent_workers: dict[int, asyncio.Task] = {}
REFRESH_COOLDOWN_SECONDS = 1800.0
PROGRESS_STEP_LIMIT = 20


async def _try_auto_refresh(agent_id: int) -> bool:
    """Rate-limited headless cookie renewal when a saved cloud profile exists."""
    now = asyncio.get_running_loop().time()
    if now - _refresh_cooldown.get(agent_id, 0.0) < REFRESH_COOLDOWN_SECONDS:
        return False
    if not cloud_login_cdp.has_profile(agent_id):
        return False
    _refresh_cooldown[agent_id] = now
    return await cloud_login_cdp.headless_refresh(agent_id)


def _direct_agents(db) -> list[Agent]:
    """Return authenticated direct agents that can take queued work."""
    statement = select(Agent).where(
        Agent.transport == "muse_direct",
        Agent.status.in_(("idle", "thinking")),
        Agent.muse_cookie_enc.is_not(None),
    )
    return list(db.scalars(statement).all())


def _next_queued_run(db, agent_id: int) -> AgentRun | None:
    """Find a run that is a chat delivery or a still-pending task when agent is not already running."""
    running = db.scalar(
        select(AgentRun.id).where(AgentRun.agent_id == agent_id, AgentRun.status == "running").limit(1)
    )
    if running is not None:
        return None
    statement = (
        select(AgentRun)
        .outerjoin(Task, Task.id == AgentRun.task_id)
        .where(
            AgentRun.agent_id == agent_id,
            AgentRun.status == "queued",
            or_(AgentRun.task_id.is_(None), Task.status == "pending"),
        )
        .order_by(AgentRun.id.asc())
        .limit(1)
    )
    return db.scalar(statement)


def _ensure_member(db, channel_id: int, agent_id: int) -> None:
    """Keep direct agents as explicit channel members."""
    exists = db.scalar(
        select(ChannelMember.id).where(
            ChannelMember.channel_id == channel_id, ChannelMember.agent_id == agent_id
        )
    )
    if exists is None:
        db.add(ChannelMember(channel_id=channel_id, agent_id=agent_id, auto_reply=True))
        db.flush()


def _add_step(db, run_id: int, kind: str, detail: dict) -> None:
    """Append one ordered execution step."""
    current = db.scalar(
        select(AgentRunStep.step_no)
        .where(AgentRunStep.run_id == run_id)
        .order_by(AgentRunStep.step_no.desc())
    )
    db.add(AgentRunStep(
        run_id=run_id,
        step_no=int(current or 0) + 1,
        kind=kind,
        detail_json=json.dumps(detail, ensure_ascii=False, default=str),
    ))


def _agent_channel(db, agent: Agent) -> Channel | None:
    """Pick a DM first, then #general, then any joined channel for cards."""
    dm = db.scalar(
        select(Channel).where(Channel.channel_type == "dm", Channel.dm_agent_id == agent.id)
    )
    if dm is not None:
        return dm
    general = db.scalar(select(Channel).where(Channel.slug == "general"))
    if general is not None:
        member = db.scalar(
            select(ChannelMember.id).where(
                ChannelMember.channel_id == general.id, ChannelMember.agent_id == agent.id
            )
        )
        if member is not None:
            return general
    return db.scalar(
        select(Channel)
        .join(ChannelMember, ChannelMember.channel_id == Channel.id)
        .where(ChannelMember.agent_id == agent.id)
        .order_by(Channel.id.asc())
    )

def _reply_rich(reply) -> dict:
    """Normalize a legacy string or rich reply into the metadata contract."""
    rich = getattr(reply, "rich", None)
    if isinstance(rich, dict):
        return rich
    return {"text": str(reply or ""), "choices": [], "files": [], "card": None, "seq": 0}


def _vm_direct_attachment(agent: Agent, ref: str, name: str, mime: str, size: int = 0) -> dict | None:
    """Build a direct VM download card for oversized or special VM artifacts."""
    from urllib.parse import quote

    try:
        clean_ref = muse_direct_client._normalize_vm_path(ref)
    except Exception:  # noqa: BLE001
        return None
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return {
        "file_id": f"vm-{agent.id}-{abs(hash(clean_ref)) % 10**10}",
        "url": f"/api/agents/{agent.id}/vm-files/download?path={quote(clean_ref)}",
        "filename": name[:250],
        "mime": mime or "application/octet-stream",
        "kind": media_service.kind_for_extension(ext),
        "size": size,
        "source": "vm_direct",
    }


def _save_vm_attachments(agent: Agent, files: list) -> list[dict]:
    """Download Meta VM files locally (<=50MB) or fall back to direct VM download cards."""
    saved: list[dict] = []
    for item in files[:6]:
        if not isinstance(item, dict) or not item.get("path"):
            continue
        ref = str(item["path"])
        path_name = ref.rstrip("/").rsplit("/", 1)[-1]
        name = path_name if "." in path_name else str(item.get("label") or path_name or "file")
        mime = str(item.get("mime") or "application/octet-stream")
        try:
            data = muse_direct_client.download_vm_file(agent, ref)
            if len(data) <= media_service.MAX_VM_ATTACHMENT_BYTES:
                try:
                    saved.append(media_service.save_bytes(
                        data, name, mime, max_bytes=media_service.MAX_VM_ATTACHMENT_BYTES
                    ))
                    continue
                except Exception:  # noqa: BLE001 - fall back to direct VM download card
                    pass
            fallback = _vm_direct_attachment(agent, ref, name, mime, size=len(data))
            if fallback is not None:
                saved.append(fallback)
        except Exception as error:  # noqa: BLE001 - one bad file must not kill the reply
            logger.warning("vm attachment download failed for @%s: %s", agent.handle, error)
            fallback = _vm_direct_attachment(agent, ref, name, mime, size=0)
            if fallback is not None:
                saved.append(fallback)
    return saved


def _stage_trigger_attachments(agent: Agent, trigger: Message | None) -> str:
    """Upload human attachments into the target VM, falling back to a public link."""
    if trigger is None:
        return ""
    rows = (trigger.meta or {}).get("attachments") or []
    lines: list[str] = []
    for item in rows[:6]:
        if not isinstance(item, dict) or not item.get("file_id"):
            continue
        try:
            path, metadata = media_service.get_file_path(str(item["file_id"]))
            name = str(item.get("filename") or metadata.get("filename") or path.name)
            remote = muse_direct_client.upload_file_to_vm(agent, str(path), name)
            if remote:
                lines.append(f"[附件 {name} 已上传到沙箱：{remote}]")
            else:
                url = str(item.get("url") or "")
                lines.append(f"[附件 {name}：{settings.public_base_url.rstrip('/')}{url}]")
        except Exception as error:  # noqa: BLE001
            logger.warning("trigger attachment staging failed: %s", error)
    return "\n".join(lines)


def _ensure_channel_session(run_id: int, agent_id: int) -> str | None:
    """Route runs by agent.session_mode: isolated side_chat (default), main, or custom."""
    with SessionLocal() as db:
        run = db.get(AgentRun, run_id)
        agent = db.get(Agent, agent_id)
        channel = db.get(Channel, run.channel_id) if run is not None else None
        if agent is None or channel is None:
            return None
        mode = getattr(agent, "session_mode", "side_chat") or "side_chat"
        if mode == "main":
            return None
        if mode == "custom":
            return agent.muse_session_id or None
        member = db.scalar(select(ChannelMember).where(
            ChannelMember.channel_id == channel.id, ChannelMember.agent_id == agent.id
        ))
        if member is not None and member.meta_session_id:
            return member.meta_session_id
        snapshot = SimpleNamespace(
            id=agent.id, handle=agent.handle, muse_cookie_enc=agent.muse_cookie_enc,
            muse_proxy_url=agent.muse_proxy_url, muse_session_id=agent.muse_session_id,
        )
        try:
            created = muse_direct_client.create_session(snapshot, f"Muse Hub · {channel.name}"[:80])
        except Exception as error:  # noqa: BLE001 - fall back cleanly
            logger.warning("channel session creation failed for @%s: %s", agent.handle, error)
            return agent.muse_session_id or None
        if created and member is not None:
            member.meta_session_id = created
            db.commit()
        return created or agent.muse_session_id or None


def _is_transient(error: Exception) -> bool:
    """Recognize the short network faults that deserve one delayed retry."""
    status = getattr(error, "status", None) or getattr(error.__cause__, "status", None)
    return isinstance(error, (TimeoutError, OSError)) or status in (502, 503)


def _is_heartbeat_text(text: str) -> bool:
    """Return whether a progress line is only a silence heartbeat."""
    return text.startswith("已运行 ") or text.startswith("已等待 ") or "无新进度" in text


def _sync_agent_step(agent_id: int, text: str) -> None:
    """Mirror meaningful progress onto the agent row for live-status readers."""
    try:
        with SessionLocal() as db:
            agent = db.get(Agent, agent_id)
            if agent is None:
                return
            agent.current_step = text[:200]
            agent.progress = 30
            db.commit()
    except Exception:  # noqa: BLE001 - progress never blocks the run
        pass


def _record_progress_step(run_id: int, text: str, elapsed: int, stalled: bool) -> None:
    """Persist one meaningful progress step in an isolated session, best effort."""
    try:
        with SessionLocal() as db:
            count = db.scalar(
                select(func.count()).select_from(AgentRunStep).where(
                    AgentRunStep.run_id == run_id, AgentRunStep.kind == "progress")
            )
            if int(count or 0) >= PROGRESS_STEP_LIMIT:
                return
            _add_step(db, run_id, "progress", {
                "current_step": text[:200], "text": text[:200],
                "elapsed_seconds": int(elapsed), "stalled": bool(stalled),
            })
            db.commit()
    except Exception:  # noqa: BLE001 - progress never blocks the run
        pass


def _progress_callback(loop, channel_id: int, agent: Agent, run_id: int | None = None):
    """Build a thread-safe status callback that records meaningful progress."""
    agent_id, handle = agent.id, agent.handle
    started_at = time.monotonic()
    last_text = [""]
    def report(text: str) -> None:
        value = str(text or "").strip()
        if not value:
            return
        now = time.monotonic()
        elapsed = int(max(0.0, now - started_at))
        heartbeat = _is_heartbeat_text(value)
        stalled = "无新进度" in value or value.startswith("已等待 ")
        if not heartbeat and value != last_text[0]:
            last_text[0] = value
            _sync_agent_step(agent_id, value)
            if run_id is not None:
                _record_progress_step(run_id, value, elapsed, False)
        payload = {"agent_id": agent_id, "handle": handle, "status": "working",
                   "current_step": value[:200], "progress": 30,
                   "elapsed_seconds": elapsed, "stalled": stalled}
        try:
            loop.call_soon_threadsafe(lambda: asyncio.create_task(
                manager.broadcast(channel_id, "agent.status", payload)))
        except RuntimeError:
            pass
    return report


def _supports_progress(send_callable) -> bool:
    """Return whether a send callable accepts the optional on_progress keyword."""
    try:
        params = inspect.signature(send_callable).parameters
    except (TypeError, ValueError):
        return False
    return "on_progress" in params or any(
        param.kind is inspect.Parameter.VAR_KEYWORD for param in params.values()
    )


async def _send_direct(snapshot, prompt: str, session_id: str | None, on_progress=None):
    """Send one prompt with the required 1.5s transient-failure retry."""
    send_callable = muse_direct_client.send_message
    extra = {"on_progress": on_progress} if on_progress is not None and _supports_progress(send_callable) else {}
    for attempt in (1, 2):
        try:
            return await asyncio.to_thread(
                send_callable, snapshot, prompt, session_id=session_id, **extra
            )
        except muse_direct_client.MuseAuthError:
            raise
        except Exception as error:  # noqa: BLE001
            if attempt == 2 or not _is_transient(error):
                raise
            await asyncio.sleep(1.5)


def _approval_expiry(row: dict) -> datetime:
    """Convert a Sentinel millisecond deadline into a naive UTC datetime."""
    value = row.get("expires_at_ms")
    if isinstance(value, (int, float)) and value > 0:
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc).replace(tzinfo=None)
    return (utcnow() + timedelta(minutes=10)).replace(tzinfo=None)


def _choice_options(row: dict) -> list[dict]:
    """Normalize native options into the API choice shape."""
    options = row.get("options") if isinstance(row.get("options"), list) else []
    result = []
    for option in options:
        if not isinstance(option, dict) or not option.get("kind"):
            continue
        result.append({
            "choice_id": str(option["kind"]),
            "label": str(option.get("label") or option["kind"]),
            "kind": str(option["kind"]),
            "scope": option.get("scope") if isinstance(option.get("scope"), (str, dict)) else None,
        })
    return result or [
        {"choice_id": "allow_once", "label": "允许一次", "kind": "allow_once", "scope": None},
        {"choice_id": "deny", "label": "拒绝", "kind": "deny", "scope": None},
    ]


def _approval_description(row: dict) -> str:
    """Build the human-readable card body, including useful details."""
    parts = [str(row.get("summary") or "").strip()]
    details = row.get("details")
    if isinstance(details, dict) and details:
        parts.append(json.dumps(details, ensure_ascii=False, default=str)[:4000])
    elif isinstance(details, list) and details:
        rows = [
            f"{item.get('label')}: {item.get('value')}"
            for item in details
            if isinstance(item, dict) and item.get("label") and item.get("value")
        ]
        if rows:
            parts.append("\n".join(rows)[:4000])
    return "\n".join(part for part in parts if part) or "Meta Muse 请求一次敏感操作授权。"


def _new_native_card(db, agent: Agent, row: dict, channel: Channel, **values) -> InteractionRequest:
    """Persist one native approval card and its visible message."""
    status = values.get("status", "pending")
    title = str(row.get("title") or row.get("action") or "Meta Muse 审批")[:200]
    icon = "🛡️ YOLO 自动放行" if status == "approved" else "🔐 Meta Sentinel 审批"
    message = Message(
        channel_id=channel.id,
        sender_type="agent",
        sender_id=agent.id,
        sender_name=agent.handle,
        msg_type="approval",
        content=f"{icon}：{title}\n{_approval_description(row)}"[:5000],
        mentions_json="[]",
        hop_count=0,
    )
    db.add(message)
    db.flush()
    interaction = InteractionRequest(
        channel_id=channel.id,
        message_id=message.id,
        agent_id=agent.id,
        kind="muse_native_approval",
        external_approval_id=str(row.get("id") or ""),
        choices_json=json.dumps(_choice_options(row), ensure_ascii=False),
        title=title,
        description=_approval_description(row),
        status=status,
        decision_choice=values.get("decision_choice"),
        decision_note=values.get("decision_note"),
        resolved_by=values.get("resolved_by"),
        resolved_at=utcnow() if status != "pending" else None,
        expires_at=_approval_expiry(row),
    )
    db.add(interaction)
    if status == "pending":
        agent.status = "waiting_human"
        agent.current_step = f"等待 Meta 原生审批：{title}"
    db.flush()
    return interaction


def _yolo_choice(row: dict) -> str:
    """Prefer a one-shot allow when YOLO is enabled."""
    kinds = [str(option.get("kind")) for option in row.get("options") or [] if isinstance(option, dict)]
    for candidate in ("allow_once", "allow_always"):
        if candidate in kinds:
            return candidate
    return "allow_once"


def _yolo_scope(row: dict, choice: str) -> str | None:
    """Return a matching allow_always scope for the YOLO decision."""
    for option in row.get("options") or []:
        if not isinstance(option, dict) or option.get("kind") != choice:
            continue
        scope = option.get("scope")
        return scope if isinstance(scope, str) and scope else None
    return None


def _mark_auth_expired(db, agent: Agent, detail: str) -> None:
    """Persist the auth-expired alert state and notify once per transition."""
    was_expired = agent.status == "auth_expired"
    agent.status = "auth_expired"
    agent.current_step = detail[:200]
    db.commit()
    if not was_expired:
        notification_service.notify_webhook(
            "auth_expired", f"@{agent.handle} 登录已失效", detail[:500]
        )


def sync_agent_approvals(db, agent: Agent) -> list[InteractionRequest]:
    """Synchronize one agent's Sentinel approvals, deduplicating by external id."""
    if agent.status == "auth_expired" or not agent.muse_cookie_enc:
        return []
    try:
        rows = muse_direct_client.list_pending_approvals(agent)
    except muse_direct_client.MuseAuthError:
        _mark_auth_expired(db, agent, "Muse Cookie 已失效，请热更新")
        return []
    except Exception as error:  # noqa: BLE001
        logger.warning("approval sync failed for @%s: %s", agent.handle, error)
        return []
    channel = _agent_channel(db, agent)
    created = []
    for row in rows:
        external_id = str(row.get("id") or "")
        if not external_id or channel is None:
            continue
        exists = db.scalar(
            select(InteractionRequest.id).where(
                InteractionRequest.agent_id == agent.id,
                InteractionRequest.external_approval_id == external_id,
            )
        )
        if exists is not None:
            continue
        if agent.approval_policy == "yolo":
            choice = _yolo_choice(row)
            scope = _yolo_scope(row, choice)
            kwargs = {"always_scope": scope} if scope else {}
            try:
                muse_direct_client.decide_approval(agent, external_id, choice, **kwargs)
            except muse_direct_client.MuseAuthError:
                _mark_auth_expired(db, agent, "Muse Cookie 已失效，YOLO 审批失败")
                break
            except Exception as error:  # noqa: BLE001
                logger.warning("yolo decide failed for %s: %s", external_id, error)
                continue
            created.append(_new_native_card(
                db, agent, row, channel, status="approved", decision_choice=choice,
                decision_note="YOLO 自动放行", resolved_by="yolo",
            ))
        else:
            card = _new_native_card(db, agent, row, channel)
            created.append(card)
            notification_service.notify_webhook(
                "approval", f"新的审批请求：@{agent.handle}", _approval_description(row)
            )
    db.commit()
    return created


def _sync_agent_in_thread(agent_id: int) -> tuple[bool, list[int]]:
    """Run blocking Sentinel poll for one agent in a worker thread with its own session."""
    with SessionLocal() as db:
        agent = db.get(Agent, agent_id)
        if agent is None:
            return False, []
        was_auth_expired = agent.status == "auth_expired"
        created = sync_agent_approvals(db, agent)
        auth_changed = agent.status == "auth_expired" and not was_auth_expired
        return auth_changed, [item.id for item in created]


async def sync_approvals_once() -> int:
    """Poll every direct agent without blocking the asyncio event loop."""
    with SessionLocal() as db:
        agent_ids = list(db.scalars(select(Agent.id).where(
            Agent.transport == "muse_direct", Agent.muse_cookie_enc.is_not(None)
        )).all())
    count = 0
    for idx, agent_id in enumerate(agent_ids):
        if idx > 0:
            await asyncio.sleep(0.4)
        auth_changed, created_ids = await asyncio.to_thread(_sync_agent_in_thread, agent_id)
        if auth_changed and await _try_auto_refresh(agent_id):
            continue
        if not auth_changed and not created_ids:
            continue
        with SessionLocal() as db:
            agent = db.get(Agent, agent_id)
            if agent is None:
                continue
            if auth_changed:
                await bridge_service.broadcast_agent_status(db, agent)
            for interaction_id in created_ids:
                interaction = db.get(InteractionRequest, interaction_id)
                if interaction is None:
                    continue
                message = db.get(Message, interaction.message_id)
                if message is not None:
                    await manager.broadcast(
                        message.channel_id, "message.created", context_service.message_to_dict(message)
                    )
                await manager.broadcast(interaction.channel_id, "agent.status", {
                    "agent_id": agent.id, "handle": agent.handle, "status": agent.status,
                    "current_step": agent.current_step, "progress": agent.progress,
                })
            count += len(created_ids)
    return count


def _proactive_channel(db, agent: Agent) -> Channel | None:
    """Route proactive pushes by agent.proactive_target: dm, general, selected, or off."""
    target = getattr(agent, "proactive_target", "dm") or "dm"
    if target == "off":
        return None
    if target == "selected":
        channel_id = getattr(agent, "proactive_channel_id", None)
        channel = db.get(Channel, channel_id) if channel_id else None
        member = db.scalar(select(ChannelMember.id).where(
            ChannelMember.channel_id == channel_id, ChannelMember.agent_id == agent.id
        )) if channel is not None else None
        if channel is not None and channel.channel_type == "group" and member is not None:
            return channel
        logger.warning("proactive selected channel unavailable for @%s: %s", agent.handle, channel_id)
        return None
    if target == "dm":
        dm = db.scalar(select(Channel).where(Channel.slug == f"dm-{agent.id}"))
        if dm is not None:
            return dm
        return _agent_channel(db, agent)
    general = db.scalar(select(Channel).where(Channel.slug == "general"))
    if general is not None:
        member = db.scalar(
            select(ChannelMember.id).where(
                ChannelMember.channel_id == general.id, ChannelMember.agent_id == agent.id
            )
        )
        if member is not None:
            return general
    return _agent_channel(db, agent)


def _build_proactive_message(
    agent: Agent, channel: Channel, rich: dict, *, proactive_badge: bool = True
) -> Message | None:
    """Persist one proactive push or async follow-up with its rich metadata."""
    text = str(rich.get("text") or "").strip()
    if not text and not rich.get("files"):
        return None
    attachments = _save_vm_attachments(agent, rich.get("files") or [])
    meta: dict = {"choices": rich.get("choices") or []}
    if proactive_badge:
        meta["proactive_push"] = True
    if attachments:
        meta["attachments"] = attachments
    if rich.get("card"):
        meta["card"] = rich["card"]
    message = Message(
        channel_id=channel.id, sender_type="agent", sender_id=agent.id,
        sender_name=agent.handle, msg_type="chat", content=text or "（附件媒体）",
        mentions_json="[]", hop_count=0,
        meta_json=json.dumps(meta, ensure_ascii=False),
    )
    agent.last_seen_seq = max(agent.last_seen_seq, int(rich.get("seq") or 0))
    return message


def _safe_node_id() -> str:
    """Return this Muse Hub instance's muse-cli device/node id, or empty if unavailable."""
    try:
        return muse_direct_client._node_id()
    except Exception:  # noqa: BLE001
        return ""


def _event_device_and_exec(event: dict) -> tuple[str, str]:
    """Extract originating device_id and root_message_execution_id from a Meta event."""
    payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    ctx = payload.get("chat_context") if isinstance(payload.get("chat_context"), dict) else {}
    meta = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    dev = str(ctx.get("device_id") or meta.get("client_device_id") or "").strip()
    exec_id = str(meta.get("root_message_execution_id") or "").strip()
    return dev, exec_id


def _external_exec_ids(events: list[dict], our_node_id: str) -> set[str]:
    """Collect execution ids triggered by user messages from the official Muse App/Web."""
    ids: set[str] = set()
    for ev in events:
        if ev.get("event_name") != "message.user":
            continue
        dev, exec_id = _event_device_and_exec(ev)
        if exec_id and (not our_node_id or (dev and dev != our_node_id)):
            ids.add(exec_id)
    return ids


def _is_external_client_event(event: dict, our_node_id: str, ext_exec_ids: set[str]) -> bool:
    """Return True when an assistant reply belongs to an external official Muse App chat."""
    dev, exec_id = _event_device_and_exec(event)
    if exec_id and exec_id in ext_exec_ids:
        return True
    return bool(dev and our_node_id and dev != our_node_id)


def _should_sync_event(event: dict, rich: dict | None) -> bool:
    """Accept proactive pushes, late-arriving media files, and async assistant follow-ups."""
    if not rich or not rich.get("final") or muse_direct_client._is_commentary(event):
        return False
    if rich.get("push") or rich.get("files"):
        return True
    return event.get("event_name") == "message.assistant"


def _sync_scheduled_task_runs(db, agent: Agent, channel: Channel, already_pushed: bool) -> list[int]:
    """Catch scheduled Meta task completions even when Muse writes to a sub-session."""
    try:
        runs = muse_direct_client.list_recent_scheduled_runs(agent, limit=8)
    except Exception:  # noqa: BLE001 - best-effort safety net
        return []
    seen = _seen_task_runs.get(agent.id)
    if seen is None:
        _seen_task_runs[agent.id] = {str(r.get("run_id") or "") for r in runs if r.get("run_id")}
        return []
    created: list[int] = []
    for row in reversed(runs):
        rid = str(row.get("run_id") or "")
        if not rid or rid in seen:
            continue
        seen.add(rid)
        if already_pushed or row.get("status") != "succeeded" or row.get("trigger_reason") != "scheduled":
            continue
        job_id = str(row.get("job_id") or "").lower()
        if job_id == "heartbeat" or job_id.startswith("feed-pulse"):
            continue
        summary = str(row.get("result_summary") or "").strip()
        lower = summary.lower()
        if not summary or any(k in lower for k in ("skipped heartbeat", "tier_offslot", "slot unconsumed")):
            continue
        title = str(row.get("job_id") or "定时任务")
        msg = Message(
            channel_id=channel.id, sender_type="agent", sender_id=agent.id,
            sender_name=agent.handle, msg_type="chat",
            content=f"⏰ 定时任务「{title}」已触发：\n{summary}",
            mentions_json="[]", hop_count=0,
            meta_json=json.dumps({"choices": [], "proactive_push": True}, ensure_ascii=False),
        )
        db.add(msg)
        db.flush()
        created.append(msg.id)
        notification_service.notify_webhook("proactive_push", f"@{agent.handle} 定时任务触发", msg.content[:500])
    return created


def _collect_sync_rich_items(events: list[dict], cursor: int, our_node_id: str) -> list[dict]:
    """Filter new non-external final events and merge trailing media presentations into prior text."""
    ext_exec_ids = _external_exec_ids(events, our_node_id)
    items: list[dict] = []
    for event in sorted(events, key=lambda item: int(item.get("seq") or 0)):
        seq = int(event.get("seq") or 0)
        if seq <= cursor or _is_external_client_event(event, our_node_id, ext_exec_ids):
            continue
        rich = muse_direct_client.rich_message(event)
        if not _should_sync_event(event, rich):
            continue
        if items and not rich.get("text") and rich.get("files") and (seq - int(items[-1].get("seq") or 0)) <= 3:
            items[-1]["files"] = [*(items[-1].get("files") or []), *rich["files"]]
            items[-1]["seq"] = seq
            continue
        items.append(dict(rich))
    return items


def _sync_channel_session_followups(
    db, agent: Agent, channel: Channel, session_id: str, our_node_id: str
) -> list[int]:
    """Pull async follow-up messages and screenshots/videos from one channel's side-chat session."""
    events = muse_direct_client.list_chat_events(agent, session_id=session_id, limit=25)
    max_seq = max((int(ev.get("seq") or 0) for ev in events), default=0)
    key = (agent.id, session_id)
    cursor = _session_seen_seq.get(key, agent.last_seen_seq)
    if cursor == 0:
        _session_seen_seq[key] = max_seq
        return []
    created: list[int] = []
    for rich in _collect_sync_rich_items(events, cursor, our_node_id):
        message = _build_proactive_message(agent, channel, rich, proactive_badge=False)
        if message is None:
            continue
        db.add(message)
        db.flush()
        created.append(message.id)
    _session_seen_seq[key] = max(cursor, max_seq)
    if max_seq > agent.last_seen_seq:
        agent.last_seen_seq = max_seq
    return created


def _sync_side_chat_followups(db, agent: Agent, our_node_id: str) -> list[int]:
    """Keep every channel's bound Meta side-chat session alive so async browser/file follow-ups arrive."""
    main_sid = (agent.muse_session_id or "").strip()
    rows = db.execute(
        select(ChannelMember, Channel)
        .join(Channel, Channel.id == ChannelMember.channel_id)
        .where(ChannelMember.agent_id == agent.id, ChannelMember.meta_session_id.is_not(None))
    ).all()
    created: list[int] = []
    for member, channel in rows:
        sid = (member.meta_session_id or "").strip()
        if not sid or sid == main_sid:
            continue
        busy = db.scalar(select(AgentRun.id).where(
            AgentRun.agent_id == agent.id, AgentRun.channel_id == channel.id, AgentRun.status == "running"
        ).limit(1))
        if busy is not None:
            continue
        try:
            created.extend(_sync_channel_session_followups(db, agent, channel, sid, our_node_id))
        except muse_direct_client.MuseAuthError:
            raise
        except Exception as error:  # noqa: BLE001 - one flaky side-chat must not break peers
            logger.warning("side-chat follow-up poll failed for @%s ch=%s: %s", agent.handle, channel.id, error)
    return created


def _proactive_agent(agent_id: int) -> tuple[bool, list[int]]:
    """Collect one idle agent's side-chat async follow-ups and main-session proactive pushes."""
    with SessionLocal() as db:
        agent = db.get(Agent, agent_id)
        if agent is None or agent.status in ("working", "thinking"):
            return False, []
        was_auth_expired = agent.status == "auth_expired"
        our_node_id = _safe_node_id()
        created: list[int] = []
        try:
            created.extend(_sync_side_chat_followups(db, agent, our_node_id))
        except muse_direct_client.MuseAuthError:
            _mark_auth_expired(db, agent, "Muse Cookie 已失效，主动推送失败")
            return True, []
        channel = _proactive_channel(db, agent)
        if channel is not None:
            created.extend(_sync_main_proactive(db, agent, channel, our_node_id))
        db.commit()
        auth_changed = agent.status == "auth_expired" and not was_auth_expired
        return auth_changed, created


def _sync_main_proactive(db, agent: Agent, channel: Channel, our_node_id: str) -> list[int]:
    """Poll the agent's primary/configured Meta session for unsolicited pushes and cron runs."""
    try:
        events = muse_direct_client.list_chat_events(
            agent, session_id=agent.muse_session_id or None, limit=30
        )
    except muse_direct_client.MuseAuthError:
        _mark_auth_expired(db, agent, "Muse Cookie 已失效，主动推送失败")
        return []
    except Exception as error:  # noqa: BLE001
        logger.warning("proactive history failed for @%s: %s", agent.handle, error)
        return []
    max_seq = max((int(event.get("seq") or 0) for event in events), default=0)
    if agent.last_seen_seq == 0:
        agent.last_seen_seq = max_seq
        return []
    created: list[int] = []
    for rich in _collect_sync_rich_items(events, agent.last_seen_seq, our_node_id):
        message = _build_proactive_message(agent, channel, rich, proactive_badge=True)
        if message is None:
            continue
        db.add(message)
        db.flush()
        created.append(message.id)
        notification_service.notify_webhook(
            "proactive_push", f"@{agent.handle} 主动推送", (message.content or "")[:500]
        )
    if max_seq > agent.last_seen_seq:
        agent.last_seen_seq = max_seq
    created.extend(_sync_scheduled_task_runs(db, agent, channel, already_pushed=bool(created)))
    return created


async def sync_proactive_pushes_once() -> int:
    """Poll direct agents for Meta-initiated pushes without replaying history."""
    with SessionLocal() as db:
        agent_ids = list(db.scalars(select(Agent.id).where(
            Agent.transport == "muse_direct", Agent.muse_cookie_enc.is_not(None)
        )).all())
    count = 0
    for idx, agent_id in enumerate(agent_ids):
        if idx > 0:
            await asyncio.sleep(0.4)
        auth_changed, message_ids = await asyncio.to_thread(_proactive_agent, agent_id)
        if auth_changed and await _try_auto_refresh(agent_id):
            continue
        with SessionLocal() as db:
            agent = db.get(Agent, agent_id)
            if agent is None:
                continue
            if auth_changed:
                await bridge_service.broadcast_agent_status(db, agent)
            for message_id in message_ids:
                message = db.get(Message, message_id)
                if message is not None:
                    await manager.broadcast(
                        message.channel_id, "message.created", context_service.message_to_dict(message)
                    )
            count += len(message_ids)
    return count


def preview_prompt(db, agent_id: int, channel_id: int | None = None) -> dict | None:
    """Render the exact prompt a direct agent would receive in a channel."""
    agent = db.get(Agent, agent_id)
    if agent is None:
        return None
    channel = db.get(Channel, channel_id) if channel_id is not None else _agent_channel(db, agent)
    if channel is None:
        return None
    trigger = db.scalar(select(Message).where(
        Message.channel_id == channel.id
    ).order_by(Message.id.desc()).limit(1))
    context = context_service.get_context(db, channel.id, trigger.thread_id if trigger else None)
    task = SimpleNamespace(id=None, title="回复频道消息", instruction=trigger.content if trigger else "")
    prompt = _build_prompt(agent, task, trigger, context, _channel_roster(db, channel.id))
    return {"agent_id": agent.id, "channel_id": channel.id, "prompt": prompt}


def _channel_roster(db, channel_id: int) -> str:
    """List peers in this channel so direct Muse agents know who they can @mention."""
    rows = db.execute(
        select(Agent.handle, Agent.display_name, Agent.role)
        .join(ChannelMember, ChannelMember.agent_id == Agent.id)
        .where(ChannelMember.channel_id == channel_id)
        .order_by(Agent.id.asc())
    ).all()
    if not rows:
        return ""
    return "、".join(f"@{h}({name}/{role})" for h, name, role in rows)


def _pinned_rules(context: dict) -> list[str]:
    """Extract only human-pinned decision/fact rules, never bloated auto thread summaries."""
    return [
        str(item.get("content") or "").strip()
        for item in context.get("tier1", [])
        if item.get("kind") in ("decision", "fact") and str(item.get("content") or "").strip()
    ][:5]


def _delta_peer_messages(context: dict, agent_id: int | None, trigger_id: int | None) -> list[dict]:
    """Return only unread group messages from other participants since this agent last spoke."""
    if context.get("channel_type") == "dm":
        return []
    tier3 = [m for m in context.get("tier3", []) if m.get("id") != trigger_id and m.get("content")]
    last_self_idx = -1
    if agent_id is not None:
        for idx, msg in enumerate(tier3):
            if msg.get("sender_type") == "agent" and msg.get("sender_id") == agent_id:
                last_self_idx = idx
    missed = [
        m for m in tier3[last_self_idx + 1:]
        if m.get("sender_type") != "system" and m.get("msg_type") != "secret_receipt"
    ]
    return missed[-5:]


def _format_recent(context: dict, trigger_id: int | None, agent_id: int | None = None) -> str:
    """Format pinned rules and delta unread group messages compactly for Meta Muse."""
    lines: list[str] = []
    tier1 = _pinned_rules(context)
    if tier1:
        lines.append("【频道长期规则】\n" + "\n".join(f"- {c[:200]}" for c in tier1))
    missed = _delta_peer_messages(context, agent_id, trigger_id)
    if missed:
        chat_lines = [f"{m.get('sender_name')}: {str(m.get('content'))[:180]}" for m in missed]
        lines.append("【期间队友新消息】\n" + "\n".join(chat_lines))
    return "\n\n".join(lines)


DEFAULT_TEAM_RULES = (
    "【团队协作与系统守则】\n"
    "1. 协同与防死循环：主人指令优先，回复简洁直接，统一使用北京时间（Asia/Shanghai）。严格分工，不重复认领队友已接手的任务/提醒；队友已确认分工或给出结论时，无需再 @对方寒暄复读，仅在需要交接时才 @队友。\n"
    "2. VM 浏览器与过程旁白：执行浏览器操作、网页检索、脚本或耗时任务时，务必主动用简短中文过程旁白汇报当前阶段（如正在打开哪个网站、当前到哪一步）；若遇到验证码、扫码或登录墙，立即停下提醒主人点「看 VM」接管，不要长时间静默。\n"
    "3. 文件 / 图片 / 视频产物回传：生成截图、图表、录屏视频（mp4/webm）、音频、PDF、表格或压缩包时，统一保存到 your_files/ 目录并随回复作为附件发回；Muse Hub 会自动渲染图片预览、视频/音频播放器与文件下载卡，超大或特殊格式会自动提供「VM 直连下载卡」，回复中务必写明文件名。\n"
    "4. 权限边界与安全红线：严禁擅自执行支付、转账、下单、修改密码、注销账号、删除重要数据，或替主人对外公开报名、发帖、发送不可逆操作——即使处于自动放行（YOLO）模式，涉及资金、账号变更或不可逆动作时也必须先停下汇报细节，等待主人明确批准后再执行。\n"
    "5. 敏感凭证零复述：收到主人通过阅后即焚安全凭证卡发来的邮箱、密码、验证码或 Token 后，仅用于当次登录/验证，严禁在任何聊天回复、日志、摘要或 MEMORY.md 中复述明文凭据。\n"
    "6. 定时任务与频道边界：定时提醒与巡检完成后直接精炼回报结果，不刷屏、不打扰无关频道。"
)


def _build_prompt(
    agent: Agent, task, trigger: Message | None, context: dict | None = None,
    roster: str = "", channel_type: str | None = None,
) -> str:
    """Compose a slim delta prompt when persona lives in VM files, or full fallback otherwise."""
    ch_type = channel_type or (context or {}).get("channel_type") or "group"
    synced = agent.transport == "muse_direct" and getattr(agent, "persona_synced_at", None) is not None
    recent_block = _format_recent(context, trigger.id if trigger else None, agent.id) if context else ""
    sender = trigger.sender_name if trigger is not None else "主人"
    body = trigger.content if trigger is not None else ""
    if synced and ch_type == "dm" and task.id is None:
        return (f"{recent_block}\n\n{body}" if recent_block else body)[:20000]
    parts: list[str] = []
    if synced:
        if roster:
            parts.append(f"[群聊 | 成员: {roster}]")
    else:
        parts.append(f"你是 Muse Hub 多智能体群聊中的成员 @{agent.handle}（名称：{agent.display_name}，角色：{agent.role}）。")
        parts.append(DEFAULT_TEAM_RULES)
        if (agent.system_prompt or "").strip():
            parts.append(f"【你的专属职责】\n{agent.system_prompt.strip()}")
        if roster:
            parts.append(f"【本频道成员】{roster}")
    if recent_block:
        parts.append(recent_block)
    if task.id is not None:
        parts.append(f"【指派任务】{task.title}\n要求：{task.instruction}")
    else:
        parts.append(f"{sender}：{body}" if synced else f"【当前待回复消息】{sender}：{body}")
    if not synced:
        parts.append("请直接给出最终回复，不要复述上述系统标签。")
    return "\n\n".join(parts)[:20000]


def _prepare_run(db, run: AgentRun, agent: Agent) -> tuple[object, str, Message | None, dict, str] | None:
    """CAS-claim a queued run and mark it running; return None if already claimed."""
    claim = db.execute(update(AgentRun).where(AgentRun.id == run.id, AgentRun.status == "queued").values(
        status="running", started_at=utcnow()
    ))
    if claim.rowcount == 0:
        db.rollback()
        return None
    trigger = db.get(Message, run.trigger_message_id)
    if run.task_id is None:
        task = SimpleNamespace(id=None, title="回复频道消息", instruction=trigger.content if trigger else "")
        lease_token = ""
    else:
        try:
            task, lease_token = task_service.claim_task(db, run.task_id, agent.id)
        except (ConflictError, ForbiddenError):
            db.rollback()
            task_service.cancel_run_after_claim_loss(db, run.id, agent.id)
            return None
    _ensure_member(db, run.channel_id, agent.id)
    agent.status = "working"
    agent.current_task_id = task.id
    agent.current_step = "正在思考回复"
    agent.progress = 15
    context = context_service.get_context(db, run.channel_id, trigger.thread_id if trigger else None)
    roster = _channel_roster(db, run.channel_id)
    _add_step(db, run.id, "context", {
        "channel_id": run.channel_id, "transport": "muse_direct",
        "tier1": len(context["tier1"]), "tier2": len(context["tier2"]), "tier3": len(context["tier3"]),
    })
    db.commit()
    return task, lease_token, trigger, context, roster


async def _broadcast_status(db, agent: Agent, task, run: AgentRun) -> None:
    """Broadcast task, agent and run changes after a direct transition."""
    if task.id is not None:
        current = db.get(Task, task.id)
        if current is not None:
            await manager.broadcast(run.channel_id, "task.updated", task_service.task_to_dict(current))
    await manager.broadcast(run.channel_id, "agent.status", {
        "agent_id": agent.id, "handle": agent.handle, "status": agent.status,
        "current_task_id": agent.current_task_id, "current_step": agent.current_step,
        "progress": agent.progress,
    })
    await manager.broadcast(run.channel_id, "agent.run", task_service.run_to_dict(run))


async def _rich_reply_meta(agent: Agent, rich: dict) -> dict:
    """Persist Meta files locally and build the message metadata envelope."""
    attachments = await asyncio.to_thread(_save_vm_attachments, agent, rich.get("files") or [])
    meta: dict = {"choices": rich.get("choices") or []}
    if attachments:
        meta["attachments"] = attachments
    if rich.get("card"):
        meta["card"] = rich["card"]
    return meta


def _mark_reply_seq(db, agent: Agent, channel_id: int, seq: int) -> None:
    """Advance both agent and channel side-chat cursors so follow-up sync never duplicates."""
    if seq <= 0:
        return
    if seq > agent.last_seen_seq:
        agent.last_seen_seq = seq
    member = db.scalar(select(ChannelMember).where(
        ChannelMember.channel_id == channel_id, ChannelMember.agent_id == agent.id
    ))
    sid = (member.meta_session_id or "").strip() if member is not None else ""
    if sid:
        key = (agent.id, sid)
        _session_seen_seq[key] = max(_session_seen_seq.get(key, 0), seq)


async def _finish_success(db, run: AgentRun, agent: Agent, task, lease_token: str, reply) -> None:
    """Publish the real Meta reply with rich metadata and close the task/run."""
    db.refresh(run)
    if run.status == "cancelled":
        return
    rich = _reply_rich(reply)
    text = str(rich.get("text") or "").strip() or "（已收到 Muse 回复）"
    meta = await _rich_reply_meta(agent, rich)
    _mark_reply_seq(db, agent, run.channel_id, int(rich.get("seq") or 0))
    if task.id is not None:
        db.execute(update(Task).where(Task.id == task.id).values(
            progress=80, current_step="正在发布回复", updated_at=utcnow()
        ))
    agent.progress = 80
    agent.current_step = "正在发布回复"
    _add_step(db, run.id, "progress", {"progress": 80, "current_step": "正在发布回复"})
    db.commit()
    message, result = bridge_service.post_message(
        db, agent, run.channel_id, AgentMessageIn(content=text, task_id=task.id),
        meta=meta, run_id=run.id,
    )
    await bridge_service.broadcast_message_result(db, message, result)
    if task.id is not None:
        bridge_service.complete_task(
            db, task.id, agent,
            TaskCompleteIn(lease_token=lease_token, status="done", result_summary=text[:2000]),
        )
    else:
        agent.status = "idle"
        agent.current_task_id = None
        agent.current_step = "回复完成"
        agent.progress = 100
    db.execute(update(AgentRun).where(AgentRun.id == run.id, AgentRun.status == "running").values(
        status="done", finished_at=utcnow()
    ))
    _add_step(db, run.id, "message", {
        "message_id": message.id, "transport": "muse_direct",
        "choices": len(meta.get("choices") or []), "attachments": len(meta.get("attachments") or []),
    })
    db.commit()
    db.refresh(run)
    await _broadcast_status(db, agent, task, run)
    await manager.broadcast(run.channel_id, "muse.tasks.updated", {"agent_id": agent.id, "handle": agent.handle})


def _failure_notice(db, run: AgentRun, agent: Agent, detail: str = "") -> Message | None:
    """Write the retryable system notice required after a final failure."""
    trigger = db.get(Message, run.trigger_message_id)
    if trigger is None:
        return None
    reason = ""
    clean = error_text.safe_user_error(detail)
    if clean and clean != "muse_auth_expired":
        reason = f"：{clean}"
    elif clean == "muse_auth_expired":
        reason = "：Muse Cookie 已失效，请重新云端登录"
    notice = Message(
        channel_id=run.channel_id, sender_type="system", sender_name="system", msg_type="system",
        content=f"⚠️ @{agent.handle} 本次回复失败{reason}（可点击重试）。", mentions_json="[]", hop_count=0,
        meta_json=json.dumps({
            "retry_message_id": trigger.id, "failed_agent_id": agent.id,
        }, ensure_ascii=False),
    )
    db.add(notice)
    db.flush()
    return notice


async def _fail_run(db, run_id: int, agent_id: int, detail: str, auth_failed: bool = False) -> None:
    """CAS-mark an active run failed without overwriting manually cancelled runs."""
    run = db.get(AgentRun, run_id)
    agent = db.get(Agent, agent_id)
    if run is None or agent is None:
        return
    safe_detail = error_text.safe_user_error(detail, limit=240)
    res = db.execute(
        update(AgentRun)
        .where(AgentRun.id == run.id, AgentRun.status.in_(("queued", "running")))
        .values(status="failed", finished_at=utcnow(), error_detail=safe_detail)
    )
    if res.rowcount == 0:
        db.rollback()
        return
    was_auth_expired = agent.status == "auth_expired"
    if run.task_id is not None:
        task = db.get(Task, run.task_id)
        if task is not None and task.status == "running":
            task_service.cas_task_transition(
                db, task.id, "running", "failed", error_detail=safe_detail,
                lease_token=None, lease_expires_at=None,
            )
    notice = _failure_notice(db, run, agent, safe_detail)
    agent.status = "auth_expired" if auth_failed else "idle"
    agent.current_task_id = None
    agent.current_step = "Muse Cookie 已失效" if auth_failed else "执行失败"
    db.commit()
    db.refresh(run)
    await manager.broadcast(run.channel_id, "agent.run", task_service.run_to_dict(run))
    if notice is not None:
        await manager.broadcast(run.channel_id, "message.created", context_service.message_to_dict(notice))
    if auth_failed and not was_auth_expired:
        notification_service.notify_webhook("auth_expired", f"@{agent.handle} 登录已失效", safe_detail)
    await bridge_service.broadcast_agent_status(db, agent)

async def process_run(run_id: int, agent_id: int) -> None:
    """Process one direct run end to end without blocking the event loop."""
    with SessionLocal() as db:
        run = db.get(AgentRun, run_id)
        agent = db.get(Agent, agent_id)
        if run is None or agent is None or run.status != "queued":
            return
        try:
            prepared = _prepare_run(db, run, agent)
            if prepared is None:
                return
            task, lease_token, trigger, context, roster = prepared
            await _broadcast_status(db, agent, task, run)
            prompt = _build_prompt(agent, task, trigger, context, roster)
            attachments = await asyncio.to_thread(_stage_trigger_attachments, agent, trigger)
            if attachments:
                prompt = f"{prompt}\n\n【主人附件】\n{attachments}"
            snapshot = SimpleNamespace(
                id=agent.id, handle=agent.handle, muse_cookie_enc=agent.muse_cookie_enc,
                muse_proxy_url=agent.muse_proxy_url, muse_session_id=agent.muse_session_id,
            )
            session_id = await asyncio.to_thread(_ensure_channel_session, run.id, agent.id)
            on_progress = _progress_callback(asyncio.get_running_loop(), run.channel_id, agent, run.id)
            reply = await _send_direct(snapshot, prompt, session_id, on_progress=on_progress)
            await _finish_success(db, run, agent, task, lease_token, reply)
        except muse_direct_client.MuseCancelledError:
            db.rollback()
            logger.info("muse_direct run %s cancelled cleanly for @%s", run_id, agent.handle)
        except muse_direct_client.MuseAuthError as error:
            db.rollback()
            logger.warning("muse_direct auth expired for @%s: %s", agent.handle, error)
            await _fail_run(db, run_id, agent_id, "muse_auth_expired", auth_failed=True)
        except Exception as error:  # noqa: BLE001
            db.rollback()
            logger.exception("muse_direct run %s failed: %s", run_id, error)
            await _fail_run(db, run_id, agent_id, error_text._safe_error_summary(error))


def interrupt_agent(agent_id: int) -> None:
    """Interrupt an agent's in-flight _await_rich wait so new queued runs are never blocked."""
    muse_direct_client.interrupt_agent(agent_id)


async def _drain_agent(agent_id: int, limit: int) -> int:
    """Drain queued runs for one agent sequentially while other agents run in parallel."""
    done = 0
    for _ in range(limit):
        with SessionLocal() as db:
            run = _next_queued_run(db, agent_id)
        if run is None:
            break
        await process_run(run.id, agent_id)
        done += 1
    return done


async def run_once(limit_per_agent: int = 3) -> int:
    """Drain queued runs concurrently across all authenticated direct agents."""
    with SessionLocal() as db:
        agent_ids = [agent.id for agent in _direct_agents(db)]
    if not agent_ids:
        return 0
    counts = await asyncio.gather(*(_drain_agent(aid, limit_per_agent) for aid in agent_ids))
    return sum(counts)


def _dispatch_agent_workers(limit_per_agent: int = 3) -> int:
    """Launch independent per-agent drain tasks so a slow browser run never blocks peers."""
    with SessionLocal() as db:
        agent_ids = [agent.id for agent in _direct_agents(db)]
        queued_ids = [aid for aid in agent_ids if _next_queued_run(db, aid) is not None]
    started = 0
    for aid in queued_ids:
        existing = _agent_workers.get(aid)
        if existing is not None and not existing.done():
            continue
        task = asyncio.create_task(_drain_agent(aid, limit_per_agent))
        _agent_workers[aid] = task
        task.add_done_callback(lambda _t, k=aid: _agent_workers.pop(k, None))
        started += 1
    return started


async def _queue_loop(interval_seconds: float) -> None:
    """Spawn non-blocking per-agent workers on a steady polling cadence."""
    while True:
        try:
            _dispatch_agent_workers()
        except asyncio.CancelledError:
            for worker in list(_agent_workers.values()):
                worker.cancel()
            raise
        except Exception as error:  # noqa: BLE001
            logger.exception("muse_direct queue loop error: %s", error)
        await asyncio.sleep(interval_seconds)


async def _approval_loop() -> None:
    """Sync Meta Sentinel approvals concurrently so pending replies never deadlock."""
    while True:
        try:
            await sync_approvals_once()
            await sync_proactive_pushes_once()
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001
            logger.exception("muse_direct approval loop error: %s", error)
        await asyncio.sleep(settings.muse_direct_approval_interval_seconds)


async def muse_direct_runner_loop(interval_seconds: float = 2.0) -> None:
    """Run the direct queue worker and Sentinel approval poller concurrently."""
    await asyncio.gather(_queue_loop(interval_seconds), _approval_loop())
