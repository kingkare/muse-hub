"""Channel, membership, DM and message persistence helpers."""

import json

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.models import Agent, AgentRun, Channel, ChannelMember, ContextItem, Message
from app.models.base import utcnow
from app.schemas.channel import ChannelCreate, ChannelUpdate
from app.services import agent_service


def get_channel(db: Session, channel_id: int) -> Channel:
    """Fetch a channel or raise a 404 business error."""
    channel = db.get(Channel, channel_id)
    if channel is None:
        raise NotFoundError(f"频道 {channel_id} 不存在")
    return channel


def channel_to_dict(db: Session, channel: Channel) -> dict:
    """Serialize a channel plus its agent members without exposing ORM objects."""
    rows = db.execute(
        select(ChannelMember, Agent)
        .join(Agent, Agent.id == ChannelMember.agent_id)
        .where(ChannelMember.channel_id == channel.id)
        .order_by(ChannelMember.id.asc())
    ).all()
    members = [
        {
            "id": member.id,
            "agent_id": agent.id,
            "handle": agent.handle,
            "display_name": agent.display_name,
            "auto_reply": member.auto_reply,
            "joined_at": member.joined_at,
        }
        for member, agent in rows
    ]
    return {
        "id": channel.id,
        "slug": channel.slug,
        "name": channel.name,
        "topic": channel.topic,
        "channel_type": channel.channel_type,
        "dm_agent_id": channel.dm_agent_id,
        "is_muted": channel.is_muted,
        "max_hops": channel.max_hops,
        "created_at": channel.created_at,
        "members": members,
    }


def list_channels(
    db: Session, page: int, page_size: int, channel_type: str | None = None
) -> tuple[list[Channel], int]:
    """Return one page of channels plus the filtered total."""
    statement = select(Channel)
    count_statement = select(func.count()).select_from(Channel)
    if channel_type:
        statement = statement.where(Channel.channel_type == channel_type)
        count_statement = count_statement.where(Channel.channel_type == channel_type)
    statement = statement.order_by(Channel.id.desc()).offset((page - 1) * page_size).limit(page_size)
    return list(db.scalars(statement).all()), int(db.scalar(count_statement) or 0)


def create_channel(db: Session, payload: ChannelCreate) -> Channel:
    """Create a group channel with a unique slug."""
    if db.scalar(select(Channel.id).where(Channel.slug == payload.slug)) is not None:
        raise ConflictError(f"频道 slug {payload.slug} 已被占用")
    channel = Channel(**payload.model_dump(), channel_type="group")
    db.add(channel)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(f"频道 slug {payload.slug} 已被占用") from exc
    db.refresh(channel)
    return channel


def update_channel(db: Session, channel_id: int, payload: ChannelUpdate) -> tuple[Channel, list[int]]:
    """Patch channel metadata and cancel queued runs when muting."""
    channel = get_channel(db, channel_id)
    data = payload.model_dump(exclude_unset=True)
    cancelled: list[int] = []
    if data.get("is_muted") is True and not channel.is_muted:
        cancelled = cancel_queued_runs(db, channel.id, "channel_muted", commit=False)
    for field, value in data.items():
        if value is not None:
            setattr(channel, field, value)
    db.commit()
    db.refresh(channel)
    return channel, cancelled


def get_or_create_dm(db: Session, agent_id: int) -> Channel:
    """Return the 1v1 DM for an agent, creating it and its membership lazily."""
    agent = agent_service.get_agent(db, agent_id)
    existing = db.scalar(
        select(Channel).where(Channel.channel_type == "dm", Channel.dm_agent_id == agent_id)
    )
    if existing is not None:
        return existing
    channel = Channel(
        slug=f"dm-{agent.id}",
        name=f"@{agent.handle}",
        topic="1v1 私聊",
        channel_type="dm",
        dm_agent_id=agent.id,
    )
    db.add(channel)
    try:
        db.flush()
        db.add(ChannelMember(channel_id=channel.id, agent_id=agent.id, auto_reply=True))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        existing = db.scalar(
            select(Channel).where(Channel.channel_type == "dm", Channel.dm_agent_id == agent_id)
        )
        if existing is None:
            raise ConflictError("私聊频道创建冲突") from exc
        return existing
    db.refresh(channel)
    return channel


