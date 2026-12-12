"""Layered context item model (Tier 1 memory)."""

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, IdMixin


class ContextItem(IdMixin, CreatedAtMixin, Base):
    """An immutable, versioned fact / decision / summary for a channel."""

    __tablename__ = "context_items"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('thread_summary', 'decision', 'fact', 'open_question')",
            name="ck_context_items_kind",
        ),
        CheckConstraint("trust IN ('high', 'low')", name="ck_context_items_trust"),
        Index("ix_context_items_channel_id_superseded_by", "channel_id", "superseded_by"),
    )

    channel_id: Mapped[int] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    thread_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    agent_id: Mapped[int | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    trust: Mapped[str] = mapped_column(String(8), default="low", nullable=False)
    source_message_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    superseded_by: Mapped[int | None] = mapped_column(
        ForeignKey("context_items.id", ondelete="SET NULL"), nullable=True
    )
    pinned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
