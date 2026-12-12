"""Routing decision audit model."""

import json

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, IdMixin


class RoutingDecision(IdMixin, CreatedAtMixin, Base):
    """Audit trail of which agents a message was routed to and why."""

    __tablename__ = "routing_decisions"

    channel_id: Mapped[int] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    message_id: Mapped[int] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    strategy: Mapped[str] = mapped_column(String(32), nullable=False)
    candidates_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    selected_agent_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    @property
    def candidates(self) -> list[str]:
        """Decode candidates_json for diagnostics."""
        return _load_list(self.candidates_json)

    @property
    def selected_agent_ids(self) -> list[int]:
        """Decode selected_agent_ids_json for diagnostics."""
        return [value for value in _load_list(self.selected_agent_ids_json) if isinstance(value, int)]


def _load_list(raw: str) -> list:
    """Safely decode a JSON list column."""
    try:
        value = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []
