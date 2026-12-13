"""Admin invite-code management endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models import User
from app.routes.deps import require_admin
from app.schemas.common import Data, Page
from app.schemas.invite_code import InviteCodeCreate, InviteCodeOut, InviteCodeUpdate
from app.services import invite_service

router = APIRouter(
    prefix="/api/invite-codes",
    tags=["invite-codes"],
    dependencies=[Depends(require_admin)],
)


@router.get("", response_model=Data[Page[InviteCodeOut]])
def list_invite_codes(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict:
    """List invite codes, newest first."""
    items, total = invite_service.list_codes(db, page, page_size)
    return {
        "data": {
            "items": [InviteCodeOut.model_validate(item) for item in items],
            "total": total,
            "page": page,
            "page_size": page_size,
        }
    }


@router.post("", response_model=Data[InviteCodeOut], status_code=201)
def create_invite_code(
    payload: InviteCodeCreate,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Generate a new invite code that can create an admin account."""
    return {"data": InviteCodeOut.model_validate(invite_service.create_code(db, payload, user.id))}


@router.patch("/{invite_id}", response_model=Data[InviteCodeOut])
def update_invite_code(
    invite_id: int,
    payload: InviteCodeUpdate,
    db: Session = Depends(get_db),
) -> dict:
    """Disable, re-enable or annotate an invite code."""
    return {"data": InviteCodeOut.model_validate(invite_service.update_code(db, invite_id, payload))}
