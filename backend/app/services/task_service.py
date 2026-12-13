"""Task board business logic: task cards, CAS transitions and lease expiry."""

import asyncio
import json
import logging
import secrets
from datetime import timedelta
from typing import Iterable

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.models import (
    Agent, AgentRun, AgentRunStep, Channel, ChannelMember, Message, Task, TaskEvent, User,
)
from app.models.base import utcnow
from app.schemas.task import TaskCreate, TaskUpdate
from app.services import agent_service, channel_service

logger = logging.getLogger("muse.tasks")
LEASE_SECONDS = 120
TERMINAL_STATUSES = ("done", "failed", "cancelled")
ALLOWED_TRANSITIONS = {
    "pending": ("running", "cancelled", "failed"),
    "running": ("waiting_human", "done", "failed", "cancelled"),
    "waiting_human": ("running", "cancelled", "failed"),
    "done": (),
    "failed": (),
    "cancelled": (),
}


def _load_json(raw: str) -> object:
    """Decode a JSON text column defensively."""
    try:
        return json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}


def run_to_dict(run: AgentRun, steps: list[AgentRunStep] | None = None) -> dict:
    """Serialize an agent run and optional ordered steps."""
    return {
        "id": run.id,
        "channel_id": run.channel_id,
        "trigger_message_id": run.trigger_message_id,
        "task_id": run.task_id,
        "agent_id": run.agent_id,
        "trigger_type": run.trigger_type,
        "status": run.status,
        "hop_count": run.hop_count,
        "error_detail": run.error_detail,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "created_at": run.created_at,
        "steps": [
            {
                "id": step.id,
                "run_id": step.run_id,
                "step_no": step.step_no,
                "kind": step.kind,
                "detail": _load_json(step.detail_json),
                "created_at": step.created_at,
            }
            for step in (steps or [])
        ],
    }


def event_to_dict(event: TaskEvent) -> dict:
    """Serialize one append-only task event."""
    detail = _load_json(event.detail_json)
    return {
        "id": event.id,
        "task_id": event.task_id,
        "event_type": event.event_type,
        "actor": event.actor,
        "detail": detail if isinstance(detail, dict) else {},
        "created_at": event.created_at,
    }


def task_to_dict(
    task: Task, runs: list[AgentRun] | None = None, events: list[TaskEvent] | None = None
) -> dict:
    """Serialize a task with optional run and event timelines."""
    return {
        "id": task.id,
        "channel_id": task.channel_id,
        "parent_task_id": task.parent_task_id,
        "title": task.title,
        "instruction": task.instruction,
        "expected_output": task.expected_output,
        "acceptance_criteria": task.acceptance_criteria,
        "required_tags": task.required_tags,
        "assignee_agent_id": task.assignee_agent_id,
        "status": task.status,
        "priority": task.priority,
        "progress": task.progress,
        "current_step": task.current_step,
        "result_summary": task.result_summary,
        "error_detail": task.error_detail,
        "lease_expires_at": task.lease_expires_at,
        "created_by": task.created_by,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
        "agent_runs": [run_to_dict(run) for run in (runs or [])],
        "events": [event_to_dict(event) for event in (events or [])],
    }


def get_task(db: Session, task_id: int) -> Task:
    """Fetch a task or raise a 404 business error."""
    task = db.get(Task, task_id)
    if task is None:
        raise NotFoundError(f"任务 {task_id} 不存在")
    return task


def get_task_detail(db: Session, task_id: int) -> dict:
    """Load a task with all runs and their ordered steps."""
    task = get_task(db, task_id)
    runs = list(db.scalars(select(AgentRun).where(AgentRun.task_id == task_id).order_by(AgentRun.id.asc())).all())
    run_ids = [run.id for run in runs]
    steps = list(
        db.scalars(
            select(AgentRunStep)
            .where(AgentRunStep.run_id.in_(run_ids))
            .order_by(AgentRunStep.run_id.asc(), AgentRunStep.step_no.asc())
        ).all()
    ) if run_ids else []
    grouped: dict[int, list[AgentRunStep]] = {}
    for step in steps:
        grouped.setdefault(step.run_id, []).append(step)
    events = list(
        db.scalars(select(TaskEvent).where(TaskEvent.task_id == task_id).order_by(TaskEvent.id.asc())).all()
    )
    return task_to_dict(task, runs, events) | {
        "agent_runs": [run_to_dict(run, grouped.get(run.id)) for run in runs]
    }


