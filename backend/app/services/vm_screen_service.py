"""Live Meta Muse VM browser screen streaming (RFB over Noise-XX) and human takeover."""

import asyncio
import contextlib
import logging
import queue
import secrets
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.exceptions import ConflictError, NotFoundError
from app.models import Agent
from app.services.muse_direct_client import MuseDirectError, _session

logger = logging.getLogger("muse.vm_screen")
RFB_CHUNK_BYTES = 32768
PUMP_POLL_SECONDS = 0.025
HEARTBEAT_SECONDS = 25.0
SESSION_TTL_SECONDS = 1800.0


@dataclass
class VmScreenSession:
    token: str
    agent_id: int
    handle: str
    task_id: str
    control_owner: str = "user"
    current_url: str = ""
    page_title: str = ""
    width: int = 1920
    height: int = 1080
    created_at: float = 0.0
    last_seen_at: float = 0.0
    tasks: list[dict[str, Any]] = field(default_factory=list)


_by_token: dict[str, VmScreenSession] = {}
_by_agent: dict[int, VmScreenSession] = {}


def _prune_expired_sessions() -> None:
    """Evict idle VM screen sessions older than SESSION_TTL_SECONDS."""
    cutoff = time.time() - SESSION_TTL_SECONDS
    expired = [s for s in list(_by_token.values()) if (s.last_seen_at or s.created_at) < cutoff]
    for sess in expired:
        _by_token.pop(sess.token, None)
        if _by_agent.get(sess.agent_id) is sess:
            _by_agent.pop(sess.agent_id, None)


def _vnc_url(token: str) -> str:
    return f"/novnc/vnc.html?autoconnect=true&resize=scale&reconnect=true&path=api/vm-screen/ws/{token}"


def _serialize(session: VmScreenSession | None, agent_id: int) -> dict[str, Any]:
    if session is None:
        return {
            "active": False, "agent_id": agent_id, "task_id": None,
            "control_owner": "none", "current_url": "", "page_title": "",
            "width": 1920, "height": 1080, "vnc_url": None, "session_token": None,
            "tasks": [],
        }
    return {
        "active": True, "agent_id": session.agent_id, "task_id": session.task_id,
        "control_owner": session.control_owner, "current_url": session.current_url,
        "page_title": session.page_title, "width": session.width, "height": session.height,
        "vnc_url": _vnc_url(session.token), "session_token": session.token,
        "tasks": list(session.tasks),
    }


def _load_direct_agent(db: Session, agent_id: int) -> Agent:
    agent = db.get(Agent, agent_id)
    if agent is None:
        raise NotFoundError("未找到该智能体")
    if agent.transport != "muse_direct":
        raise ConflictError("仅 Meta 直连型（muse_direct）智能体支持查看虚拟机画面")
    if not agent.muse_cookie_enc:
        raise ConflictError("该智能体尚未登录 Meta Muse，请先完成云端登录")
    return agent


def _extract_meta(payload: dict[str, Any], fallback_task_id: str = "") -> dict[str, Any]:
    lease = payload.get("lease") if isinstance(payload.get("lease"), dict) else {}
    site = payload.get("current_site") if isinstance(payload.get("current_site"), dict) else {}
    tab = payload.get("latest_tab") if isinstance(payload.get("latest_tab"), dict) else {}
    task_id = str(
        payload.get("browser_task_id") or payload.get("task_id")
        or payload.get("presented_task_id") or lease.get("task_id") or fallback_task_id
    )
    owner = str(payload.get("control_owner") or lease.get("control_owner") or "agent")
    return {
        "task_id": task_id,
        "control_owner": owner,
        "current_url": str(site.get("url") or tab.get("url") or ""),
        "page_title": str(site.get("page_title") or tab.get("title") or payload.get("title") or ""),
        "width": int(payload.get("width") or 1920),
        "height": int(payload.get("height") or 1080),
    }


