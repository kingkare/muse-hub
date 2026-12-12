"""Agent run and step timeline DTOs."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AgentRunStepOut(BaseModel):
    id: int
    run_id: int
    step_no: int
    kind: str
    detail: Any = Field(default_factory=dict)
    created_at: datetime


class AgentRunOut(BaseModel):
    id: int
    channel_id: int
    trigger_message_id: int
    task_id: int | None
    agent_id: int
    trigger_type: str
    status: str
    hop_count: int
    error_detail: str | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    steps: list[AgentRunStepOut] = Field(default_factory=list)
