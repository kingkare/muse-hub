"""Scheduled job API DTOs."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ScheduleType = Literal["once", "interval", "daily"]
DestinationType = Literal["main", "dm", "group"]


class ScheduledJobCreate(BaseModel):
    """Create a reminder or agent prompt on a schedule."""

    model_config = ConfigDict(extra="forbid")

    channel_id: int = Field(gt=0)
    target_agent_id: int | None = Field(default=None, gt=0)
    destination_type: DestinationType = "main"
    destination_channel_id: int | None = Field(default=None, gt=0)
    title: str = Field(min_length=1, max_length=120)
    prompt: str = Field(min_length=1, max_length=5000)
    schedule_type: ScheduleType = "once"
    run_at: datetime | None = None
    delay_seconds: int | None = Field(default=None, ge=0, le=31536000)
    interval_seconds: int | None = Field(default=None, ge=10, le=31536000)
    daily_time: str | None = Field(default=None, max_length=8)
    timezone: str = Field(default="Asia/Shanghai", max_length=64)
    enabled: bool = True


class ScheduledJobUpdate(BaseModel):
    """Patch any editable scheduled-job field."""

    model_config = ConfigDict(extra="forbid")

    target_agent_id: int | None = Field(default=None, gt=0)
    destination_type: DestinationType | None = None
    destination_channel_id: int | None = Field(default=None, gt=0)
    title: str | None = Field(default=None, min_length=1, max_length=120)
    prompt: str | None = Field(default=None, min_length=1, max_length=5000)
    schedule_type: ScheduleType | None = None
    run_at: datetime | None = None
    delay_seconds: int | None = Field(default=None, ge=0, le=31536000)
    interval_seconds: int | None = Field(default=None, ge=10, le=31536000)
    daily_time: str | None = Field(default=None, max_length=8)
    timezone: str | None = Field(default=None, max_length=64)
    enabled: bool | None = None


class ScheduledJobOut(BaseModel):
    """Serialized scheduled job."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    channel_id: int
    target_agent_id: int | None = None
    destination_type: str = "main"
    destination_channel_id: int | None = None
    title: str
    prompt: str
    schedule_type: str
    run_at: datetime | None = None
    interval_seconds: int | None = None
    daily_time: str | None = None
    timezone: str
    enabled: bool
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    last_status: str | None = None
    last_error: str | None = None
    created_at: datetime