def _record_event(
    db: Session, task_id: int, event_type: str, actor: str = "system",
    detail: dict | None = None,
) -> None:
    """Append one immutable task lifecycle event."""
    db.add(TaskEvent(
        task_id=task_id,
        event_type=event_type,
        actor=actor,
        detail_json=json.dumps(detail or {}, ensure_ascii=False),
    ))


def _ensure_member(db: Session, channel: Channel, agent: Agent) -> None:
    """Ensure the assignee belongs to the task channel."""
    if channel.channel_type == "dm" and channel.dm_agent_id != agent.id:
        raise ConflictError("私聊任务只能指派给该私聊的目标智能体")
    existing = db.scalar(
        select(ChannelMember.id).where(
            ChannelMember.channel_id == channel.id, ChannelMember.agent_id == agent.id
        )
    )
    if existing is None:
        db.add(ChannelMember(channel_id=channel.id, agent_id=agent.id, auto_reply=True))


def _find_idempotent_task(db: Session, payload: TaskCreate, creator: User) -> Task | None:
    """Return an existing task for the same creator/channel idempotency key."""
    if not payload.idempotency_key:
        return None
    return db.scalar(
        select(Task).where(
            Task.channel_id == payload.channel_id,
            Task.created_by == creator.username,
            Task.idempotency_key == payload.idempotency_key,
        )
    )


def _publish_task_card(
    db: Session, channel: Channel, task: Task, creator: User, assignee: Agent | None
) -> Message:
    """Persist the task_card message that anchors a task in its channel."""
    mentions = [assignee.handle] if assignee else []
    card = Message(
        channel_id=channel.id,
        sender_type="human",
        sender_id=creator.id,
        sender_name=creator.username,
        msg_type="task_card",
        content=f"📋 任务 #{task.id}：{task.title}\n{task.instruction}",
        mentions_json=json.dumps(mentions, ensure_ascii=False),
        task_id=task.id,
        hop_count=0,
    )
    db.add(card)
    db.flush()
    return card


def _task_card(db: Session, task: Task) -> Message | None:
    """Return the canonical task card used as the run trigger."""
    return db.scalar(
        select(Message)
        .where(Message.task_id == task.id, Message.msg_type == "task_card")
        .order_by(Message.id.asc())
    )


def create_task(
    db: Session, payload: TaskCreate, creator: User
) -> tuple[Task, Message, list[AgentRun], bool]:
    """Create a task once per idempotency key, publish its card and queue work."""
    existing = _find_idempotent_task(db, payload, creator)
    if existing is not None:
        card = _task_card(db, existing)
        if card is None:
            raise ConflictError("幂等任务缺少 task_card，无法恢复")
        runs = list(db.scalars(select(AgentRun).where(AgentRun.task_id == existing.id)).all())
        return existing, card, runs, False
    channel = channel_service.get_channel(db, payload.channel_id)
    assignee = agent_service.get_agent(db, payload.assignee_agent_id) if payload.assignee_agent_id else None
    if assignee is not None:
        _ensure_member(db, channel, assignee)
    task = Task(
        channel_id=payload.channel_id,
        title=payload.title,
        instruction=payload.instruction,
        expected_output=payload.expected_output,
        acceptance_criteria_json=json.dumps(payload.acceptance_criteria, ensure_ascii=False),
        idempotency_key=payload.idempotency_key,
        required_tags_json=json.dumps(payload.required_tags, ensure_ascii=False),
        assignee_agent_id=assignee.id if assignee else None,
        priority=payload.priority,
        created_by=creator.username,
    )
    db.add(task)
    db.flush()
    _record_event(db, task.id, "created", creator.username, {
        "assignee_agent_id": task.assignee_agent_id,
        "required_tags": payload.required_tags,
    })
    card = _publish_task_card(db, channel, task, creator, assignee)
    runs = _queue_assignee(db, channel, task, card, assignee) if assignee else _queue_pool(db, channel, task, card)
    db.commit()
    db.refresh(task)
    db.refresh(card)
    for run in runs:
        db.refresh(run)
    return task, card, runs, True

