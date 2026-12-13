"""Isolated adapter around muse-cli for direct Meta Muse connections."""

import contextlib
import json
import os
import re
import threading
import time
from typing import Any, Callable, Iterator

import httpx

from app.core.config import settings
from app.core.security import decrypt_secret
from app.services.error_text import _friendly_error

PROXY_KEYS = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")
NO_PROXY_KEYS = ("NO_PROXY", "no_proxy")
PROXY_LOCK = threading.RLock()
_POOL_LOCK = threading.Lock()
_GW_POOL: dict[tuple, tuple[threading.Lock, Any, float]] = {}
_CANCEL_LOCK = threading.Lock()
_CANCEL_EVENTS: dict[int, threading.Event] = {}
GW_TTL_SECONDS = 240.0
MUSE_WEB_ORIGIN = "https://muse.ai"
MUSE_SUBSCRIPTION_ACTION_ID = "40b8543b16fd341fb0eabb78dda06647b09e0e8472"
MUSE_SUBSCRIPTION_PATH = "/"
MUSE_SUBSCRIPTION_BODY = '[{"includeAgreement":true}]'
WORKSPACE_PERSONA_FILES = ("IDENTITY.md", "SOUL.md", "AGENTS.md", "USER.md", "MEMORY.md")
MAX_WORKSPACE_FILE_CHARS = 50_000
VM_SUBDIR_ROOTS = ("your_files", "workspace", "output", "uploads", "downloads")
PROGRESS_THROTTLE_SECONDS = 1.5
SILENT_PROGRESS_SECONDS = 12.0
SILENT_STALL_SECONDS = 35.0
SILENT_NOTICE_INTERVAL_SECONDS = 10.0


class MuseDirectError(RuntimeError):
    """A transport or protocol failure while talking to Meta Muse."""


class MuseAuthError(MuseDirectError):
    """The stored Muse cookie is missing, expired or rejected."""


class MuseCancelledError(MuseDirectError):
    """The active generation run was manually cancelled by the operator."""


def interrupt_agent(agent_id: int) -> None:
    """Signal any in-flight _await_rich loop for this agent to abort immediately."""
    with _CANCEL_LOCK:
        evt = _CANCEL_EVENTS.get(agent_id)
        if evt is not None:
            evt.set()


def _begin_cancel_event(agent_id: int | None) -> threading.Event | None:
    if agent_id is None:
        return None
    evt = threading.Event()
    with _CANCEL_LOCK:
        _CANCEL_EVENTS[agent_id] = evt
    return evt


def _clear_cancel_event(agent_id: int | None, evt: threading.Event | None) -> None:
    if agent_id is None or evt is None:
        return
    with _CANCEL_LOCK:
        if _CANCEL_EVENTS.get(agent_id) is evt:
            _CANCEL_EVENTS.pop(agent_id, None)


@contextlib.contextmanager
def _proxy_environment(proxy: str) -> Iterator[None]:
    """Temporarily isolate proxy variables so accounts never share an IP."""
    with PROXY_LOCK:
        previous = {key: os.environ.get(key) for key in (*PROXY_KEYS, *NO_PROXY_KEYS)}
        try:
            for key in PROXY_KEYS:
                if proxy:
                    os.environ[key] = proxy
                else:
                    os.environ.pop(key, None)
            for key in NO_PROXY_KEYS:
                os.environ.pop(key, None)
            yield
        finally:
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


def _is_auth_error(error: Exception) -> bool:
    """Recognize muse-cli auth failures across versions."""
    return error.__class__.__name__ == "AuthError" or getattr(error, "status", None) in (401, 403)


def _translate(error: Exception) -> None:
    """Convert muse-cli exceptions into the small bridge error surface."""
    if isinstance(error, MuseDirectError):
        raise error
    if _is_auth_error(error):
        raise MuseAuthError("Muse 登录已失效，请更新 Cookie") from error
    raise MuseDirectError(f"Meta Muse 通信失败：{_friendly_error(error)}") from error


def _parse_json_cookies(raw: str) -> str | None:
    """Parse JSON dict or Cookie-Editor array into a Cookie header string."""
    try:
        parsed = json.loads(raw)
    except ValueError:
        return None
    if isinstance(parsed, dict):
        src = parsed.get("cookies") if isinstance(parsed.get("cookies"), dict) else parsed
        pairs = [f"{k}={v}" for k, v in src.items() if k and v is not None]
        return "; ".join(pairs) if pairs else None
    if isinstance(parsed, list):
        pairs = [
            f"{item['name']}={item['value']}"
            for item in parsed
            if isinstance(item, dict) and item.get("name") and item.get("value") is not None
        ]
        return "; ".join(pairs) if pairs else None
    return None


def normalize_cookies(raw: str) -> str:
    """Normalize bare hatch_sess, Cookie header, JSON, or Netscape jar to k=v pairs."""
    text = (raw or "").strip()
    if text.lower().startswith("cookie:"):
        text = text.split(":", 1)[1].strip()
    if not text:
        raise MuseAuthError("该智能体尚未配置 Muse Cookie")
    if text[0] in "{[":
        parsed = _parse_json_cookies(text)
        if parsed:
            return parsed
    jar_pairs = []
    for line in text.splitlines():
        cleaned = line.removeprefix("#HttpOnly_").strip()
        if not cleaned or cleaned.startswith("#"):
            continue
        cols = cleaned.split("\t")
        if len(cols) >= 7 and cols[0].lower() in ("muse.ai", ".muse.ai"):
            jar_pairs.append(f"{cols[5]}={cols[6]}")
    if jar_pairs:
        return "; ".join(jar_pairs)
    single = " ".join(text.split())
    if "=" not in single and ";" not in single:
        return f"hatch_sess={single}"
    return single


def _open_gateway(cookies: str, proxy: str) -> Any:
    """Create one fresh authenticated muse-cli Gateway under the account proxy."""
    with _proxy_environment(proxy):
        from muse_cli.gateway import Gateway

        return Gateway(cookies)


