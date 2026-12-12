"""Three-stage message routing, DM dispatch and loop guards."""

import json
import re
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Agent, AgentRun, Channel, ChannelMember, Message, RoutingDecision, Task, User
from app.models.base import utcnow
from app.schemas.message import MessageCreate
from app.services import channel_service, media_service

MENTION_RE = re.compile(r"(?<![\w@])@([a-zA-Z0-9][a-zA-Z0-9_-]*)")
COOLDOWN_SECONDS = 3
MAX_AUTO_TARGETS = 2
AUTO_CONTINUATION_TRIGGER_TYPES = ("mention", "router", "discuss")


def parse_mentions(content: str) -> list[str]:
    """Extract unique lowercase @handles, keeping the special @all token."""
    handles: list[str] = []
    for raw in MENTION_RE.findall(content or ""):
        handle = raw.lower()
        if handle not in handles:
            handles.append(handle)
    return handles


def _active_pairs(db: Session, channel_id: int, auto_only: bool = False) -> list[tuple[Agent, ChannelMember]]:
    """Return active channel members, optionally restricted to auto_reply."""
    statement = (
        select(Agent, ChannelMember)
        .join(ChannelMember, ChannelMember.agent_id == Agent.id)
        .where(
            ChannelMember.channel_id == channel_id,
            Agent.status.not_in(("pending_handshake", "offline")),
        )
        .order_by(ChannelMember.id.asc())
    )
    if auto_only:
        statement = statement.where(ChannelMember.auto_reply.is_(True))
    return list(db.execute(statement).all())


def _recent_agent_run(db: Session, channel_id: int, agent_id: int) -> bool:
    """Enforce the per-agent 3-second auto-reply cooldown."""
    cutoff = utcnow() - timedelta(seconds=COOLDOWN_SECONDS)
    return db.scalar(
        select(AgentRun.id)
        .where(
            AgentRun.channel_id == channel_id,
            AgentRun.agent_id == agent_id,
            AgentRun.status.in_(("running", "waiting_approval", "done")),
            AgentRun.created_at >= cutoff,
        )
        .limit(1)
    ) is not None


def _create_runs(
    db: Session, channel: Channel, message: Message, agents: list[Agent], trigger_type: str
) -> list[AgentRun]:
    """Create deduplicated queued runs, filtering self-mentions and cooldowns."""
    created: list[AgentRun] = []
    for agent in agents:
        if message.sender_type == "agent" and (
            agent.id == message.sender_id or agent.handle.lower() == message.sender_name.lower().lstrip("@")
        ):
            continue
        exists = db.scalar(
            select(AgentRun.id).where(
                AgentRun.trigger_message_id == message.id, AgentRun.agent_id == agent.id
            )
        )
        cooling_down = message.sender_type == "agent" and _recent_agent_run(db, channel.id, agent.id)
        if exists is not None or cooling_down:
            continue
        run = AgentRun(
            channel_id=channel.id,
            trigger_message_id=message.id,
            agent_id=agent.id,
            trigger_type=trigger_type,
            status="queued",
            hop_count=message.hop_count,
        )
        db.add(run)
        created.append(run)
    if created:
        db.flush()
    return created


def _write_decision(
    db: Session,
    channel: Channel,
    message: Message,
    strategy: str,
    candidates: list[str],
    selected: list[int],
    reason: str,
) -> RoutingDecision:
    """Persist the audit trail for one routing decision."""
    decision = RoutingDecision(
        channel_id=channel.id,
        message_id=message.id,
        strategy=strategy,
        candidates_json=json.dumps(candidates, ensure_ascii=False),
        selected_agent_ids_json=json.dumps(selected),
        reason=reason,
    )
    db.add(decision)
    db.flush()
    return decision


def _system_notice(db: Session, channel: Channel, message: Message, content: str) -> Message:
    """Append a system notice to the channel."""
    notice = Message(
        channel_id=channel.id,
        sender_type="system",
        sender_id=None,
        sender_name="system",
        msg_type="system",
        content=content,
        mentions_json="[]",
        hop_count=message.hop_count,
    )
    db.add(notice)
    db.flush()
    return notice


def _cancel_auto_continuations(db: Session, channel: Channel) -> list[int]:
    """Cancel queued auto-reply runs without touching task runs."""
    return channel_service.cancel_queued_runs(
        db,
        channel.id,
        "human_priority",
        commit=False,
        trigger_types=AUTO_CONTINUATION_TRIGGER_TYPES,
    )


def _existing_result(db: Session, message: Message) -> dict | None:
    """Return the prior routing outcome when a message is replayed."""
    decision = db.scalar(select(RoutingDecision).where(RoutingDecision.message_id == message.id))
    if decision is None:
        return None
    return {
        "triggered_agent_ids": decision.selected_agent_ids,
        "routing_strategy": decision.strategy,
        "hop_limit_reached": decision.strategy == "hop_limit",
        "cancelled_run_ids": [],
    }


