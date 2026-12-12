"""Admin scheduled-job endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.routes.deps import require_admin
from app.schemas.common import Data, DeletedOut, Page
from app.schemas.scheduled_job import ScheduledJobCreate, ScheduledJobOut, ScheduledJobUpdate
from app.services import scheduler_service

router = APIRouter(prefix="/api/scheduled-jobs", tags=["scheduled-jobs"], dependencies=[Depends(require_admin)])


@router.get("", response_model=Data[Page[ScheduledJobOut]])
def list_jobs(
    channel_id: int | None = Query(default=None, gt=0),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict:
    """List scheduled jobs, optionally filtered by channel."""
    jobs, total = scheduler_service.list_jobs(db, channel_id, page, page_size)
    items = [ScheduledJobOut.model_validate(scheduler_service.job_to_dict(job)) for job in jobs]
    return {"data": {"items": items, "total": total, "page": page, "page_size": page_size}}


@router.post("", response_model=Data[ScheduledJobOut], status_code=201)
def create_job(payload: ScheduledJobCreate, db: Session = Depends(get_db)) -> dict:
    """Create a scheduled job."""
    return {"data": ScheduledJobOut.model_validate(scheduler_service.create_job(db, payload))}


@router.patch("/{job_id}", response_model=Data[ScheduledJobOut])
def update_job(job_id: int, payload: ScheduledJobUpdate, db: Session = Depends(get_db)) -> dict:
    """Patch a scheduled job."""
    return {"data": ScheduledJobOut.model_validate(scheduler_service.update_job(db, job_id, payload))}


@router.post("/{job_id}/run-now", response_model=Data[ScheduledJobOut])
async def run_job_now(job_id: int, db: Session = Depends(get_db)) -> dict:
    """Execute a scheduled job immediately and broadcast to active WebSockets."""
    job_dict, payload = scheduler_service.run_job_now_with_payload(db, job_id)
    await scheduler_service.broadcast_job_payload(payload)
    return {"data": ScheduledJobOut.model_validate(job_dict)}


@router.delete("/{job_id}", response_model=Data[DeletedOut])
def delete_job(job_id: int, db: Session = Depends(get_db)) -> dict:
    """Delete a scheduled job."""
    scheduler_service.delete_job(db, job_id)
    return {"data": DeletedOut(id=job_id)}