def _acquire_pooled(key: tuple, cookies: str, proxy: str) -> tuple[threading.Lock, Any]:
    """Return a warm Gateway for key or open a fresh one when missing/expired."""
    now = time.time()
    with _POOL_LOCK:
        entry = _GW_POOL.get(key)
        if entry is not None and (now - entry[2]) < GW_TTL_SECONDS:
            return entry[0], entry[1]
        if entry is not None:
            _GW_POOL.pop(key, None)
            with contextlib.suppress(Exception):
                entry[1].close()
    gw = _open_gateway(cookies, proxy)
    lock = threading.Lock()
    with _POOL_LOCK:
        _GW_POOL[key] = (lock, gw, time.time())
    return lock, gw


def _evict_pooled(key: tuple) -> None:
    """Drop and close a broken cached Gateway."""
    with _POOL_LOCK:
        entry = _GW_POOL.pop(key, None)
    if entry is not None:
        with contextlib.suppress(Exception):
            entry[1].close()


def clear_gateway_pool() -> int:
    """Close idle cached Gateways safely without interrupting in-flight libcurl calls."""
    with _POOL_LOCK:
        entries = list(_GW_POOL.values())
        _GW_POOL.clear()
    for lock, gateway, _created in entries:
        if lock.acquire(timeout=2.0):
            try:
                with contextlib.suppress(Exception):
                    gateway.close()
            finally:
                lock.release()
    return len(entries)


def _default_proxy() -> str:
    """Read the hot-reloaded DB proxy without making client imports cyclic."""
    try:
        from app.services import notification_service

        return notification_service.get_default_proxy()
    except Exception:  # noqa: BLE001 - proxy lookup is optional
        return ""


@contextlib.contextmanager
def _session(agent, slot: str = "approval", use_pool: bool = True) -> Iterator[Any]:
    """Reuse a warm per-agent Gateway when possible; evict cleanly on failure."""
    if not getattr(agent, "muse_cookie_enc", None):
        raise MuseAuthError("该智能体尚未配置 Muse Cookie")
    try:
        cookies = normalize_cookies(decrypt_secret(agent.muse_cookie_enc))
    except ValueError as error:
        raise MuseAuthError("Muse Cookie 密文无法解密") from error
    proxy = getattr(agent, "muse_proxy_url", None) or _default_proxy() or settings.muse_default_proxy
    agent_id = getattr(agent, "id", None)
    if not use_pool or agent_id is None:
        gateway = None
        try:
            gateway = _open_gateway(cookies, proxy)
            yield gateway
        except MuseDirectError:
            raise
        except Exception as error:  # noqa: BLE001
            _translate(error)
        finally:
            if gateway is not None:
                with contextlib.suppress(Exception):
                    gateway.close()
        return
    key = (agent_id, slot, agent.muse_cookie_enc, proxy)
    try:
        lock, gateway = _acquire_pooled(key, cookies, proxy)
        with lock:
            yield gateway
    except MuseDirectError:
        _evict_pooled(key)
        raise
    except Exception as error:  # noqa: BLE001
        _evict_pooled(key)
        _translate(error)


def _fallback_approvals(raw: dict, now_ms: int) -> list[dict]:
    """Best-effort parser used only when muse-cli exposes no bridge module."""
    rows = raw.get("pending_approvals") or raw.get("pending") or []
    result = []
    for item in rows if isinstance(rows, list) else []:
        if not isinstance(item, dict):
            continue
        approval_id = str(item.get("approval_id") or "")
        expires = item.get("request_expires_at_ms") or item.get("expires_at_ms")
        if not approval_id or (isinstance(expires, (int, float)) and expires < now_ms):
            continue
        options = item.get("decision_options")
        result.append({
            "id": approval_id,
            "session_id": item.get("session_id"),
            "title": item.get("summary_title") or item.get("action_label") or "Meta Muse 审批",
            "action": item.get("action_description") or item.get("action_label") or "",
            "summary": item.get("purpose_summary") or item.get("short_explanation") or "",
            "details": {},
            "expires_at_ms": expires if isinstance(expires, (int, float)) else None,
            "revision": item.get("message_revision"),
            "options": [
                {"kind": str(o.get("kind") or ""), "label": str(o.get("label") or o.get("kind") or ""),
                 "scope": o.get("scope") if isinstance(o.get("scope"), (str, dict)) else None}
                for o in options if isinstance(o, dict) and o.get("kind")
            ] if isinstance(options, list) else [
                {"kind": "allow_once", "label": "允许一次", "scope": None},
                {"kind": "deny", "label": "拒绝", "scope": None},
            ],
        })
    return result


def _approval_rows(raw: dict) -> list[dict]:
    """Select the newest pending row for each approval id."""
    if not isinstance(raw, dict):
        return []
    rows = raw.get("pending_approvals")
    if not isinstance(rows, list):
        rows = raw.get("pending")
    if not isinstance(rows, list):
        return []
    newest: dict[str, tuple[float, dict]] = {}
    for item in rows:
        if not isinstance(item, dict):
            continue
        approval_id = str(item.get("approval_id") or "").strip()
        if not approval_id:
            continue
        requested = item.get("requested_at_ms")
        stamp = float(requested) if isinstance(requested, (int, float)) else 0.0
        if approval_id not in newest or stamp >= newest[approval_id][0]:
            newest[approval_id] = (stamp, item)
    return [item for _, item in sorted(newest.values(), key=lambda pair: pair[0])]


def normalize_approvals(raw: dict, now_ms: int) -> list[dict]:
    """Parse egress.approvals through muse-cli's approval_row contract."""
    try:
        from muse_cli.bridge import approval_row
    except ImportError:
        return _fallback_approvals(raw, now_ms)
    parsed = []
    for item in _approval_rows(raw):
        row = approval_row(item, now_ms)
        if row is not None:
            parsed.append(row)
    return parsed


