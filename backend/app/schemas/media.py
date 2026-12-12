"""Media upload response schemas."""

from pydantic import BaseModel


class MediaOut(BaseModel):
    file_id: str
    url: str
    filename: str
    mime: str
    kind: str
    size: int
