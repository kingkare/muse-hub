"""Channel transcript export as Markdown."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Channel, Message
from app.services import channel_service


def _attachment_names(message: Message) -> list[str]:
    """Extract safe attachment display names from message metadata."""
    rows = message.meta.get("attachments") if isinstance(message.meta, dict) else []
    names = []
    for item in rows if isinstance(rows, list) else []:
        if isinstance(item, dict) and item.get("filename"):
            names.append(str(item["filename"]))
    return names


def _message_line(message: Message) -> str:
    """Render one message as a Markdown bullet with optional attachments."""
    stamp = message.created_at.strftime("%Y-%m-%d %H:%M:%S") if message.created_at else ""
    body = (message.content or "").strip().replace("\r\n", "\n")
    line = f"- **{stamp}** **{message.sender_name}**: {body}"
    names = _attachment_names(message)
    if names:
        line += "  \n  附件：" + "、".join(names)
    return line


def build_markdown(db: Session, channel_id: int) -> tuple[str, str]:
    """Build a chronological Markdown transcript and attachment filename."""
    channel = channel_service.get_channel(db, channel_id)
    rows = db.scalars(select(Message).where(Message.channel_id == channel_id).order_by(Message.id.asc())).all()
    lines = [f"# {channel.name}", "", f"> 频道：{channel.slug}", ""]
    lines.extend(_message_line(message) for message in rows)
    return "\n".join(lines).strip() + "\n", f"{channel.slug}.md"