def list_pending_approvals(agent) -> list[dict]:
    """Read Meta Sentinel approvals for exactly one account."""
    with _session(agent) as gateway:
        raw = gateway.call_json("egress.approvals", body={}, timeout=15)
        return normalize_approvals(raw, int(time.time() * 1000))


def decide_approval(
    agent,
    external_approval_id: str,
    decision: str,
    always_scope: str | None = None,
    expected_message_revision: int | None = None,
) -> dict:
    """Relay a real decision to Meta Sentinel."""
    body: dict[str, Any] = {
        "approval_id": external_approval_id,
        "decision": decision,
        "notification_channel": "ui",
    }
    if always_scope:
        body["always_scope"] = always_scope
        if decision == "allow_always":
            body["allow_always_scope"] = always_scope
    if expected_message_revision is not None:
        body["expected_message_revision"] = expected_message_revision
    with _session(agent) as gateway:
        return gateway.call_json(
            "egress.approval.decide",
            path_params={"approval_id": external_approval_id},
            body=body,
            timeout=15,
        ) or {"ok": True}


def validate_credentials(agent) -> bool:
    """Open a fresh session and read approvals to prove the cookie/proxy work."""
    with _session(agent, slot="validate", use_pool=False) as gateway:
        gateway.call_json("egress.approvals", body={}, timeout=10)
    return True


def _node_id() -> str:
    """Resolve the Meta Muse node id from env or muse-cli config."""
    value = os.environ.get("MUSE_NODE_ID", "").strip()
    if value:
        return value
    try:
        from muse_cli.cli import load_config

        value = str(load_config().get("node_id") or "")
    except Exception as error:  # noqa: BLE001
        raise MuseDirectError("无法读取 muse-cli node_id") from error
    if not value:
        raise MuseDirectError("muse-cli 配置缺少 node_id")
    return value


def _is_commentary(event: dict) -> bool:
    """Detect Meta Muse pre-tool commentary messages that precede the real final reply."""
    payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    meta = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    return bool(
        meta.get("public_commentary")
        or str(meta.get("message_kind") or "").lower() == "commentary"
        or str(meta.get("recipient") or "").lower() == "commentary"
    )


def _is_reply(event: dict, baseline: int) -> bool:
    """Prefer muse-cli's reply discriminator, never treating pre-tool commentary as final."""
    if _is_commentary(event):
        return False
    try:
        from muse_cli.cli import is_reply

        return bool(is_reply(event, baseline))
    except ImportError:
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        return (
            event.get("event_name") == "message.assistant"
            and int(event.get("seq") or 0) > baseline
            and bool(payload.get("status"))
            and bool(payload.get("display_text") or payload.get("content"))
        )


def _send_once(agent, params: dict, scope: dict, timeout: float, use_pool: bool) -> str:
    """Send one message over a warm or fresh Gateway and poll rapidly for reply."""
    with _session(agent, slot="chat", use_pool=use_pool) as gateway:
        history = gateway.call_json("chat.history", body={"limit": 1, **scope}, timeout=15)
        baseline = max((int(event.get("seq") or 0) for event in history.get("chat_events", [])), default=0)
        gateway._open("chat.stream", body=params)  # noqa: SLF001 - muse-cli public workflow
        deadline = time.time() + max(1.0, timeout)
        while time.time() < deadline:
            try:
                history = gateway.call_json("chat.history", body={"limit": 10, **scope}, timeout=15)
            except (TimeoutError, OSError):
                time.sleep(0.5)
                continue
            events = sorted(history.get("chat_events", []), key=lambda event: event.get("seq", 0))
            for event in events:
                if _is_reply(event, baseline):
                    payload = event.get("payload") or {}
                    return str(payload.get("display_text") or payload.get("content") or "").strip()
            time.sleep(0.35)
    raise MuseDirectError("等待 Meta Muse 回复超时")


class RichReply(str):
    """Backward-compatible string reply that also carries rich metadata."""

    def __new__(cls, text: str, rich: dict):
        instance = str.__new__(cls, text)
        instance.rich = rich
        return instance


def send_message(agent, text: str, session_id: str | None = None, timeout: float = 120.0,
                 on_progress: Callable[[str], None] | None = None) -> str:
    """Send through the rich path while preserving the legacy string return."""
    rich = send_message_rich(agent, text, session_id=session_id, timeout=timeout, on_progress=on_progress)
    return RichReply(str(rich.get("text") or ""), rich)


def list_chat_events(agent, session_id: str | None = None, limit: int = 30) -> list[dict]:
    """Read recent chat history events on the warm approval slot."""
    scope = {"session_id": session_id} if session_id else {}
    with _session(agent, slot="approval") as gateway:
        history = gateway.call_json("chat.history", body={"limit": limit, **scope}, timeout=15)
    events = history.get("chat_events", []) if isinstance(history, dict) else []
    return [event for event in events if isinstance(event, dict)]


def rich_message(event: dict) -> dict | None:
    """Public wrapper around muse-cli bridge.to_message."""
    return _event_to_rich(event)


def create_session(agent, title: str = "Muse Hub") -> str:
    """Create an isolated Meta chat session for side-thread work."""
    from muse_cli import cli as muse_cli
    with _session(agent, slot="chat") as gateway:
        data = muse_cli.start_session(gateway, title)
    return str(data.get("session_id") or data.get("id") or "")


def list_meta_sessions(agent, limit: int = 25) -> list[dict]:
    """List writable official Meta Muse sessions so users can attach an existing thread."""
    with _session(agent, slot="approval") as gateway:
        raw = gateway.call_json("sessions.list", body={}, timeout=15)
    rows = raw.get("sessions") if isinstance(raw, dict) else []
    items: list[dict] = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not row.get("session_id"):
            continue
        if row.get("can_send_messages") is False or row.get("archived"):
            continue
        items.append({
            "session_id": str(row["session_id"]),
            "title": str(row.get("title") or ("主会话" if row.get("is_primary") else "未命名旁聊"))[:80],
            "snippet": str(row.get("snippet") or "").strip()[:100],
            "is_primary": bool(row.get("is_primary")),
            "updated_at_ms": int(row.get("updated_at_ms") or 0),
        })
    items.sort(key=lambda s: (s["is_primary"], s["updated_at_ms"]), reverse=True)
    return items[:limit]


