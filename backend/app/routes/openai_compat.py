"""OpenAI-compatible facade over direct Muse members."""

import asyncio
import json
import secrets
import threading
import time
import uuid
from types import SimpleNamespace
from typing import Any, AsyncIterator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.exceptions import AppError, NotFoundError, UnauthorizedError
from app.models import Agent
from app.routes.deps import bearer_scheme
from app.services import muse_direct_client, notification_service

router = APIRouter(prefix="/v1", tags=["openai-compat"])
_POOL_LOCK = threading.Lock()
_POOL_INDEX = 0
_POOL_FAILURES: dict[int, float] = {}
_POOL_FAILURE_COOLDOWN = 30.0


class ChatMessage(BaseModel):
    """One inbound chat message; unknown OpenAI fields are ignored."""

    model_config = ConfigDict(extra="allow")

    role: str = Field(default="user", max_length=32)
    content: str | list[dict[str, Any]] = ""


class ChatCompletionRequest(BaseModel):
    """Minimal OpenAI chat-completions request."""

    model_config = ConfigDict(extra="allow")

    model: str = Field(default="muse-pool", max_length=128)
    messages: list[ChatMessage] = Field(min_length=1, max_length=200)
    stream: bool = False


def _configured_key(db: Session) -> str:
    """Read the encrypted-at-rest OpenAI key through the settings service."""
    try:
        return str(notification_service.get_settings(db).get("openai_api_key") or "")
    except Exception:  # noqa: BLE001 - treat unreadable settings as unconfigured
        return ""


def _require_key(db: Session, credentials: HTTPAuthorizationCredentials | None) -> None:
    """Enforce the separate sk-muse bearer key and 503 when unconfigured."""
    key = _configured_key(db)
    if not key:
        raise AppError("OpenAI 兼容接口尚未配置 API Key", status_code=503)
    token = credentials.credentials if credentials else ""
    if not token or not secrets.compare_digest(token, key):
        raise UnauthorizedError("API Key 无效")


def _online_query():
    """Build the query for logged-in, non-offline direct Muse members."""
    return select(Agent).where(
        Agent.transport == "muse_direct",
        Agent.muse_cookie_enc.is_not(None),
        ~Agent.status.in_(("offline", "auth_expired")),
    )


def _next_pool_agent(agents: list[Agent]) -> Agent:
    """Round-robin over the current pool in process memory."""
    global _POOL_INDEX
    with _POOL_LOCK:
        agent = agents[_POOL_INDEX % len(agents)]
        _POOL_INDEX += 1
    return agent


def _pool_candidates(db: Session) -> list[Agent]:
    """Return healthy pool members starting at the round-robin cursor."""
    agents = list(db.scalars(_online_query().order_by(Agent.id.asc())).all())
    if not agents:
        raise AppError("当前没有可用的 Muse 成员", status_code=503)
    now = time.time()
    healthy = [agent for agent in agents
               if now - _POOL_FAILURES.get(agent.id, 0.0) >= _POOL_FAILURE_COOLDOWN]
    if not healthy:
        _POOL_FAILURES.clear()
        healthy = agents
    first = _next_pool_agent(healthy)
    start = healthy.index(first)
    return healthy[start:] + healthy[:start]


def _mark_pool_failure(db: Session, agent: Agent, exc: AppError) -> None:
    """Persist auth failures and cool down transient pool members."""
    detail = str(getattr(exc, "detail", ""))
    if getattr(exc, "status_code", None) == 503 and ("Cookie" in detail or "登录" in detail):
        stored = db.get(Agent, agent.id)
        if stored is not None:
            stored.status = "auth_expired"
            db.commit()
        return
    _POOL_FAILURES[agent.id] = time.time()


async def _reply_pool(db: Session, candidates: list[Agent], prompt: str) -> str:
    """Try each online member once and return the first usable reply."""
    last_error: AppError | None = None
    for agent in candidates:
        try:
            text = await _reply_text(agent, prompt)
            _POOL_FAILURES.pop(agent.id, None)
            return text
        except AppError as exc:
            last_error = exc
            _mark_pool_failure(db, agent, exc)
    raise last_error or AppError("当前没有可用的 Muse 成员", status_code=503)


async def _reply_for_model(db: Session, model: str, prompt: str) -> str:
    """Route one request to the pool with failover or to one explicit member."""
    requested = (model or "muse-pool").strip()
    if requested == "muse-pool":
        return await _reply_pool(db, _pool_candidates(db), prompt)
    return await _reply_text(_select_agent(db, requested), prompt)


