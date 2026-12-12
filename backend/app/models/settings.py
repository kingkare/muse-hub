"""Persisted application settings."""

from sqlalchemy import Column, DateTime, MetaData, String, Table, Text

from app.models.base import Base, utcnow

settings_metadata = MetaData()
app_settings_table = Table(
    "app_settings",
    settings_metadata,
    Column("key", String(64), primary_key=True),
    Column("value_json", Text, nullable=False),
    Column("updated_at", DateTime, nullable=False, default=utcnow, onupdate=utcnow),
)


class AppSetting(Base):
    """A key/value settings row mapped outside Base.metadata for v2 compatibility."""

    __table__ = app_settings_table