def list_native_tasks(agent) -> list[dict]:
    """Read Meta Muse's real scheduled tasks/reminders, excluding internal heartbeats."""
    with _session(agent, slot="approval") as gateway:
        raw = gateway.call_json("tasks.list", timeout=12)
    schedules = raw.get("schedules") if isinstance(raw, dict) else []
    items = []
    for row in schedules if isinstance(schedules, list) else []:
        if not isinstance(row, dict) or row.get("is_heartbeat"):
            continue
        job_id = str(row.get("id") or "").strip()
        if not job_id:
            continue
        items.append({
            "job_id": job_id,
            "title": str(row.get("title") or job_id),
            "schedule_key": str(row.get("schedule_key") or ""),
            "mode": str(row.get("mode") or "task"),
            "enabled": bool(row.get("enabled", True)),
            "next_run_at_utc": row.get("next_run_at_utc"),
            "timezone": str(row.get("timezone") or "Asia/Shanghai"),
            "pausable": bool(row.get("pausable", True)),
        })
    return items


def control_native_task(agent, job_id: str, action: str) -> dict:
    """Pause, resume, run or delete a native Meta Muse scheduled task."""
    method_map = {
        "pause": "tasks.pause",
        "resume": "tasks.resume",
        "run": "tasks.run",
        "delete": "tasks.delete",
    }
    method = method_map.get(action)
    if not method:
        raise MuseDirectError(f"不支持的任务操作：{action}")
    with _session(agent, slot="approval") as gateway:
        return gateway.call_json(method, path_params={"job_id": job_id}, body={}, timeout=15) or {"ok": True}


def list_recent_scheduled_runs(agent, limit: int = 8) -> list[dict]:
    """Return recent Meta native scheduled task runs for proactive delivery fallback."""
    with _session(agent, slot="approval") as gateway:
        raw = gateway.call_json("tasks.runs", body={"limit": limit}, timeout=15)
    runs = raw.get("runs") if isinstance(raw, dict) else raw
    return [row for row in runs if isinstance(row, dict)] if isinstance(runs, list) else []


_HATCH_MARKER_RE = re.compile(r"\[\[hatch_[a-zA-Z0-9_.:-]+\]\]")


def _clean_muse_text(raw: str) -> str:
    """Strip Meta internal [[hatch_widget:...]] markers from assistant text."""
    return _HATCH_MARKER_RE.sub("", raw or "").strip()


def _event_to_rich(event: dict) -> dict | None:
    """Map one event through muse-cli bridge, stripping widget placeholders."""
    try:
        from muse_cli.bridge import to_message
    except ImportError:
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        text = _clean_muse_text(str(payload.get("display_text") or payload.get("content") or ""))
        return {"text": text, "choices": [], "files": [], "seq": int(event.get("seq") or 0)} if text else None
    row = to_message(event)
    if not row:
        return None
    return {
        "text": _clean_muse_text(str(row.get("text") or "")),
        "choices": row.get("choices") if isinstance(row.get("choices"), list) else [],
        "files": row.get("files") if isinstance(row.get("files"), list) else [],
        "card": row.get("card"),
        "push": bool(row.get("push")),
        "final": bool(row.get("final")),
        "seq": int(row.get("seq") or 0),
    }


def _find_payload_value(payload: Any, keys: tuple[str, ...], depth: int = 3) -> str | None:
    """Find the first non-empty scalar for keys inside nested event payloads."""
    if depth < 0 or not isinstance(payload, (dict, list)):
        return None
    if isinstance(payload, list):
        for item in payload:
            found = _find_payload_value(item, keys, depth - 1)
            if found:
                return found
        return None
    for key in keys:
        value = payload.get(key)
        if isinstance(value, (str, int, float)) and str(value).strip():
            return str(value).strip()
    for value in payload.values():
        found = _find_payload_value(value, keys, depth - 1)
        if found:
            return found
    return None


def _domain_label(raw: str) -> str:
    """Reduce a URL to a short host label for a progress line."""
    text = str(raw or "").strip()
    if "://" in text:
        text = text.split("://", 1)[1]
    text = text.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    return text[:80] or "网页"


def _action_label(raw: str) -> str:
    """Translate common browser actions while preserving unknown labels."""
    text = str(raw or "").strip()
    labels = {"click": "点击", "left_click": "点击", "type": "输入", "input": "输入",
              "navigate": "打开网页", "open": "打开网页", "screenshot": "截图"}
    return labels.get(text.lower(), text)[:60]


def _progress_text(event: dict) -> str | None:
    """Translate one Meta execution event into a short Chinese progress line."""
    payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    if _is_commentary(event):
        comment = _clean_muse_text(str(payload.get("display_text") or payload.get("content") or ""))
        return comment[:80] if comment else None
    name = str(event.get("event_name") or "").lower()
    tool_event = any(key in name for key in ("tool.call", "tool.start"))
    browser_event = any(key in name for key in (
        "browser", "computer", "action", "navigate", "click", "screenshot", "presentation"))
    if not (tool_event or browser_event or "delta.status" in name or "thinking" in name):
        return None
    if "screenshot" in name or "presentation" in name:
        return "正在生成截图或文件..."
    url = _find_payload_value(payload, ("url", "domain", "href"))
    if url:
        return f"正在打开网页: {_domain_label(url)}"
    action = _find_payload_value(payload, ("action", "title", "step", "label"))
    if browser_event and action:
        return f"正在浏览器操作: {_action_label(action)}"
    blob = json.dumps(payload, ensure_ascii=False).lower()
    if any(key in blob for key in ("search", "web_search", "搜索", "检索")):
        return "正在检索网页..."
    tool = payload.get("tool") or payload.get("tool_name") or payload.get("name")
    if isinstance(tool, dict):
        tool = tool.get("name") or tool.get("tool") or tool.get("type")
    if tool and not browser_event:
        return f"正在执行工具: {tool}"
    if "thinking" in name:
        return "正在思考..."
    if action:
        return f"正在浏览器操作: {_action_label(action)}"
    return "正在浏览器操作..." if browser_event else "正在处理..."


