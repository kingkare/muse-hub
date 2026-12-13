"""Invite-code DTOs."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

InviteStatus = Literal["active", "used", "expired", "disabled"]


class InviteCodeCreate(BaseModel):
    """Parameters for generating one invite code."""

    model_config = ConfigDict(extra="forbid")

    max_uses: int = Field(default=1, ge=1, le=100)
    expires_in_days: int | None = Field(default=None, ge=1, le=365)
    note: str = Field(default="", max_length=120)


class InviteCodeUpdate(BaseModel):
    """Mutable fields of an existing invite code."""

    model_config = ConfigDict(extra="forbid")

    disabled: bool | None = None
    note: str | None = Field(default=None, max_length=120)


class InviteCodeOut(BaseModel):
    """Safe public representation of an invite code for admins."""

    id: int
    code: str
    note: str
    max_uses: int
    used_count: int
    remaining_uses: int
    status: InviteStatus
    expires_at: datetime | None
    last_used_at: datetime | None
    disabled: bool
    created_at: datetime
