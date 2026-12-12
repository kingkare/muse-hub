"""Generic response envelope and pagination DTOs."""

from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class Data(BaseModel, Generic[T]):
    """Success envelope: {"data": ...}."""

    data: T


class Page(BaseModel, Generic[T]):
    """Paginated list payload carried inside the data envelope."""

    items: list[T]
    total: int
    page: int
    page_size: int


class DeletedOut(BaseModel):
    id: int
    deleted: bool = True


class HealthOut(BaseModel):
    status: str
    version: str