def _emit_text(text: str | None, callback: Callable[[str], None] | None,
               last: list[float]) -> bool:
    """Invoke the callback at most once per throttle window; never break the reply."""
    if callback is None or not text:
        return False
    now = time.monotonic()
    if now - last[0] < PROGRESS_THROTTLE_SECONDS:
        return False
    last[0] = now
    try:
        callback(text)
        return True
    except Exception:  # noqa: BLE001 - progress is best effort
        return False


def _emit_progress(event: dict, callback: Callable[[str], None] | None, last: list[float]) -> None:
    """Translate and throttle one execution event."""
    _emit_text(_progress_text(event), callback, last)


def _silent_heartbeat(started_at: float, last_event_at: float,
                       last_notice_at: float, now: float, site: str = "") -> str | None:
    """Return a throttled Chinese heartbeat when Muse stays silent too long."""
    silent = now - last_event_at
    if silent < SILENT_PROGRESS_SECONDS:
        return None
    if now - last_notice_at < SILENT_NOTICE_INTERVAL_SECONDS:
        return None
    elapsed = int(max(0.0, now - started_at))
    if silent >= SILENT_STALL_SECONDS:
        where = f"当前停在 {site}，" if site else ""
        return (f"已等待 {elapsed}s 无新进度（{where}可能卡在网页验证或待审批，"
                "可点「看 VM」接管或「停止」）")
    return f"已运行 {elapsed}s，等待 Muse 返回下一步..."


def _browser_progress_snapshot(gateway) -> tuple[str, str, str] | None:
    """Best-effort read of Meta VM's live browser step from computer.context."""
    try:
        ctx = gateway.call_json("computer.context", timeout=5)
    except Exception:  # noqa: BLE001 - optional enrichment, never breaks reply
        return None
    tasks = ctx.get("tasks") if isinstance(ctx, dict) else None
    if not isinstance(tasks, list) or not tasks:
        return None
    picked = next((t for t in tasks if isinstance(t, dict) and t.get("owner_kind") == "main_agent"), None)
    if picked is None:
        return None
    site = picked.get("current_site") if isinstance(picked.get("current_site"), dict) else {}
    domain = str(site.get("domain") or _domain_label(str(site.get("url") or ""))).strip()
    title = str(site.get("page_title") or "").strip()[:32]
    activity = str(picked.get("activity_title") or picked.get("display_status") or "").strip()[:40]
    step = int(picked.get("step_count") or 0)
    if not domain or domain == "newtab":
        return None
    sig = f"{picked.get('browser_task_id')}|{step}|{domain}|{title}|{activity}"
    step_tag = f"第{step}步" if step > 0 else "运行中"
    label = f"{title} ({domain})" if title and title != domain else domain
    text = f"🌐 浏览器({step_tag}) · {label}" + (f" · {activity}" if activity else "")
    return sig, text[:120], domain


def _await_rich(gateway, baseline: int, scope: dict, timeout: float,
                on_progress: Callable[[str], None] | None = None,
                cancel_event: threading.Event | None = None) -> dict:
    """Poll history + live VM browser context until one assistant reply is final."""
    now_wall = time.time()
    deadline = now_wall + max(1.0, timeout)
    hard_deadline = now_wall + max(timeout, 300.0)
    last_progress = [0.0]
    started_at = last_event_at = last_notice_at = last_vm_poll = time.monotonic()
    max_seq, last_vm_sig, active_site = baseline, "", ""
    while time.time() < deadline:
        if cancel_event is not None and cancel_event.is_set():
            raise MuseCancelledError("已手动停止生成")
        history = gateway.call_json("chat.history", body={"limit": 20, **scope}, timeout=15)
        events = sorted(history.get("chat_events", []), key=lambda event: event.get("seq", 0))
        for event in events:
            seq = int(event.get("seq") or 0)
            if seq > max_seq:
                max_seq, last_event_at = seq, time.monotonic()
                deadline = min(hard_deadline, max(deadline, time.time() + 60.0))
                _emit_progress(event, on_progress, last_progress)
            if _is_reply(event, baseline):
                rich = _event_to_rich(event)
                if rich is not None:
                    return rich
        now = time.monotonic()
        if on_progress is not None and (now - last_vm_poll) >= 3.0:
            last_vm_poll = now
            snap = _browser_progress_snapshot(gateway)
            if snap and snap[0] != last_vm_sig:
                last_vm_sig, active_site = snap[0], snap[2]
                last_event_at = now
                deadline = min(hard_deadline, max(deadline, time.time() + 90.0))
                _emit_text(snap[1], on_progress, last_progress)
        heartbeat = _silent_heartbeat(started_at, last_event_at, last_notice_at, now, active_site)
        if heartbeat and _emit_text(heartbeat, on_progress, last_progress):
            last_notice_at = now
        if cancel_event is not None and cancel_event.wait(0.35):
            raise MuseCancelledError("已手动停止生成")
        if cancel_event is None:
            time.sleep(0.35)
    raise MuseDirectError("等待 Meta Muse 回复超时")


def _active_cancel_event(agent_id: int | None) -> threading.Event | None:
    if agent_id is None:
        return None
    with _CANCEL_LOCK:
        return _CANCEL_EVENTS.get(agent_id)


