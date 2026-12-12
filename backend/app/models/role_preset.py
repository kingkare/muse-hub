"""Role preset model for reusable agent cards."""

import json

from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, Text

from app.models.base import Base, utcnow

role_presets_metadata = MetaData()
role_presets_table = Table(
    "role_presets",
    role_presets_metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("key", String(64), nullable=False, unique=True, index=True),
    Column("label", String(64), nullable=False),
    Column("role", String(32), nullable=False, default="member"),
    Column("default_name", String(64), nullable=False, default=""),
    Column("tagline", String(255), nullable=False, default=""),
    Column("tags_json", Text, nullable=False, default="[]"),
    Column("accent", String(32), nullable=False, default="#7c5cff"),
    Column("prompt", Text, nullable=False, default=""),
    Column("created_at", DateTime(timezone=True), nullable=False, default=utcnow),
)


class RolePreset(Base):
    """A reusable role card (label, tagline, tags and prompt)."""

    __table__ = role_presets_table

    @property
    def tags(self) -> list[str]:
        """Decode tags_json for response DTOs."""
        try:
            value = json.loads(self.tags_json or "[]")
        except (TypeError, ValueError):
            return []
        return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []
