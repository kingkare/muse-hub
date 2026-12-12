"""Health endpoint."""

from fastapi import APIRouter

from app.core.config import settings
from app.schemas.common import Data, HealthOut

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=Data[HealthOut])
def health() -> dict:
    """Report service liveness and contract version (no auth required)."""
    return {"data": {"status": "ok", "version": settings.app_version}}