def _send_rich_once(agent, params: dict, scope: dict, timeout: float, use_pool: bool,
                    on_progress: Callable[[str], None] | None = None) -> dict:
    """Send one message and return rich reply data from a warm/fresh Gateway."""
    cancel_evt = _active_cancel_event(getattr(agent, "id", None))
    with _session(agent, slot="chat", use_pool=use_pool) as gateway:
        history = gateway.call_json("chat.history", body={"limit": 1, **scope}, timeout=15)
        baseline = max((int(event.get("seq") or 0) for event in history.get("chat_events", [])), default=0)
        gateway._open("chat.stream", body=params)  # noqa: SLF001 - documented workflow
        return _await_rich(gateway, baseline, scope, timeout, on_progress, cancel_event=cancel_evt)


def send_message_rich(agent, text: str, session_id: str | None = None, timeout: float = 120.0,
                      on_progress: Callable[[str], None] | None = None) -> dict:
    """Send a chat message and return text, option widgets, files, card and seq."""
    params = {"items": [{"type": "text", "text": text}], "node_id": _node_id(), "capabilities": {}}
    scope = {"session_id": session_id} if session_id else {}
    if session_id:
        params["session_id"] = session_id
    aid = getattr(agent, "id", None)
    cancel_evt = _begin_cancel_event(aid)
    try:
        try:
            return _send_rich_once(agent, params, scope, timeout, use_pool=True, on_progress=on_progress)
        except MuseDirectError as err:
            if isinstance(err, (MuseAuthError, MuseCancelledError)):
                raise
            return _send_rich_once(agent, params, scope, timeout, use_pool=False, on_progress=on_progress)
    finally:
        _clear_cancel_event(aid, cancel_evt)


def download_vm_file(agent, ref, slot: str = "approval") -> bytes:
    """Download one VM file over the warm Noise tunnel without blocking active chat."""
    with _session(agent, slot=slot) as gateway:
        data = gateway.download_file(ref, timeout=60)
    return bytes(data)


def upload_file_to_vm(agent, local_path: str, remote_name: str) -> str | None:
    """Upload a local image/file into the Muse VM workspace via fs.write data_base64."""
    try:
        from pathlib import Path
        import base64
        data = Path(local_path).read_bytes()
        if len(data) > 10 * 1024 * 1024:
            return None
        clean_name = remote_name.lstrip("/")
        target_path = clean_name if clean_name.startswith("workspace/") else f"workspace/your_files/{clean_name}"
        body = {
            "path": target_path,
            "data_base64": base64.b64encode(data).decode("ascii"),
            "overwrite": True,
            "append": False,
            "create_parent": True,
        }
        with _session(agent, slot="approval") as gateway:
            result = gateway.call_json("fs.write", body=body, timeout=60)
        raw_out = str(result.get("path") or target_path) if isinstance(result, dict) else target_path
        return raw_out.lstrip("/")
    except Exception:  # noqa: BLE001 - uploads must never break the main reply
        return None


def cancel_chat(agent, session_id: str | None = None) -> dict:
    """Ask Meta Muse to abort the current generation without blocking on the chat lock."""
    body = {"session_id": session_id} if session_id else {}
    with _session(agent, slot="approval") as gateway:
        return gateway.call_json("chat.cancel", body=body, timeout=15) or {"ok": True}


def _require_workspace_name(filename: str) -> str:
    """Reject any persona file outside the fixed workspace whitelist."""
    if filename not in WORKSPACE_PERSONA_FILES:
        raise MuseDirectError(f"不允许访问工作区文件：{filename}")
    return filename


def read_workspace_file(agent, filename: str) -> str:
    """Read one whitelisted persona file from the Meta workspace."""
    name = _require_workspace_name(filename)
    with _session(agent, slot="approval") as gateway:
        raw = gateway.request("fs.raw", path_params={"*path": name}, timeout=15)
    return raw.decode("utf-8", errors="replace") if isinstance(raw, (bytes, bytearray)) else str(raw)


def write_workspace_file(agent, filename: str, content: str) -> dict:
    """Write one whitelisted persona file, enforcing the size limit."""
    name = _require_workspace_name(filename)
    if not isinstance(content, str):
        raise MuseDirectError("文件内容必须是字符串")
    if len(content) > MAX_WORKSPACE_FILE_CHARS:
        raise MuseDirectError("文件内容不能超过 50000 字符")
    with _session(agent, slot="approval") as gateway:
        result = gateway.call_json(
            "fs.write",
            body={"path": name, "text": content, "overwrite": True, "append": False, "create_parent": True},
            timeout=15,
        )
    return result if isinstance(result, dict) else {"ok": True}


def _normalize_vm_subdir(subdir: str | None) -> str:
    """Validate a relative VM subdirectory and return its normalized path."""
    raw = ("your_files" if subdir is None else subdir).strip().replace("\\", "/")
    if raw.startswith("/") or ".." in raw.split("/"):
        raise MuseDirectError("非法的虚拟机目录")
    parts = [part for part in raw.split("/") if part not in ("", ".")]
    if parts and parts[0] not in VM_SUBDIR_ROOTS:
        raise MuseDirectError("不允许访问该虚拟机目录")
    return "/".join(parts)


def _normalize_vm_path(path: str) -> str:
    """Validate a relative VM file path, rejecting traversal, null bytes and absolute paths."""
    raw = (path or "").strip().replace("\\", "/")
    if not raw or "\x00" in raw or raw.startswith("/") or ".." in raw.split("/"):
        raise MuseDirectError("非法的虚拟机文件路径")
    cleaned = "/".join(part for part in raw.split("/") if part not in ("", "."))
    if not cleaned:
        raise MuseDirectError("非法的虚拟机文件路径")
    return cleaned