def _queue_assignee(
    db: Session, channel: Channel, task: Task, card: Message, assignee: Agent | None
) -> list[AgentRun]:
    """Create the queued run for a task assignee."""
    if assignee is None:
        return []
    run = AgentRun(
        channel_id=channel.id,
        trigger_message_id=card.id,
        task_id=task.id,
        agent_id=assignee.id,
        trigger_type="task",
        status="queued",
        hop_count=0,
    )
    db.add(run)
    db.flush()
    return [run]


def _pool_agents(db: Session, channel: Channel) -> list[Agent]:
    """Return auto-reply members that can be woken for a pool task."""
    statement = (
        select(Agent)
        .join(ChannelMember, ChannelMember.agent_id == Agent.id)
        .where(
            ChannelMember.channel_id == channel.id,
            ChannelMember.auto_reply.is_(True),
            Agent.status.not_in(("pending_handshake", "offline")),
        )
        .order_by(ChannelMember.id.asc())
    )
    return list(db.scalars(statement).all())


def _queue_pool(db: Session, channel: Channel, task: Task, card: Message) -> list[AgentRun]:
    """Queue one claim run per eligible member so a pool task wakes its workers."""
    runs: list[AgentRun] = []
    for agent in _pool_agents(db, channel):
        run = AgentRun(
            channel_id=channel.id,
            trigger_message_id=card.id,
            task_id=task.id,
            agent_id=agent.id,
            trigger_type="task",
            status="queued",
            hop_count=0,
        )
        db.add(run)
        runs.append(run)
    if runs:
        db.flush()
    return runs


def list_tasks(
    db: Session,
    page: int,
    page_size: int,
    channel_id: int | None = None,
    status: str | None = None,
    assignee_agent_id: int | None = None,
) -> tuple[list[Task], int]:
    """Return one page of tasks with board filters."""
    conditions = []
    if channel_id is not None:
        conditions.append(Task.channel_id == channel_id)
    if status:
        conditions.append(Task.status == status)
    if assignee_agent_id is not None:
        conditions.append(Task.assignee_agent_id == assignee_agent_id)
    statement = select(Task)
    count_statement = select(func.count()).select_from(Task)
    if conditions:
        statement = statement.where(*conditions)
        count_statement = count_statement.where(*conditions)
    statement = statement.order_by(Task.id.desc()).offset((page - 1) * page_size).limit(page_size)
    return list(db.scalars(statement).all()), int(db.scalar(count_statement) or 0)


def _set_assignee(db: Session, task: Task, channel: Channel, agent_id: int | None) -> Agent | None:
    """Validate and assign a task to an agent, or clear the assignee."""
    if agent_id is None:
        task.assignee_agent_id = None
        return None
    agent = agent_service.get_agent(db, agent_id)
    _ensure_member(db, channel, agent)
    task.assignee_agent_id = agent.id
    return agent


def _apply_task_fields(task: Task, data: dict) -> None:
    """Apply direct mutable fields without allowing null required values."""
    for field in ("title", "instruction", "priority", "expected_output"):
        if field in data and data[field] is not None:
            setattr(task, field, data[field])
    if data.get("acceptance_criteria") is not None:
        task.acceptance_criteria_json = json.dumps(data["acceptance_criteria"], ensure_ascii=False)


