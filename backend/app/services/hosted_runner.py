"""Hosted agent runner: consume queued runs and call the wb2api chat endpoint."""

import asyncio
import json
import logging
from types import SimpleNamespace

import httpx
from sqlalchemy import or_, select, update

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.exceptions import ConflictError, ForbiddenError
from app.models import Agent, AgentRun, AgentRunStep, ChannelMember, Message, Task
from app.models.base import utcnow
from app.realtime.hub import manager
from app.schemas.bridge import AgentMessageIn, TaskCompleteIn
from app.services import bridge_service, channel_service, context_service, task_service

logger = logging.getLogger("muse.hosted_runner")


def _hosted_agents(db) -> list[Agent]:
    """Return hosted agents eligible for queued work."""
    statement = select(Agent).where(Agent.transport == "hosted", Agent.status.in_(("idle", "thinking")))
    return list(db.scalars(statement).all())


def _next_queued_run(db, agent_id: int) -> AgentRun | None:
    """Find a queued run that is a pending task or a plain chat mention."""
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
    """Add the hosted agent to the channel only when it is missing."""
    exists = db.scalar(
        select(ChannelMember.id).where(
            ChannelMember.channel_id == channel_id, ChannelMember.agent_id == agent_id
        )
    )
    if exists is None:
        db.add(ChannelMember(channel_id=channel_id, agent_id=agent_id, auto_reply=True))
        db.flush()


def _add_step(db, run_id: int, kind: str, detail: dict) -> None:
    """Append one ordered step to a run."""
    current = db.execute(
        select(AgentRunStep.step_no).where(AgentRunStep.run_id == run_id).order_by(AgentRunStep.step_no.desc())
    ).scalar()
    db.add(AgentRunStep(run_id=run_id, step_no=int(current or 0) + 1, kind=kind,
                        detail_json=json.dumps(detail, ensure_ascii=False, default=str)))


def _build_messages(agent: Agent, task: Task, context: dict) -> list[dict]:
    """Compose a compact chat prompt from the three-tier context."""
    system = agent.system_prompt or f"你是 Muse Hub 的智能体 @{agent.handle}，请用中文简洁回答问题。"
    context_text = json.dumps(context, ensure_ascii=False, default=str)
    user = f"任务：{task.title}\n要求：{task.instruction}\n\n频道上下文：{context_text}"
    return [{"role": "system", "content": system}, {"role": "user", "content": user[:20000]}]


def _reply_text(payload: dict) -> str:
    """Extract assistant text from an OpenAI-compatible response."""
    choices = payload.get("choices") or []
    if not choices:
        raise ValueError("wb2api response has no choices")
    content = (choices[0].get("message") or {}).get("content", "")
    if isinstance(content, list):
        return "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return str(content).strip()


async def _call_wb2api(agent: Agent, task: Task, context: dict) -> str:
    """Call the configured wb2api /chat/completions endpoint with a timeout."""
    url = settings.wb2api_base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if settings.wb2api_api_key:
        headers["Authorization"] = f"Bearer {settings.wb2api_api_key}"
    body = {"model": agent.model_id or "deepseek-chat", "messages": _build_messages(agent, task, context)}
    async with httpx.AsyncClient(timeout=settings.wb2api_timeout_seconds) as client:
        response = await client.post(url, json=body, headers=headers)
        response.raise_for_status()
        return _reply_text(response.json())


def _prepare_run(db, run: AgentRun, agent: Agent) -> tuple[Task, str, dict] | None:
    """Claim a task (when present), mark the run running and snapshot context."""
    trigger = db.get(Message, run.trigger_message_id)
    if run.task_id is None:
        task = SimpleNamespace(
            id=None,
            title="回复频道消息",
            instruction=trigger.content if trigger is not None else "",
        )
        lease_token = ""
    else:
        try:
            task, lease_token = task_service.claim_task(db, run.task_id, agent.id)
        except (ConflictError, ForbiddenError):
            db.rollback()
            task_service.cancel_run_after_claim_loss(db, run.id, agent.id)
            return None
    _ensure_member(db, run.channel_id, agent.id)
    db.execute(update(AgentRun).where(AgentRun.id == run.id, AgentRun.status == "queued").values(
        status="running", started_at=utcnow()))
    agent.status = "working"
    agent.current_task_id = task.id
    agent.current_step = "构建上下文"
    agent.progress = 5
    thread_id = trigger.thread_id if trigger is not None else None
    context = context_service.get_context(db, run.channel_id, thread_id)
    _add_step(db, run.id, "context", {"channel_id": run.channel_id, "tier1": len(context["tier1"]),
                                      "tier2": len(context["tier2"]), "tier3": len(context["tier3"])})
    db.commit()
    return task, lease_token, context