def _route_dm(db: Session, channel: Channel, message: Message) -> dict:
    """DM messages trigger their target agent directly without an @ mention."""
    target = db.get(Agent, channel.dm_agent_id) if channel.dm_agent_id else None
    cancelled = _cancel_auto_continuations(db, channel) if message.sender_type == "human" else []
    targets = [target] if target is not None and message.sender_type == "human" else []
    runs = _create_runs(db, channel, message, targets, "router")
    decision = _write_decision(
        db, channel, message, "dm", [target.handle] if target else [], [run.agent_id for run in runs],
        "私聊消息直达目标智能体",
    )
    db.commit()
    return {
        "triggered_agent_ids": [run.agent_id for run in runs],
        "routing_strategy": "dm",
        "hop_limit_reached": False,
        "cancelled_run_ids": cancelled,
        "routing_decision_id": decision.id,
    }


def _text_mentioned_target(pairs: list[tuple[Agent, ChannelMember]], content: str) -> Agent | None:
    """Pick the longest online handle/display-name contained in the message text."""
    lowered = (content or "").lower()
    matches: list[tuple[int, Agent]] = []
    for agent, _member in pairs:
        for label in (agent.handle, agent.display_name):
            if label and label.lower() in lowered:
                matches.append((len(label), agent))
                break
    return max(matches, key=lambda item: item[0])[1] if matches else None


def _recent_task_target(db: Session, channel_id: int, pairs: list[tuple[Agent, ChannelMember]]) -> Agent | None:
    """Return the assignee of a task active in this channel within 15 minutes."""
    online = {agent.id: agent for agent, _member in pairs}
    cutoff = utcnow() - timedelta(minutes=15)
    agent_id = db.scalar(
        select(Task.assignee_agent_id)
        .where(
            Task.channel_id == channel_id,
            Task.status.in_(("pending", "running", "waiting_human")),
            Task.updated_at >= cutoff,
            Task.assignee_agent_id.is_not(None),
        )
        .order_by(Task.updated_at.desc())
        .limit(1)
    )
    return online.get(agent_id) if agent_id else None


def _last_speaker_target(db: Session, channel_id: int, pairs: list[tuple[Agent, ChannelMember]]) -> Agent | None:
    """Return the most recent agent speaker active within 10 minutes."""
    online = {agent.id: agent for agent, _member in pairs}
    cutoff = utcnow() - timedelta(minutes=10)
    agent_id = db.scalar(
        select(Message.sender_id)
        .where(
            Message.channel_id == channel_id,
            Message.sender_type == "agent",
            Message.sender_id.is_not(None),
            Message.created_at >= cutoff,
        )
        .order_by(Message.id.desc())
        .limit(1)
    )
    return online.get(agent_id) if agent_id else None


def _single_target(
    db: Session, channel: Channel, message: Message, pairs: list[tuple[Agent, ChannelMember]]
) -> Agent | None:
    """Choose exactly one online member using the documented four priorities."""
    filtered = [(agent, member) for agent, member in pairs if agent.id != message.sender_id]
    target = _text_mentioned_target(filtered, message.content)
    target = target or _recent_task_target(db, channel.id, filtered)
    target = target or _last_speaker_target(db, channel.id, filtered)
    if target is not None:
        return target
    candidates = [agent for agent, _member in filtered]
    rotated = _round_robin(db, channel.id, candidates, limit=1)
    return rotated[0] if rotated else None

def _group_targets(
    db: Session, channel: Channel, message: Message, mentions: list[str], dispatch_mode: str
) -> tuple[list[Agent], str, list[str]]:
    """Resolve explicit mentions first, otherwise round-robin auto-reply members."""
    pairs = _active_pairs(db, channel.id, auto_only=False)
    by_handle = {agent.handle.lower(): agent for agent, _member in pairs}
    if mentions:
        if "all" in mentions:
            selected = [agent for agent, member in pairs if member.auto_reply]
        else:
            selected = [by_handle[handle] for handle in mentions if handle in by_handle]
        return _dedupe_agents(selected), "mention", list(by_handle)
    auto_pairs = _active_pairs(db, channel.id, auto_only=True)
    auto_agents = [agent for agent, _member in auto_pairs]
    if dispatch_mode == "discuss" or "/discuss" in message.content.lower():
        selected = _round_robin(db, channel.id, auto_agents)
        return selected, "discuss", [agent.handle for agent in auto_agents]
    target = _single_target(db, channel, message, auto_pairs)
    return ([target] if target else []), "router", [agent.handle for agent in auto_agents]