def _summarize_tasks(raw_tasks: Any) -> list[dict[str, Any]]:
    """Normalize and prioritize browser tasks (AI / real webpage first, newest first)."""
    if not isinstance(raw_tasks, list):
        return []
    items: list[dict[str, Any]] = []
    for row in raw_tasks:
        if not isinstance(row, dict):
            continue
        meta = _extract_meta(row)
        if not meta["task_id"]:
            continue
        site = row.get("current_site") if isinstance(row.get("current_site"), dict) else {}
        items.append({
            **meta,
            "owner_kind": str(row.get("owner_kind") or "agent"),
            "domain": str(site.get("domain") or ""),
            "updated_at_ms": int(row.get("updated_at_ms") or 0),
        })
    items.sort(key=lambda t: (
        t["owner_kind"] == "main_agent",
        bool(t["current_url"] and not t["current_url"].startswith("chrome://")),
        t["updated_at_ms"],
    ), reverse=True)
    return items


def _present_task(gw, meta: dict[str, Any]) -> dict[str, Any] | None:
    """Wake/present a browser task and merge its latest viewport/owner fields."""
    try:
        presented = gw.call_json("browser_task.present", path_params={"task_id": meta["task_id"]}, body={}, timeout=20)
        if isinstance(presented, dict):
            pmeta = _extract_meta(presented, meta["task_id"])
            return {
                **meta,
                "control_owner": pmeta["control_owner"],
                "current_url": pmeta["current_url"] or meta["current_url"],
                "page_title": pmeta["page_title"] or meta["page_title"],
                "width": pmeta["width"],
                "height": pmeta["height"],
            }
        return meta
    except Exception as exc:  # noqa: BLE001
        logger.info("browser_task.present failed for %s (%s)", meta["task_id"], exc)
        return None


