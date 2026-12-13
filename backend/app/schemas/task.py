"""Task board DTOs."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.run import AgentRunOut

TaskStatus = Literal["pending", "running", "waiting_human", "done", "failed", "cancelled"]
TaskPriority = Literal["low", "normal", "high", "urgent"]


class TaskCreate(BaseModel):
    channel_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=200)
    instruction: str = Field(min_length=1, max_length=20000)
    expected_output: str | None = Field(default=None, max_length=4000)
    acceptance_criteria: list[str] = Field(default_factory=list, max_length=20)
    idempotency_key: str | None = Field(
        default=None, min_length=8, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"
    )
    assignee_agent_id: int | None = Field(default=None, gt=0)
    required_tags: list[str] = Field(default_factory=list, max_length=20)
    priority: TaskPriority = "normal"


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    instruction: str | None = Field(default=None, min_length=1, max_length=20000)
    expected_output: str | None = Field(default=None, max_length=4000)
    acceptance_criteria: list[str] | None = Field(default=None, max_length=20)
    assignee_agent_id: int | None = Field(default=None, gt=0)
    priority: TaskPriority | None = None
    status: TaskStatus | None = None


class TaskEventOut(BaseModel):
    id: int
    task_id: int
    event_type: str
    actor: str
    detail: dict[str, Any]
    created_at: datetime


class TaskOut(BaseModel):
    id: int
    channel_id: int
    parent_task_id: int | None
    title: str
    instruction: str
    expected_output: str | None
    acceptance_criteria: list[str]
    required_tags: list[str]
    assignee_agent_id: int | None
    status: str
    priority: str
    progress: int
    current_step: str | None
    result_summary: str | None
    error_detail: str | None
    lease_expires_at: datetime | None
    created_by: str
    created_at: datetime
    updated_at: datetime


class TaskDetail(TaskOut):
    agent_runs: list[AgentRunOut] = Field(default_factory=list)
    events: list[TaskEventOut] = Field(default_factory=list)
