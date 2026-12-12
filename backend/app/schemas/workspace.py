"""Workspace persona and VM file DTOs."""

from typing import Literal

from pydantic import BaseModel, Field


class WorkspaceFilesUpdate(BaseModel):
    """A map of whitelisted persona filenames to new contents."""

    files: dict[str, str] = Field(default_factory=dict)


class UserProfileSyncRequest(BaseModel):
    """USER.md or AGENTS.md content broadcast to selected or all logged-in direct agents."""

    content: str = Field(default="", max_length=50_000)
    target_file: Literal["USER.md", "AGENTS.md"] = "USER.md"
    backup_before_burn: bool = True
    agent_ids: list[int] = Field(default_factory=list)


class BurnPersonaRequest(BaseModel):
    """Burn role card and team collaboration rules directly into VM native files."""

    label: str = Field(default="", max_length=64)
    role: str = Field(default="worker", min_length=1, max_length=32)
    tagline: str = Field(default="", max_length=255)
    prompt: str = Field(default="", max_length=20_000)
    write_team_rules: bool = True
    backup_before_burn: bool = True