def _ensure_browser_task(agent: Agent, requested_task_id: str | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    with _session(agent, slot="approval", use_pool=False) as gw:
        ctx = gw.call_json("computer.context", timeout=15) or {}
        tasks = _summarize_tasks(ctx.get("tasks") if isinstance(ctx, dict) else [])
        chosen = next((t for t in tasks if requested_task_id and t["task_id"] == requested_task_id), None)
        if chosen is None and tasks:
            chosen = tasks[0]
        if chosen is not None:
            presented = _present_task(gw, chosen)
            if presented is not None:
                return presented, tasks
        lease = gw.call_json("browser.lease", body={"lease_id": str(uuid.uuid4())}, timeout=45)
        if not isinstance(lease, dict):
            raise MuseDirectError("唤起 Muse 虚拟机浏览器失败")
        meta = _extract_meta(lease)
        if not meta["task_id"]:
            raise MuseDirectError("Meta VM 未返回有效的浏览器任务 ID")
        if not any(t["task_id"] == meta["task_id"] for t in tasks):
            tasks = [{**meta, "owner_kind": "user", "domain": "", "updated_at_ms": int(time.time() * 1000)}, *tasks]
        return meta, tasks


def start_screen(db: Session, agent_id: int, task_id: str | None = None) -> dict[str, Any]:
    """Attach to an existing (or requested) Muse VM browser task or lease one on demand."""
    _prune_expired_sessions()
    agent = _load_direct_agent(db, agent_id)
    meta, tasks = _ensure_browser_task(agent, requested_task_id=(task_id or "").strip() or None)
    now = time.time()
    old = _by_agent.get(agent_id)
    if old and old.task_id == meta["task_id"]:
        old.control_owner = meta["control_owner"]
        old.current_url = meta["current_url"] or old.current_url
        old.page_title = meta["page_title"] or old.page_title
        old.tasks = tasks
        old.last_seen_at = now
        return _serialize(old, agent_id)
    if old:
        _by_token.pop(old.token, None)
    token = secrets.token_urlsafe(24)
    session = VmScreenSession(
        token=token, agent_id=agent.id, handle=agent.handle,
        task_id=meta["task_id"], control_owner=meta["control_owner"],
        current_url=meta["current_url"], page_title=meta["page_title"],
        width=meta["width"], height=meta["height"], created_at=now, last_seen_at=now,
        tasks=tasks,
    )
    _by_token[token] = session
    _by_agent[agent_id] = session
    return _serialize(session, agent_id)


def get_screen_status(db: Session, agent_id: int) -> dict[str, Any]:
    """Refresh live VM browser status, control ownership and active browser task list."""
    _prune_expired_sessions()
    agent = _load_direct_agent(db, agent_id)
    session = _by_agent.get(agent_id)
    if session is None:
        return _serialize(None, agent_id)
    session.last_seen_at = time.time()
    with contextlib.suppress(Exception):
        with _session(agent, slot="approval", use_pool=True) as gw:
            ctx = gw.call_json("computer.context", timeout=10)
            if isinstance(ctx, dict):
                session.tasks = _summarize_tasks(ctx.get("tasks"))
            detail = gw.call_json("browser_task.get", path_params={"task_id": session.task_id}, timeout=10)
            if isinstance(detail, dict):
                meta = _extract_meta(detail, session.task_id)
                session.control_owner = meta["control_owner"]
                if meta["current_url"]:
                    session.current_url = meta["current_url"]
                if meta["page_title"]:
                    session.page_title = meta["page_title"]
    return _serialize(session, agent_id)


def takeover_screen(db: Session, agent_id: int) -> dict[str, Any]:
    """Claim interactive human control over the Muse VM browser."""
    agent = _load_direct_agent(db, agent_id)
    session = _by_agent.get(agent_id)
    if session is None:
        return start_screen(db, agent_id)
    with _session(agent, slot="approval", use_pool=True) as gw:
        try:
            res = gw.call_json("browser_task.takeover", path_params={"task_id": session.task_id}, body={}, timeout=15)
            if isinstance(res, dict):
                session.control_owner = _extract_meta(res, session.task_id)["control_owner"]
            else:
                session.control_owner = "user"
        except Exception:  # noqa: BLE001
            lease = gw.call_json("browser.lease", body={"lease_id": str(uuid.uuid4())}, timeout=30)
            if isinstance(lease, dict):
                meta = _extract_meta(lease, session.task_id)
                session.task_id = meta["task_id"] or session.task_id
                session.control_owner = meta["control_owner"]
    return _serialize(session, agent_id)


def release_screen(db: Session, agent_id: int, close_browser: bool = False) -> dict[str, Any]:
    """Hand browser control back to Muse (and optionally close the browser task)."""
    agent = _load_direct_agent(db, agent_id)
    session = _by_agent.get(agent_id)
    if session is None:
        return _serialize(None, agent_id)
    with _session(agent, slot="approval", use_pool=True) as gw:
        with contextlib.suppress(Exception):
            gw.call_json("browser_task.release", path_params={"task_id": session.task_id}, body={}, timeout=10)
        if close_browser:
            with contextlib.suppress(Exception):
                gw.call_json("browser_task.close", path_params={"task_id": session.task_id}, body={}, timeout=10)
    if close_browser:
        _by_agent.pop(agent_id, None)
        _by_token.pop(session.token, None)
        return _serialize(None, agent_id)
    session.control_owner = "agent"
    return _serialize(session, agent_id)


def paste_clipboard(db: Session, agent_id: int, text: str) -> dict[str, Any]:
    """Push UTF-8 text into the active Muse VM browser clipboard."""
    agent = _load_direct_agent(db, agent_id)
    session = _by_agent.get(agent_id)
    if session is None:
        raise ConflictError("请先打开虚拟机实时画面后再粘贴文本")
    with _session(agent, slot="approval", use_pool=True) as gw:
        gw.call_json(
            "browser_task.clipboard.paste",
            path_params={"task_id": session.task_id},
            body={"text": text},
            timeout=10,
        )
    return {"ok": True, "length": len(text)}


def get_session_by_token(token: str) -> VmScreenSession | None:
    return _by_token.get(token)