def add_member(db: Session, channel_id: int, agent_id: int, auto_reply: bool = True) -> ChannelMember:
    """Add an active agent to a channel; DM membership is fixed to its target."""
    channel = get_channel(db, channel_id)
    agent = agent_service.get_agent(db, agent_id)
    if channel.channel_type == "dm" and channel.dm_agent_id != agent.id:
        raise ConflictError("私聊频道只能包含目标智能体")
    if db.scalar(
        select(ChannelMember.id).where(
            ChannelMember.channel_id == channel_id, ChannelMember.agent_id == agent_id
        )
    ) is not None:
        raise ConflictError(f"智能体 @{agent.handle} 已在频道中")
    member = ChannelMember(channel_id=channel_id, agent_id=agent_id, auto_reply=auto_reply)
    db.add(member)
    db.commit()
    db.refresh(member)
    return member


def remove_member(db: Session, channel_id: int, agent_id: int) -> None:
    """Remove an agent membership, returning 404 when it does not exist."""
    get_channel(db, channel_id)
    member = db.scalar(
        select(ChannelMember).where(
            ChannelMember.channel_id == channel_id, ChannelMember.agent_id == agent_id
        )
    )
    if member is None:
        raise NotFoundError(f"智能体 {agent_id} 不在频道 {channel_id} 中")
    db.delete(member)
    db.commit()


def cancel_queued_runs(
    db: Session,
    channel_id: int,
    reason: str,
    commit: bool = True,
    trigger_types: tuple[str, ...] | None = None,
    agent_id: int | None = None,
) -> list[int]:
    """Cancel queued runs with status and optional trigger-type guards."""
    conditions = [AgentRun.channel_id == channel_id, AgentRun.status == "queued"]
    if trigger_types:
        conditions.append(AgentRun.trigger_type.in_(trigger_types))
    if agent_id is not None:
        conditions.append(AgentRun.agent_id == agent_id)
    run_ids = list(db.scalars(select(AgentRun.id).where(*conditions)).all())
    if run_ids:
        db.execute(
            update(AgentRun)
            .where(AgentRun.id.in_(run_ids), AgentRun.status == "queued")
            .values(status="cancelled", finished_at=utcnow(), error_detail=reason)
        )
    if commit:
        db.commit()
    return run_ids


def set_muted(db: Session, channel_id: int, muted: bool) -> tuple[Channel, list[int]]:
    """Toggle mute and atomically cancel every queued run when muting."""
    channel = get_channel(db, channel_id)
    cancelled: list[int] = []
    if muted:
        cancelled = cancel_queued_runs(db, channel.id, "channel_muted", commit=False)
    channel.is_muted = muted
    db.commit()
    db.refresh(channel)
    return channel, cancelled


def _message_conditions(channel_id: int, thread_id: int | None, after_id: int | None,
                         before_id: int | None) -> list:
    """Build the shared filter list for message pagination."""
    conditions = [Message.channel_id == channel_id]
    if thread_id is not None:
        conditions.append(Message.thread_id == thread_id)
    if after_id is not None:
        conditions.append(Message.id > after_id)
    if before_id is not None and after_id is None:
        conditions.append(Message.id < before_id)
    return conditions