def _dedupe_agents(agents: list[Agent]) -> list[Agent]:
    """Keep the first occurrence of every agent."""
    seen: set[int] = set()
    result: list[Agent] = []
    for agent in agents:
        if agent.id not in seen:
            seen.add(agent.id)
            result.append(agent)
    return result


def _round_robin(
    db: Session, channel_id: int, agents: list[Agent], limit: int = MAX_AUTO_TARGETS
) -> list[Agent]:
    """Pick at most two agents, rotating the start by previous decision count."""
    if not agents:
        return []
    seen_count = int(
        db.scalar(select(func.count()).select_from(RoutingDecision).where(RoutingDecision.channel_id == channel_id)) or 0
    )
    start = seen_count % len(agents)
    count = min(limit, len(agents))
    return [agents[(start + offset) % len(agents)] for offset in range(count)]


def route_message(db: Session, channel: Channel, message: Message, dispatch_mode: str = "chat") -> dict:
    """Route one message through mention, discuss/router and guard stages."""
    existing = _existing_result(db, message)
    if existing is not None:
        return existing
    if channel.is_muted:
        _write_decision(db, channel, message, "muted", [], [], "频道已静音")
        db.commit()
        return {"triggered_agent_ids": [], "routing_strategy": "muted", "hop_limit_reached": False, "cancelled_run_ids": []}
    if channel.channel_type == "dm":
        return _route_dm(db, channel, message)
    cancelled = _cancel_auto_continuations(db, channel) if message.sender_type == "human" else []
    raw_mentions = parse_mentions(message.content)
    mentions = raw_mentions
    if message.sender_type == "agent" and message.sender_name:
        own_handle = message.sender_name.lower().lstrip("@")
        mentions = [handle for handle in mentions if handle != own_handle]
    if message.hop_count >= channel.max_hops:
        notice = _system_notice(db, channel, message, f"⚠️ 已触发最大接力深度（max_hops={channel.max_hops}），自动路由停止。")
        decision = _write_decision(db, channel, message, "hop_limit", mentions, [], "达到 hop 上限")
        db.commit()
        return {
            "triggered_agent_ids": [],
            "routing_strategy": "hop_limit",
            "hop_limit_reached": True,
            "cancelled_run_ids": cancelled,
            "system_message_id": notice.id,
            "routing_decision_id": decision.id,
        }
    if not mentions and (message.sender_type == "agent" or raw_mentions):
        selected, strategy, candidates = [], "mention", []
    else:
        selected, strategy, candidates = _group_targets(db, channel, message, mentions, dispatch_mode)
    trigger_type = "discuss" if strategy == "discuss" else ("mention" if strategy == "mention" else "router")
    runs = _create_runs(db, channel, message, selected, trigger_type)
    decision = _write_decision(db, channel, message, strategy, candidates, [run.agent_id for run in runs], "三段式路由")
    db.commit()
    return {
        "triggered_agent_ids": [run.agent_id for run in runs],
        "routing_strategy": strategy,
        "hop_limit_reached": False,
        "cancelled_run_ids": cancelled,
        "routing_decision_id": decision.id,
    }


def post_human_message(db: Session, channel: Channel, user: User, payload: MessageCreate) -> tuple[Message, dict]:
    """Persist a human message and immediately route it."""
    attachments = media_service.attachment_meta(payload.attachment_ids)
    meta_json = json.dumps({"attachments": attachments} if attachments else {}, ensure_ascii=False)
    message = Message(
        channel_id=channel.id,
        thread_id=payload.thread_id,
        sender_type="human",
        sender_id=user.id,
        sender_name=user.username,
        msg_type="chat",
        content=payload.content,
        mentions_json=json.dumps(parse_mentions(payload.content), ensure_ascii=False),
        meta_json=meta_json,
        hop_count=0,
    )
    db.add(message)
    db.flush()
    result = route_message(db, channel, message, payload.dispatch_mode)
    db.refresh(message)
    return message, result


def post_agent_message(
    db: Session, channel: Channel, agent: Agent, content: str, hop_count: int = 1,
    thread_id: int | None = None, meta: dict | None = None
) -> tuple[Message, dict]:
    """Persist an agent reply (used by tests and the future bridge)."""
    message = Message(
        channel_id=channel.id,
        thread_id=thread_id,
        sender_type="agent",
        sender_id=agent.id,
        sender_name=agent.handle,
        msg_type="chat",
        content=content,
        mentions_json=json.dumps(parse_mentions(content), ensure_ascii=False),
        meta_json=json.dumps(meta or {}, ensure_ascii=False),
        hop_count=hop_count,
    )
    db.add(message)
    db.flush()
    result = route_message(db, channel, message, "chat")
    db.refresh(message)
    return message, result