def update_task(
    db: Session, task_id: int, payload: TaskUpdate, actor: str = "admin"
) -> Task:
    """Patch a task; status changes go through a CAS update and legal transition check."""
    task = get_task(db, task_id)
    channel = channel_service.get_channel(db, task.channel_id)
    data = payload.model_dump(exclude_unset=True)
    target = data.pop("status", None)
    assignee_set = "assignee_agent_id" in data
    assignee_id = data.pop("assignee_agent_id", None)
    previous_assignee = task.assignee_agent_id
    _apply_task_fields(task, data)
    assignee = _set_assignee(db, task, channel, assignee_id) if assignee_set else None
    if assignee_set and previous_assignee != task.assignee_agent_id:
        _record_event(db, task.id, "assigned", actor, {
            "from": previous_assignee, "to": task.assignee_agent_id,
        })
    if assignee_set and target not in TERMINAL_STATUSES:
        _reassign_task(db, task, channel, previous_assignee, assignee)
    if target is None or target == task.status:
        db.commit()
        db.refresh(task)
        return task
    if target not in ALLOWED_TRANSITIONS.get(task.status, ()):
        raise ConflictError(f"非法任务状态跃迁：{task.status} -> {target}")
    extra = {"updated_at": utcnow()}
    if assignee_set:
        extra["assignee_agent_id"] = assignee_id
    if target in TERMINAL_STATUSES:
        extra["lease_token"] = None
        extra["lease_expires_at"] = None
    cas_task_transition(
        db, task_id, task.status, target, actor=actor,
        event_detail={"reason": "patch"}, **extra,
    )
    if target in TERMINAL_STATUSES:
        _cancel_task_runs(db, task_id)
    return get_task(db, task_id)


def _cancel_queued_task_runs(
    db: Session, task_id: int, reason: str, commit: bool = True, exclude_agent_id: int | None = None
) -> int:
    """Cancel queued runs with a task and status guard."""
    conditions = [AgentRun.task_id == task_id, AgentRun.status == "queued"]
    if exclude_agent_id is not None:
        conditions.append(AgentRun.agent_id != exclude_agent_id)
    result = db.execute(
        update(AgentRun)
        .where(*conditions)
        .values(status="cancelled", finished_at=utcnow(), error_detail=reason)
    )
    if commit:
        db.commit()
    return int(result.rowcount or 0)


def _cancel_task_runs(db: Session, task_id: int) -> int:
    """Cancel queued runs belonging to a cancelled task."""
    return _cancel_queued_task_runs(db, task_id, "task_cancelled")


def cancel_run_after_claim_loss(db: Session, run_id: int, agent_id: int) -> AgentRun | None:
    """Cancel a queued or running run whose agent lost a task claim race."""
    result = db.execute(
        update(AgentRun)
        .where(
            AgentRun.id == run_id,
            AgentRun.agent_id == agent_id,
            AgentRun.status.in_(("queued", "running")),
        )
        .values(status="cancelled", finished_at=utcnow(), error_detail="task_claimed_by_other")
    )
    if result.rowcount == 0:
        db.rollback()
        return None
    db.commit()
    return db.get(AgentRun, run_id)


def _reassign_task(
    db: Session, task: Task, channel: Channel, previous_id: int | None, assignee: Agent | None
) -> None:
    """Replace queued work when the task assignee changes."""
    if previous_id == task.assignee_agent_id:
        return
    _cancel_queued_task_runs(db, task.id, "task_reassigned", commit=False)
    _queue_task_run(db, task, channel, assignee)


def _queue_task_run(db: Session, task: Task, channel: Channel, assignee: Agent | None) -> None:
    """Queue the assignee once, reusing a previously cancelled run."""
    if assignee is None or task.status in TERMINAL_STATUSES:
        return
    card = db.scalar(
        select(Message).where(Message.task_id == task.id, Message.msg_type == "task_card").order_by(Message.id.asc())
    )
    if card is None:
        return
    existing = db.scalar(
        select(AgentRun).where(AgentRun.trigger_message_id == card.id, AgentRun.agent_id == assignee.id)
    )
    if existing is None:
        _queue_assignee(db, channel, task, card, assignee)
    elif existing.status == "cancelled":
        db.execute(
            update(AgentRun)
            .where(AgentRun.id == existing.id, AgentRun.status == "cancelled")
            .values(status="queued", error_detail=None, finished_at=None)
        )


