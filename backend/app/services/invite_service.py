"""Invite-code issuance, validation and account registration."""

import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.core.security import hash_password
from app.models import InviteCode, User
from app.models.base import utcnow
from app.schemas.invite_code import InviteCodeCreate, InviteCodeUpdate

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 10


def _as_utc(value: datetime | None) -> datetime | None:
    """Normalize SQLite's naive datetimes before comparing them."""
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _status(invite: InviteCode, now: datetime | None = None) -> str:
    """Derive the lifecycle status shown to admins."""
    if invite.disabled:
        return "disabled"
    if invite.used_count >= invite.max_uses:
        return "used"
    expires_at = _as_utc(invite.expires_at)
    if expires_at is not None and expires_at <= (now or utcnow()):
        return "expired"
    return "active"


def invite_to_dict(invite: InviteCode) -> dict:
    """Serialize an invite with its derived status and remaining quota."""
    return {
        "id": invite.id,
        "code": invite.code,
        "note": invite.note,
        "max_uses": invite.max_uses,
        "used_count": invite.used_count,
        "remaining_uses": max(0, invite.max_uses - invite.used_count),
        "status": _status(invite),
        "expires_at": _as_utc(invite.expires_at),
        "last_used_at": _as_utc(invite.last_used_at),
        "disabled": invite.disabled,
        "created_at": _as_utc(invite.created_at),
    }


def _generate_code(db: Session) -> str:
    """Generate a cryptographically random code that is not already taken."""
    for _ in range(10):
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        if db.scalar(select(InviteCode.id).where(InviteCode.code == code)) is None:
            return code
    raise AppError("生成邀请码失败，请重试", 500)


def create_code(db: Session, payload: InviteCodeCreate, created_by: int) -> dict:
    """Issue one invite code, optionally expiring after N days."""
    expires_at = None
    if payload.expires_in_days is not None:
        expires_at = utcnow() + timedelta(days=payload.expires_in_days)
    invite = InviteCode(
        code=_generate_code(db),
        note=payload.note.strip(),
        role="admin",
        max_uses=payload.max_uses,
        used_count=0,
        expires_at=expires_at,
        created_by=created_by,
    )
    db.add(invite)
    db.commit()
    db.refresh(invite)
    return invite_to_dict(invite)


def list_codes(db: Session, page: int, page_size: int) -> tuple[list[dict], int]:
    """Return a newest-first page of invite codes and the total count."""
    total = db.scalar(select(func.count()).select_from(InviteCode)) or 0
    rows = db.scalars(
        select(InviteCode).order_by(InviteCode.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return [invite_to_dict(row) for row in rows], int(total)


def update_code(db: Session, invite_id: int, payload: InviteCodeUpdate) -> dict:
    """Toggle an invite or edit its note without touching consumption history."""
    invite = db.get(InviteCode, invite_id)
    if invite is None:
        raise NotFoundError("邀请码不存在")
    if payload.disabled is not None:
        invite.disabled = payload.disabled
    if payload.note is not None:
        invite.note = payload.note.strip()
    db.commit()
    db.refresh(invite)
    return invite_to_dict(invite)


def register_with_invite(db: Session, username: str, password: str, code: str) -> User:
    """Atomically consume one invite use and create the account."""
    invite = db.scalar(select(InviteCode).where(InviteCode.code == code.strip().upper()))
    if invite is None or _status(invite) != "active":
        raise AppError("邀请码无效、已过期或已用完", 400)
    if db.scalar(select(User.id).where(User.username == username)) is not None:
        raise ConflictError("用户名已被占用")
    claimed = db.execute(
        update(InviteCode)
        .where(
            InviteCode.id == invite.id,
            InviteCode.disabled.is_(False),
            InviteCode.used_count < InviteCode.max_uses,
            or_(InviteCode.expires_at.is_(None), InviteCode.expires_at > utcnow()),
        )
        .values(used_count=InviteCode.used_count + 1, last_used_at=utcnow())
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise AppError("邀请码无效、已过期或已用完", 400)
    user = User(username=username, password_hash=hash_password(password), role=invite.role)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("用户名已被占用") from None
    db.refresh(user)
    return user