def list_messages(
    db: Session, channel_id: int, page: int, page_size: int, thread_id: int | None = None,
    after_id: int | None = None, before_id: int | None = None
) -> tuple[list[Message], int, bool]:
    """Return a chronological page plus has_more for cursor and latest modes."""
    get_channel(db, channel_id)
    conditions = _message_conditions(channel_id, thread_id, after_id, before_id)
    total = int(db.scalar(select(func.count()).select_from(Message).where(*conditions)) or 0)
    statement = select(Message).where(*conditions)
    if before_id is not None and after_id is None:
        rows = list(db.scalars(statement.order_by(Message.id.desc()).limit(page_size + 1)).all())
        return rows[:page_size][::-1], total, len(rows) > page_size
    if after_id is not None:
        offset = (page - 1) * page_size
        rows = list(db.scalars(statement.order_by(Message.id.asc()).offset(offset).limit(page_size)).all())
        return rows, total, offset + len(rows) < total
    rows = list(db.scalars(statement.order_by(Message.id.desc()).limit(page_size + 1)).all())
    return rows[:page_size][::-1], total, len(rows) > page_size


def decode_mentions(raw: str) -> list[str]:
    """Decode the stored mentions JSON defensively."""
    try:
        value = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def update_member_auto_reply(db: Session, channel_id: int, agent_id: int, auto_reply: bool) -> ChannelMember:
    """Toggle one member auto-reply setting without touching other members."""
    get_channel(db, channel_id)
    member = db.scalar(
        select(ChannelMember).where(
            ChannelMember.channel_id == channel_id, ChannelMember.agent_id == agent_id
        )
    )
    if member is None:
        raise NotFoundError(f"智能体 {agent_id} 不在频道 {channel_id} 中")
    member.auto_reply = auto_reply
    db.commit()
    db.refresh(member)
    return member


def delete_channel(db: Session, channel_id: int) -> None:
    """Delete a custom channel and let database cascades clean all related rows."""
    channel = get_channel(db, channel_id)
    if channel.slug == "general":
        raise ConflictError("默认频道 #general 禁止删除")
    db.delete(channel)
    db.commit()


def clear_messages(db: Session, channel_id: int, keep_pinned_context: bool = True) -> int:
    """Delete chat history while preserving members and optionally pinned rules."""
    get_channel(db, channel_id)
    total = select(func.count()).select_from(Message).where(Message.channel_id == channel_id)
    deleted = int(db.scalar(total) or 0)
    db.execute(delete(Message).where(Message.channel_id == channel_id))
    if not keep_pinned_context:
        db.execute(delete(ContextItem).where(ContextItem.channel_id == channel_id))
    db.commit()
    return deleted



def stop_generating(
    db: Session, channel_id: int, agent_id: int | None = None
) -> tuple[list[int], list[dict]]:
    """Cancel queued work and mark running direct runs stopped before remote cancel."""
    channel = get_channel(db, channel_id)
    conditions = [AgentRun.channel_id == channel.id, AgentRun.status == "running"]
    if agent_id is not None:
        conditions.append(AgentRun.agent_id == agent_id)
    queued = cancel_queued_runs(
        db, channel.id, "user_stopped", commit=False, agent_id=agent_id
    )
    running = list(db.scalars(select(AgentRun).where(*conditions)).all())
    snapshots: list[dict] = []
    for run in running:
        agent = db.get(Agent, run.agent_id)
        if agent is None:
            continue
        member = db.scalar(select(ChannelMember).where(
            ChannelMember.channel_id == channel.id, ChannelMember.agent_id == agent.id
        ))
        snapshots.append({
            "run_id": run.id, "agent_id": agent.id, "handle": agent.handle,
            "transport": agent.transport, "has_cookie": bool(agent.muse_cookie_enc),
            "muse_cookie_enc": agent.muse_cookie_enc, "muse_proxy_url": agent.muse_proxy_url,
            "muse_session_id": (member.meta_session_id if member is not None else None) or agent.muse_session_id,
        })
        run.status = "cancelled"
        run.finished_at = utcnow()
        run.error_detail = "user_stopped"
        agent.status = "idle"
        agent.current_task_id = None
        agent.current_step = "已手动停止"
        agent.progress = 0
    db.commit()
    return queued, snapshots
