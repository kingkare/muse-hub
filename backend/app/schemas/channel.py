"""Channel, membership and mute DTOs."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ChannelType = Literal["group", "dm"]


class ChannelCreate(BaseModel):
    slug: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(min_length=1, max_length=128)
    topic: str = Field(default="", max_length=20000)
    max_hops: int = Field(default=6, ge=1, le=50)


class ChannelUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    topic: str | None = Field(default=None, max_length=20000)
    is_muted: bool | None = None
    max_hops: int | None = Field(default=None, ge=1, le=50)


class ChannelMemberAdd(BaseModel):
    agent_id: int = Field(gt=0)
    auto_reply: bool = True


class ChannelMemberUpdate(BaseModel):
    auto_reply: bool


class ChannelMemberOut(BaseModel):
    id: int
    agent_id: int
    handle: str
    display_name: str
    auto_reply: bool
    joined_at: datetime


class ChannelOut(BaseModel):
    id: int
    slug: str
    name: str
    topic: str
    channel_type: str
    dm_agent_id: int | None
    is_muted: bool
    max_hops: int
    created_at: datetime
    members: list[ChannelMemberOut] = Field(default_factory=list)


class ChannelMuteRequest(BaseModel):
    muted: bool


class ChannelMuteOut(ChannelOut):
    cancelled_runs: int = 0


class ClearMessagesRequest(BaseModel):
    keep_pinned_context: bool = True


class StopGeneratingRequest(BaseModel):
    agent_id: int | None = Field(default=None, gt=0)
