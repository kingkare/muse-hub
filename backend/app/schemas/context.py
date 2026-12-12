"""Context layer DTOs."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ContextPinCreate(BaseModel):
    """A human-pinned decision or fact for Tier 1 memory."""

    kind: Literal["decision", "fact"] = "decision"
    content: str = Field(min_length=1, max_length=10000)
    thread_id: int | None = Field(default=None, gt=0)
    pinned: bool = True
    trust: Literal["high", "low"] = "high"


class ContextItemUpdate(BaseModel):
    """Editable fields of a human decision or fact."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["decision", "fact"] | None = None
    content: str | None = Field(default=None, min_length=1, max_length=2000)


class ContextSummarizeRequest(BaseModel):
    """Optional thread selector for an explicit summary refresh."""

    model_config = ConfigDict(extra="forbid")

    thread_id: int | None = Field(default=None, gt=0)


class ContextBurnRequest(BaseModel):
    """Burn selected channel memories/summary non-destructively into target Muse VMs."""

    model_config = ConfigDict(extra="forbid")

    item_ids: list[int] = Field(default_factory=list, max_length=50)
    include_summary: bool = False
    agent_ids: list[int] = Field(default_factory=list, max_length=50)
    target_file: Literal["MEMORY.md", "USER.md"] = "MEMORY.md"
    backup_before_burn: bool = True


class ContextItemOut(BaseModel):
    """A serialized context item."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    channel_id: int
    thread_id: int | None = None
    agent_id: int | None = None
    kind: str
    content: str
    trust: str
    source_message_ids: list[int] = Field(default_factory=list)
    superseded_by: int | None = None
    pinned: bool = False
    created_at: datetime


class ContextHistoryOut(BaseModel):
    """Historical thread summaries, newest first."""

    items: list[ContextItemOut] = Field(default_factory=list)
    total: int = 0


class ContextBundleOut(BaseModel):
    """Three-tier context bundle returned to a caller."""

    channel_id: int
    channel_type: str
    thread_id: int | None = None
    summary: ContextItemOut | None = None
    tier1: list[ContextItemOut] = Field(default_factory=list)
    tier2: list[dict] = Field(default_factory=list)
    tier3: list[dict] = Field(default_factory=list)