def _select_agent(db: Session, model: str) -> Agent:
    """Resolve muse:<handle> directly or rotate through the muse-pool."""
    requested = (model or "muse-pool").strip()
    if requested == "muse-pool":
        agents = list(db.scalars(_online_query().order_by(Agent.id.asc())).all())
        if not agents:
            raise AppError("当前没有可用的 Muse 成员", status_code=503)
        return _next_pool_agent(agents)
    if not requested.startswith("muse:") or len(requested) <= 5:
        raise AppError("不支持的模型，请使用 muse-pool 或 muse:<handle>")
    handle = requested[5:].strip()
    agent = db.scalar(select(Agent).where(Agent.handle == handle, Agent.transport == "muse_direct"))
    if agent is None or not agent.muse_cookie_enc:
        raise NotFoundError("模型不存在或尚未登录")
    return agent


def _content_text(content: Any) -> str:
    """Flatten string or OpenAI multi-part content into plain text."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [item.get("text", "") for item in content if isinstance(item, dict)]
        return "\n".join(str(part) for part in parts if part)
    return str(content or "")


def _build_prompt(messages: list[ChatMessage]) -> str:
    """Assemble a concise plain-text prompt from recent conversation turns."""
    labels = {"system": "系统", "user": "用户", "assistant": "助手"}
    lines: list[str] = []
    for message in messages[-12:]:
        text = _content_text(message.content).strip()
        if text:
            lines.append(f"{labels.get(message.role, message.role)}：{text[:2000]}")
    prompt = "\n".join(lines)[:6000]
    if not prompt:
        raise AppError("messages 不能为空")
    return prompt + "\n\n请直接回复最后一条用户消息。"

def _usage(prompt: str, text: str) -> dict:
    """Return a deterministic token estimate for clients that require usage."""
    prompt_tokens = max(1, len(prompt) // 4)
    completion_tokens = max(1, len(text) // 4)
    return {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens}


def _completion_payload(model: str, text: str, prompt: str) -> dict:
    """Build a standard non-streaming chat.completion object."""
    return {
        "id": "chatcmpl-" + uuid.uuid4().hex,
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                     "finish_reason": "stop"}],
        "usage": _usage(prompt, text),
    }


def _chunk(completion_id: str, created: int, model: str, delta: dict, finish: str | None = None) -> dict:
    """Build one chat.completion.chunk object."""
    return {"id": completion_id, "object": "chat.completion.chunk", "created": created,
            "model": model, "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}


def _sse(payload: dict) -> str:
    """Serialize one SSE data frame."""
    return "data: " + json.dumps(payload, ensure_ascii=False) + "\n\n"


async def _stream_text(model: str, text: str) -> AsyncIterator[str]:
    """Yield an OpenAI-compatible SSE stream for a finished reply."""
    completion_id = "chatcmpl-" + uuid.uuid4().hex
    created = int(time.time())
    yield _sse(_chunk(completion_id, created, model, {"role": "assistant", "content": ""}))
    yield _sse(_chunk(completion_id, created, model, {"content": text}))
    yield _sse(_chunk(completion_id, created, model, {}, "stop"))
    yield "data: [DONE]\n\n"


def _model_row(model_id: str, created: int) -> dict:
    """Build one OpenAI model object."""
    return {"id": model_id, "object": "model", "created": created, "owned_by": "muse"}


@router.get("/models")
def list_models(
    db: Session = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    """List muse-pool plus every currently available direct Muse member."""
    _require_key(db, credentials)
    created = int(time.time())
    agents = db.scalars(_online_query().order_by(Agent.id.asc())).all()
    rows = [_model_row("muse-pool", created)]
    rows.extend(_model_row(f"muse:{agent.handle}", created) for agent in agents)
    return {"object": "list", "data": rows}


async def _reply_text(agent: Agent, prompt: str) -> str:
    """Call the direct client off the event loop with a detached agent snapshot."""
    snapshot = SimpleNamespace(
        id=agent.id, handle=agent.handle, muse_cookie_enc=agent.muse_cookie_enc,
        muse_proxy_url=agent.muse_proxy_url, muse_session_id=agent.muse_session_id,
    )
    try:
        reply = await asyncio.to_thread(
            muse_direct_client.send_message_rich, snapshot, prompt, snapshot.muse_session_id
        )
    except muse_direct_client.MuseAuthError as exc:
        raise AppError("Muse 登录凭据已失效，请重新云端登录", status_code=503) from exc
    except muse_direct_client.MuseDirectError as exc:
        from app.services import error_text

        raise AppError(error_text._friendly_error(exc), status_code=502) from exc
    text = str((reply or {}).get("text") or "").strip()
    if not text:
        raise AppError("Muse 未返回内容", status_code=502)
    return text


@router.post("/chat/completions")
async def chat_completions(
    payload: ChatCompletionRequest,
    db: Session = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> Any:
    """Route an OpenAI chat request to one Muse member or the pool."""
    _require_key(db, credentials)
    prompt = _build_prompt(payload.messages)
    text = await _reply_for_model(db, payload.model, prompt)
    if payload.stream:
        return StreamingResponse(
            _stream_text(payload.model, text), media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    return _completion_payload(payload.model, text, prompt)
