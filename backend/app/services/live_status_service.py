"""Read-only snapshot of currently active channel runs."""

import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Agent, AgentRun, AgentRunStep
from app.models.base import utcnow
from app.services import channel_service

ACTIVE_STATUSES = ("queued", "running", "waiting_approval")
STALLED_SECONDS = 35.0
RECENT_STEP_LIMIT = 8


def _decode(raw: str | None) -> dict:
    """Parse a step detail blob defensively."""
    try:
        value = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _as_aware(value: datetime | None) -> datetime | None:
    """Normalize naive SQLite timestamps to UTC."""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _iso(value: datetime | None) -> str | None:
    """Serialize a timestamp without leaking timezone assumptions."""
    aware = _as_aware(value)
    return aware.isoformat() if aware else None


def _elapsed(started_at: datetime | None) -> int:
    """Return whole seconds since a run started."""
    aware = _as_aware(started_at)
    if aware is None:
        return 0
    return int(max(0.0, (utcnow() - aware).total_seconds()))


def _recent_steps(db: Session, run_id: int) -> list[AgentRunStep]:
    """Return the latest ordered steps for one run."""
    statement = (
        select(AgentRunStep)
        .where(AgentRunStep.run_id == run_id)
        .order_by(AgentRunStep.step_no.desc())
        .limit(RECENT_STEP_LIMIT)
    )
    return list(reversed(list(db.scalars(statement).all())))


def _step_payload(step: AgentRunStep) -> dict:
    """Serialize one step with its decoded detail."""
    return {
        "id": step.id,
        "step_no": step.step_no,
        "kind": step.kind,
        "detail": _decode(step.detail_json),
        "created_at": _iso(step.created_at),
    }


def _latest_progress(steps: list[AgentRunStep]) -> dict:
    """Return the most recent progress detail, if any."""
    for step in reversed(steps):
        if step.kind == "progress":
            return _decode(step.detail_json)
    return {}


def _last_activity(run: AgentRun, steps: list[AgentRunStep]) -> datetime | None:
    """Prefer the newest recorded step over the run start time."""
    times = [_as_aware(step.created_at) for step in steps]
    times.append(_as_aware(run.started_at) or _as_aware(run.created_at))
    return max((item for item in times if item is not None), default=None)


def _is_stalled(run: AgentRun, detail: dict, steps: list[AgentRunStep]) -> bool:
    """Mark silent or explicitly stalled runs without alarming queued work."""
    if run.status == "queued":
        return False
    if bool(detail.get("stalled")) or run.status == "waiting_approval":
        return True
    last = _last_activity(run, steps)
    if last is None:
        return False
    return (utcnow() - last).total_seconds() >= STALLED_SECONDS


def _current_step(detail: dict, agent: Agent | None, status: str, queue_position: int) -> str:
    """Resolve the most useful human-readable step."""
    if status == "queued":
        return f"排队中（第 {queue_position} 位）"
    text = detail.get("current_step") or detail.get("text")
    if text:
        return str(text)[:200]
    if agent is not None and agent.current_step:
        return str(agent.current_step)[:200]
    if status == "waiting_approval":
        return "等待人工审批"
    return "正在处理中" if status == "running" else "等待处理"


def _queue_positions(runs: list[AgentRun]) -> dict[int, int]:
    """Rank active runs per agent in execution order, starting at one."""
    counts: dict[int, int] = {}
    positions: dict[int, int] = {}
    for run in runs:
        counts[run.agent_id] = counts.get(run.agent_id, 0) + 1
        positions[run.id] = counts[run.agent_id]
    return positions


def _batch_recent_steps(db: Session, run_ids: list[int]) -> dict[int, list[AgentRunStep]]:
    """Batch-load recent ordered steps for active runs in a single query."""
    if not run_ids:
        return {}
    rows = list(db.scalars(
        select(AgentRunStep)
        .where(AgentRunStep.run_id.in_(run_ids))
        .order_by(AgentRunStep.run_id.asc(), AgentRunStep.step_no.asc())
    ).all())
    grouped: dict[int, list[AgentRunStep]] = {rid: [] for rid in run_ids}
    for step in rows:
        grouped.setdefault(step.run_id, []).append(step)
    return {rid: items[-RECENT_STEP_LIMIT:] for rid, items in grouped.items()}


def _run_item(run: AgentRun, agent: Agent | None, steps: list[AgentRunStep], queue_position: int = 1) -> dict:
    """Build one live-status entry without extra per-run queries."""
    detail = _latest_progress(steps)
    started_at = run.started_at or run.created_at
    return {
        "run_id": run.id,
        "agent_id": run.agent_id,
        "handle": agent.handle if agent is not None else "",
        "status": run.status,
        "queue_position": queue_position,
        "current_step": _current_step(detail, agent, run.status, queue_position),
        "started_at": _iso(started_at),
        "elapsed_seconds": _elapsed(started_at),
        "stalled": _is_stalled(run, detail, steps),
        "recent_steps": [_step_payload(step) for step in steps],
    }


def channel_live_status(db: Session, channel_id: int) -> dict:
    """Return queued and running runs with their latest progress (batch-loaded, zero N+1)."""
    channel_service.get_channel(db, channel_id)
    statement = (
        select(AgentRun)
        .where(AgentRun.channel_id == channel_id, AgentRun.status.in_(ACTIVE_STATUSES))
        .order_by(AgentRun.id.asc())
    )
    runs = list(db.scalars(statement).all())
    if not runs:
        return {"channel_id": channel_id, "items": [], "total": 0}
    agent_ids = sorted({run.agent_id for run in runs})
    agents_by_id = {a.id: a for a in db.scalars(select(Agent).where(Agent.id.in_(agent_ids))).all()}
    steps_by_run = _batch_recent_steps(db, [run.id for run in runs])
    positions = _queue_positions(runs)
    items = [
        _run_item(run, agents_by_id.get(run.agent_id), steps_by_run.get(run.id, []), positions.get(run.id, 1))
        for run in runs
    ]
    return {"channel_id": channel_id, "items": items, "total": len(items)}