def cas_task_transition(
    db: Session, task_id: int, from_status: str | Iterable[str], to_status: str, *,
    commit: bool = True, actor: str = "system", event_type: str = "status_changed",
    event_detail: dict | None = None, **values: object
) -> Task:
    """Atomically update task status; zero rows means 404 or a 409 conflict."""
    statuses = (from_status,) if isinstance(from_status, str) else tuple(from_status)
    values["status"] = to_status
    values.setdefault("updated_at", utcnow())
    result = db.execute(
        update(Task).where(Task.id == task_id, Task.status.in_(statuses)).values(**values)
    )
    if result.rowcount == 0:
        db.rollback()
        task = db.get(Task, task_id)
        if task is None:
            raise NotFoundError(f"任务 {task_id} 不存在")
        raise ConflictError(f"任务状态并发冲突：当前 {task.status}，期望 {','.join(statuses)}")
    _record_event(db, task_id, event_type, actor, {
        "from": list(statuses), "to": to_status, **(event_detail or {}),
    })
    if commit:
        db.commit()
    else:
        db.flush()
    return get_task(db, task_id)


def claim_task(db: Session, task_id: int, agent_id: int, lease_seconds: int = LEASE_SECONDS) -> tuple[Task, str]:
    """Claim a pending task with a TTL lease using a status-guarded update."""
    task = get_task(db, task_id)
    if task.assignee_agent_id is not None and task.assignee_agent_id != agent_id:
        raise ForbiddenError("该任务已指派给其他智能体")
    token = secrets.token_urlsafe(24)
    expiry = utcnow() + timedelta(seconds=lease_seconds)
    result = db.execute(
        update(Task)
        .where(
            Task.id == task_id,
            Task.status == "pending",
            or_(Task.assignee_agent_id.is_(None), Task.assignee_agent_id == agent_id),
        )
        .values(
            status="running",
            assignee_agent_id=agent_id,
            lease_token=token,
            lease_expires_at=expiry,
            updated_at=utcnow(),
        )
    )
    if result.rowcount == 0:
        db.rollback()
        current = get_task(db, task_id)
        raise ConflictError(f"任务已被领取或状态不可领取：{current.status}")
    _cancel_queued_task_runs(
        db, task_id, "task_claimed_by_other", commit=False, exclude_agent_id=agent_id
    )
    _record_event(db, task_id, "claimed", f"agent:{agent_id}", {"lease_seconds": lease_seconds})
    db.commit()
    return get_task(db, task_id), token


def renew_lease(db: Session, task_id: int, lease_token: str, lease_seconds: int = LEASE_SECONDS) -> Task:
    """Renew a running task lease; a stale token or status is a 409."""
    result = db.execute(
        update(Task)
        .where(Task.id == task_id, Task.status == "running", Task.lease_token == lease_token)
        .values(lease_expires_at=utcnow() + timedelta(seconds=lease_seconds), updated_at=utcnow())
    )
    if result.rowcount == 0:
        db.rollback()
        task = get_task(db, task_id)
        raise ConflictError(f"租约续约失败：任务状态 {task.status} 或 lease_token 无效")
    db.commit()
    return get_task(db, task_id)


def expire_stale_leases(db: Session) -> int:
    """Mark running tasks whose lease expired as failed(lease_expired)."""
    now = utcnow()
    task_ids = list(
        db.scalars(
            select(Task.id).where(
                Task.status == "running",
                Task.lease_expires_at.is_not(None),
                Task.lease_expires_at < now,
            )
        ).all()
    )
    expired = 0
    for task_id in task_ids:
        result = db.execute(
            update(Task)
            .where(Task.id == task_id, Task.status == "running", Task.lease_expires_at < now)
            .values(
                status="failed",
                error_detail="lease_expired",
                lease_token=None,
                lease_expires_at=None,
                updated_at=utcnow(),
            )
        )
        if result.rowcount:
            _record_event(db, task_id, "status_changed", "system", {
                "from": ["running"], "to": "failed", "reason": "lease_expired",
            })
        expired += int(result.rowcount or 0)
    db.commit()
    return expired


async def lease_reaper_loop(interval_seconds: int = 30) -> None:
    """Background coroutine that periodically expires stale task leases."""
    while True:
        try:
            with SessionLocal() as db:
                expired = expire_stale_leases(db)
                if expired:
                    logger.info("expired %s stale task leases", expired)
        except Exception:
            logger.exception("lease reaper failed")
        await asyncio.sleep(interval_seconds)


sweep_expired_leases = expire_stale_leases