def _normalize_vm_entry(item: dict, base: str) -> dict:
    """Normalize one fs.list row for the HTTP API (supports Meta's type/modifiedAt)."""
    path = str(item.get("path") or (f"{base}/{item.get('name')}" if base else item.get("name") or ""))
    name = str(item.get("name") or path.rsplit("/", 1)[-1])
    raw_type = str(item.get("type") or item.get("kind") or "").lower()
    is_dir = bool(item.get("is_dir") or raw_type in ("dir", "directory"))
    return {
        "path": path,
        "name": name,
        "size": int(item.get("size") or 0),
        "kind": "dir" if is_dir else (raw_type or "file"),
        "is_dir": is_dir,
        "modified_at": item.get("modified_at") or item.get("modifiedAt") or item.get("mtime"),
    }


def list_workspace_files(agent, subdir: str = "your_files") -> list[dict]:
    """List files in a whitelisted VM subdirectory through fs.list."""
    base = _normalize_vm_subdir(subdir)
    candidates = [base, "workspace/your_files"] if base == "your_files" else [base]
    result = None
    active_base = base
    with _session(agent, slot="approval") as gateway:
        for candidate in candidates:
            try:
                result = gateway.call_json("fs.list", body={"path": candidate}, timeout=15)
                active_base = candidate
                break
            except Exception as exc:  # noqa: BLE001 - fall back when subdir does not exist yet
                if "not_found" in str(exc) or "404" in str(exc):
                    continue
                raise
    rows = result
    if isinstance(result, dict):
        rows = result.get("entries") or result.get("files") or result.get("items")
        if not isinstance(rows, list) and isinstance(result.get("data"), dict):
            nested = result["data"]
            rows = nested.get("entries") or nested.get("files") or nested.get("items")
    if not isinstance(rows, list):
        return []
    entries = [_normalize_vm_entry(item, active_base) for item in rows if isinstance(item, dict)]
    return [entry for entry in entries if not entry["name"].startswith(".")]


def download_workspace_file(agent, path: str) -> bytes:
    """Download a validated VM file through the shared download entry point."""
    return download_vm_file(agent, _normalize_vm_path(path))


def delete_workspace_file(agent, path: str) -> dict:
    """Delete a validated ordinary VM artifact, never a persona or dotfile."""
    clean = _normalize_vm_path(path)
    parts = clean.split("/")
    if any(part.startswith(".") for part in parts):
        raise MuseDirectError("不允许删除系统文件")
    if any(part in WORKSPACE_PERSONA_FILES for part in parts) or clean in WORKSPACE_PERSONA_FILES:
        raise MuseDirectError("不允许删除灵魂文件")
    if len(parts) < 2 or parts[0] not in VM_SUBDIR_ROOTS:
        raise MuseDirectError("不允许删除该虚拟机文件")
    with _session(agent, slot="approval") as gateway:
        result = gateway.call_json("fs.delete", body={"path": clean, "recursive": False}, timeout=15)
    return result if isinstance(result, dict) else {"ok": True, "path": clean}


def upload_workspace_bytes(agent, filename: str, data: bytes, subdir: str = "your_files") -> dict:
    """Write one uploaded artifact into a validated VM directory via fs.write."""
    name = (filename or "").replace("\\", "/").split("/")[-1].strip()
    if not name or name.startswith(".") or ".." in name or "\x00" in name:
        raise MuseDirectError("非法的文件名")
    if name in WORKSPACE_PERSONA_FILES:
        raise MuseDirectError("请通过人格工作区编辑器修改灵魂文件")
    if len(data) > 10 * 1024 * 1024:
        raise MuseDirectError("文件不能超过 10MB")
    base = _normalize_vm_subdir(subdir) or "your_files"
    target = f"workspace/your_files/{name}" if base == "your_files" else f"{base}/{name}"
    import base64
    body = {
        "path": target,
        "data_base64": base64.b64encode(data).decode("ascii"),
        "overwrite": True,
        "append": False,
        "create_parent": True,
    }
    with _session(agent, slot="approval") as gateway:
        result = gateway.call_json("fs.write", body=body, timeout=60)
    path = str(result.get("path") or target) if isinstance(result, dict) else target
    return {"ok": True, "path": path.lstrip("/"), "name": name, "size": len(data)}


def _subscription_headers() -> dict[str, str]:
    """Mirror the browser fetch headers Next.js requires for a server action."""
    return {
        "Next-Action": MUSE_SUBSCRIPTION_ACTION_ID,
        "Content-Type": "text/plain;charset=UTF-8",
        "Accept": "text/x-component",
        "Origin": MUSE_WEB_ORIGIN,
        "Referer": f"{MUSE_WEB_ORIGIN}/",
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
        "Priority": "u=1, i",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "sec-ch-ua": '"HeadlessChrome";v="149", "Chromium";v="149", "Not)A;Brand";v="24"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
        "sec-ch-prefers-color-scheme": "light",
    }


def _parse_subscription_action(text: str) -> dict:
    """Extract the subscription object from a Next.js RSC action response."""
    for line in text.splitlines():
        if '"subscription"' not in line and '"success"' not in line:
            continue
        prefix, separator, payload = line.partition(":")
        if not separator or not prefix.strip().isdigit():
            continue
        try:
            data = json.loads(payload)
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        if data.get("success") and isinstance(data.get("subscription"), dict):
            return data["subscription"]
        if data.get("error"):
            raise MuseDirectError(str(data["error"]))
    raise MuseDirectError("Muse 额度响应格式异常")


def _normalized_cookie_pairs(cookies: str) -> dict[str, str]:
    """Turn a Cookie header into the mapping httpx expects."""
    return {k.strip(): v.strip() for k, v in (item.split("=", 1) for item in cookies.split(";") if "=" in item)}


