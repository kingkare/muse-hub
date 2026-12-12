"""Notification settings DTOs."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

WebhookType = Literal["auto", "feishu", "wecom", "bark", "generic"]
WebhookEvent = Literal["approval", "proactive_push", "auth_expired"]


class NotificationSettingsUpdate(BaseModel):
    """Partial update for notification settings."""

    model_config = ConfigDict(extra="forbid")

    webhook_url: str | None = Field(default=None, max_length=2048)
    webhook_type: WebhookType | None = None
    webhook_events: list[WebhookEvent] | None = None
    default_proxy: str | None = Field(default=None, max_length=512)
