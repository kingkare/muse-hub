"""Task board DTOs."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.run import AgentRunOut

TaskStatus = Literal["pending", "running", "waiting_human", "done", "failed", "cancelled"]
TaskPriority = Literal["low", "normal", "high", "urgent"]


class TaskCreate(BaseModel):
    channel_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=200)
    instruction: str = Field(min_length=1, max_length=20000)
    assignee_agent_id: int | None = Field(default=None, gt=0)
    required_tags: list[str] = Field(default_factory=list, max_length=20)
    priority: TaskPriority = "normal"


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    instruction: str | None = Field(default=None, min_length=1, max_length=20000)
    assignee_agent_id: int | None = Field(default=None, gt=0)
    priority: TaskPriority | None = None
    status: TaskStatus | None = None


class TaskOut(BaseModel):
    id: int
    channel_id: int
    parent_task_id: int | None
    title: str
    instruction: str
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
