"""Request/response models for one-shot secret dispatch."""

from pydantic import BaseModel, Field, SecretStr


class SecretDispatchCreate(BaseModel):
    """A sensitive value routed to exactly one target agent."""

    target_agent_id: int
    label: str = Field(min_length=2, max_length=64)
    account: str | None = Field(default=None, max_length=200)
    secret: SecretStr = Field(min_length=1, max_length=2000)
    note: str | None = Field(default=None, max_length=500)
