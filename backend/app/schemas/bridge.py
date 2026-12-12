"""Agent bridge request DTOs."""

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.agent import AgentStatus


class HandshakeIn(BaseModel):
    """First-contact metadata supplied by an external Muse."""

    client_name: str | None = Field(default=None, max_length=100)
    client_version: str | None = Field(default=None, max_length=50)
    capabilities: list[str] = Field(default_factory=list, max_length=50)
    greeting: str | None = Field(default=None, max_length=2000)


class HeartbeatIn(BaseModel):
    """Periodic liveness and progress update."""

    status: AgentStatus
    current_step: str | None = Field(default=None, max_length=255)
    progress: int | None = Field(default=None, ge=0, le=100)
    current_task_id: int | None = Field(default=None, gt=0)


class TaskProgressIn(BaseModel):
    """Lease-guarded task progress report."""

    lease_token: str = Field(min_length=1, max_length=128)
    progress: int = Field(ge=0, le=100)
    current_step: str = Field(min_length=1, max_length=255)
    log_detail: str | None = Field(default=None, max_length=4000)


class TaskCompleteIn(BaseModel):
    """Lease-guarded task completion report."""

    lease_token: str = Field(min_length=1, max_length=128)
    status: Literal["done", "failed", "waiting_human"]
    result_summary: str = Field(min_length=1, max_length=8000)
    error_detail: str | None = Field(default=None, max_length=8000)


class AgentMessageIn(BaseModel):
    """A message posted by an external Muse through the bridge."""

    content: str = Field(min_length=1, max_length=20000)
    thread_id: int | None = Field(default=None, gt=0)
    task_id: int | None = Field(default=None, gt=0)