def fetch_subscription(agent) -> dict:
    """Read one account's plan and allowance from Muse's usage server action."""
    if not getattr(agent, "muse_cookie_enc", None):
        raise MuseAuthError("该智能体尚未配置 Muse Cookie")
    try:
        cookies = normalize_cookies(decrypt_secret(agent.muse_cookie_enc))
    except ValueError as error:
        raise MuseAuthError("Muse Cookie 密文无法解密") from error
    pairs = _normalized_cookie_pairs(cookies)
    if not pairs:
        raise MuseAuthError("Muse Cookie 为空")
    proxy = getattr(agent, "muse_proxy_url", None) or _default_proxy() or settings.muse_default_proxy
    try:
        with _proxy_environment(proxy):
            response = httpx.post(
                f"{MUSE_WEB_ORIGIN}{MUSE_SUBSCRIPTION_PATH}",
                headers=_subscription_headers(), cookies=pairs,
                content=MUSE_SUBSCRIPTION_BODY, timeout=20.0, follow_redirects=True,
            )
    except MuseDirectError:
        raise
    except Exception as error:  # noqa: BLE001
        _translate(error)
    if response.status_code in (401, 403):
        raise MuseDirectError("Muse 额度接口拒绝访问，可能 Muse 页面版本已更新")
    if response.status_code >= 400:
        raise MuseDirectError(f"Muse 额度接口返回 HTTP {response.status_code}")
    return _parse_subscription_action(response.text)


MUSE_INVITE_PATH = "/api/hatch/invite"


def _invite_headers(cookies: str) -> dict[str, str]:
    """Mirror the browser request Muse uses to load or generate an invite code."""
    return {
        "Accept": "application/json",
        "Cookie": cookies,
        "Origin": MUSE_WEB_ORIGIN,
        "Referer": f"{MUSE_WEB_ORIGIN}/invite",
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    }


def _invite_agent_cookies(agent) -> str:
    """Decrypt and normalize the account cookie before calling Muse."""
    if not getattr(agent, "muse_cookie_enc", None):
        raise MuseAuthError("该智能体尚未配置 Muse Cookie")
    try:
        cookies = normalize_cookies(decrypt_secret(agent.muse_cookie_enc))
    except ValueError as error:
        raise MuseAuthError("Muse Cookie 密文无法解密") from error
    if not cookies:
        raise MuseAuthError("Muse Cookie 为空")
    return cookies


def _request_invite(agent, generate: bool) -> dict:
    """Call Muse's native invite endpoint and return its JSON object."""
    cookies = _invite_agent_cookies(agent)
    proxy = getattr(agent, "muse_proxy_url", None) or _default_proxy() or settings.muse_default_proxy
    method = "POST" if generate else "GET"
    try:
        with _proxy_environment(proxy):
            response = httpx.request(
                method,
                f"{MUSE_WEB_ORIGIN}{MUSE_INVITE_PATH}",
                headers=_invite_headers(cookies),
                timeout=20.0,
                follow_redirects=True,
            )
    except MuseDirectError:
        raise
    except Exception as error:  # noqa: BLE001
        _translate(error)
        raise AssertionError("unreachable") from error
    if response.status_code in (401, 403):
        raise MuseAuthError("Muse 登录已失效，请更新 Cookie")
    if response.status_code >= 400:
        raise MuseDirectError(f"Muse 邀请接口返回 HTTP {response.status_code}")
    try:
        payload = response.json()
    except ValueError as error:
        raise MuseDirectError("Muse 邀请接口返回格式异常") from error
    if not isinstance(payload, dict):
        raise MuseDirectError("Muse 邀请接口返回格式异常")
    return payload


def _invite_text(payload: dict, key: str) -> str | None:
    value = payload.get(key)
    return value if isinstance(value, str) else None


def _invite_integer(payload: dict, key: str) -> int | None:
    value = payload.get(key)
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _normalized_invite_reward(payload: dict) -> dict | None:
    reward = payload.get("reward")
    if not isinstance(reward, dict):
        return None
    title, body = _invite_text(reward, "title"), _invite_text(reward, "body")
    return {"title": title, "body": body} if title or body else None


def normalize_invite(payload: dict) -> dict:
    """Keep only the stable invite fields Muse Hub needs to render and copy."""
    max_uses = _invite_integer(payload, "max_uses")
    use_count = _invite_integer(payload, "use_count")
    remaining = _invite_integer(payload, "uses_remaining")
    if remaining is None and max_uses is not None and use_count is not None:
        remaining = max_uses - use_count
    return {
        "invite_state": _invite_text(payload, "invite_state"),
        "code": _invite_text(payload, "code"),
        "invite_link": _invite_text(payload, "invite_link"),
        "max_uses": max_uses,
        "use_count": use_count,
        "uses_remaining": remaining,
        "share_text": _invite_text(payload, "share_text"),
        "story_share_text": _invite_text(payload, "story_share_text"),
        "can_share_to_story": bool(payload.get("can_share_to_story")),
        "has_redeemed_invite_code": bool(payload.get("has_redeemed_invite_code")),
        "title": _invite_text(payload, "title"),
        "subtitle": _invite_text(payload, "subtitle"),
        "reward": _normalized_invite_reward(payload),
    }


def fetch_invite(agent, generate: bool = False) -> dict:
    """Read one account's native Muse invite, optionally generating the code."""
    return normalize_invite(_request_invite(agent, generate))



def probe_health(agent) -> dict:
    """Probe one agent's VM health endpoint and measure latency."""
    started = time.monotonic()
    try:
        with _session(agent, slot="approval") as gateway:
            raw = gateway.call_json("vm.health", body={}, timeout=10)
    except MuseAuthError:
        raise
    except Exception as exc:  # noqa: BLE001 - report per-agent failures
        return {"ok": False, "latency_ms": int((time.monotonic() - started) * 1000),
                "status": "error", "error": _friendly_error(exc)}
    result = raw if isinstance(raw, dict) else {"status": str(raw or "ok")}
    status = str(result.get("status") or "ok")
    return {"ok": status.lower() not in ("error", "down", "offline"),
            "latency_ms": int((time.monotonic() - started) * 1000),
            "status": status, "error": None}
