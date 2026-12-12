"""Authenticated media upload and controlled file download."""

import jwt
from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import decode_access_token
from app.models import User
from app.routes.deps import bearer_scheme, require_admin
from app.schemas.common import Data
from app.schemas.media import MediaOut
from app.services import media_service, ticket_service

router = APIRouter(prefix="/api/media", tags=["media"])


def _media_user(
    token: str | None,
    credentials: HTTPAuthorizationCredentials | None,
    db: Session,
    ticket: str | None = None,
) -> User:
    """Authenticate a scoped download ticket, Authorization header, or legacy ?token."""
    if ticket:
        verified = ticket_service.verify_ticket(ticket, "download", single_use=False)
        if verified is None:
            raise UnauthorizedError("下载票据无效或已过期")
        user_id = verified[0]
    else:
        raw = token or (credentials.credentials if credentials else "")
        try:
            user_id = int(decode_access_token(raw).get("sub", ""))
        except (jwt.PyJWTError, TypeError, ValueError) as exc:
            raise UnauthorizedError("未认证或登录凭证无效") from exc
    user = db.get(User, user_id)
    if user is None:
        raise UnauthorizedError("未认证或登录凭证无效")
    if user.role != "admin":
        raise ForbiddenError("仅管理员可访问媒体资源")
    return user


@router.post("/upload", response_model=Data[MediaOut])
async def upload_media(
    file: UploadFile = File(...),
    _admin: User = Depends(require_admin),
) -> dict:
    """Accept one validated file and persist it under a UUID name."""
    data = await file.read(media_service.MAX_UPLOAD_BYTES + 1)
    metadata = media_service.save_bytes(data, file.filename or "", file.content_type)
    return {"data": metadata}


@router.get("/{file_id}")
async def read_media(
    file_id: str,
    ticket: str | None = None,
    token: str | None = None,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    """Stream a validated media file with safe headers and Range support."""
    _media_user(token, credentials, db, ticket=ticket)
    path, metadata = media_service.get_file_path(file_id)
    ext = path.suffix.lower().lstrip(".")
    headers = {"X-Content-Type-Options": "nosniff"}
    if ext not in media_service.INLINE_SAFE_EXTENSIONS:
        return FileResponse(path, media_type=metadata["mime"], filename=metadata["filename"], headers=headers)
    return FileResponse(path, media_type=metadata["mime"], headers=headers)