async def _broadcast_status(db, agent: Agent, task: Task, run: AgentRun) -> None:
    """Broadcast task and agent status after a runner transition."""
    if task.id is not None:
        await manager.broadcast(run.channel_id, "task.updated", task_service.task_to_dict(task))
    await manager.broadcast(run.channel_id, "agent.status", {
        "agent_id": agent.id, "handle": agent.handle, "status": agent.status,
        "current_task_id": agent.current_task_id, "current_step": agent.current_step,
        "progress": agent.progress,
    })
    await manager.broadcast(run.channel_id, "agent.run", task_service.run_to_dict(run))


async def _finish_success(db, run: AgentRun, agent: Agent, task: Task, lease_token: str, reply: str) -> None:
    """Post the agent reply and close the task, when the run has one."""
    if task.id is not None:
        task.progress = 80
        task.current_step = "正在发布回复"
    agent.progress = 80
    agent.current_step = "正在发布回复"
    _add_step(db, run.id, "progress", {"progress": 80, "current_step": "正在发布回复"})
    db.commit()
    message, result = bridge_service.post_message(
        db, agent, run.channel_id, AgentMessageIn(content=reply, task_id=task.id)
    )
    await bridge_service.broadcast_message_result(db, message, result)
    completed = None
    if task.id is not None:
        payload = TaskCompleteIn(lease_token=lease_token, status="done", result_summary=reply[:2000])
        completed = bridge_service.complete_task(db, task.id, agent, payload)
    else:
        agent.status = "idle"
        agent.current_task_id = None
        agent.current_step = "回复完成"
        agent.progress = 100
    _add_step(db, run.id, "message", {"message_id": message.id})
    db.commit()
    await _broadcast_status(db, agent, task, run)
    return completed


async def process_run(run_id: int, agent_id: int) -> None:
    """Process one queued hosted run end to end."""
    with SessionLocal() as db:
        run = db.get(AgentRun, run_id)
        agent = db.get(Agent, agent_id)
        if run is None or agent is None or run.status != "queued":
            return
        try:
            prepared = _prepare_run(db, run, agent)
            if prepared is None:
                return
            task, lease_token, context = prepared
            reply = await _call_wb2api(agent, task, context)
            await _finish_success(db, run, agent, task, lease_token, reply)
        except Exception as error:
            db.rollback()
            logger.exception("hosted run %s failed: %s", run_id, error)
            await _fail_run(db, run_id, agent_id, str(error))


async def _fail_run(db, run_id: int, agent_id: int, detail: str) -> None:
    """Mark a failed hosted run and its task failed when possible."""
    run = db.get(AgentRun, run_id)
    agent = db.get(Agent, agent_id)
    if run is None or agent is None:
        return
    if run.task_id:
        try:
            task = task_service.get_task(db, run.task_id)
            if task.status == "running":
                task_service.cas_task_transition(
                    db,
                    task.id,
                    "running",
                    "failed",
                    error_detail=detail[:2000],
                    lease_token=None,
                    lease_expires_at=None,
                )
        except Exception:
            pass
    db.execute(update(AgentRun).where(AgentRun.id == run.id).values(status="failed", finished_at=utcnow(),
                                                                    error_detail=detail[:2000]))
    agent.status = "idle"
    agent.current_task_id = None
    agent.current_step = "执行失败"
    db.commit()
    if run.task_id:
        task = db.get(Task, run.task_id)
        if task is not None:
            await manager.broadcast(task.channel_id, "task.updated", task_service.task_to_dict(task))
    await manager.broadcast(run.channel_id, "agent.run", task_service.run_to_dict(run))


async def run_once(limit_per_agent: int = 3) -> int:
    """Process up to limit queued runs for every hosted agent."""
    processed = 0
    with SessionLocal() as db:
        agents = _hosted_agents(db)
    for agent in agents:
        for _ in range(limit_per_agent):
            with SessionLocal() as db:
                run = _next_queued_run(db, agent.id)
            if run is None:
                break
            await process_run(run.id, agent.id)
            processed += 1
    return processed


async def hosted_runner_loop(interval_seconds: float = 2.0) -> None:
    """Background loop that continuously drains hosted work."""
    while True:
        try:
            await run_once()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.exception("hosted runner loop error: %s", error)
        await asyncio.sleep(interval_seconds)
