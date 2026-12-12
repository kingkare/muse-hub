"""Authentication dependencies for protected routes."""

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import (
    AGENT_TOKEN_PREFIX,
    decode_access_token,
    hash_agent_token,
    verify_agent_token,
)
from app.models import Agent, User

bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized() -> UnauthorizedError:
    return UnauthorizedError("未认证或登录凭证无效")


def _agent_from_token(db: Session, token: str) -> Agent:
    """Resolve an agent Bearer token with a constant-time hash comparison."""
    if not token.startswith(AGENT_TOKEN_PREFIX):
        raise _unauthorized()
    candidate_hash = hash_agent_token(token)
    agent = db.scalar(select(Agent).where(Agent.token_hash == candidate_hash))
    if agent is None or not verify_agent_token(token, agent.token_hash):
        raise _unauthorized()
    return agent


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the JWT bearer token into a live user row."""
    if credentials is None:
        raise _unauthorized()
    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise _unauthorized() from exc
    try:
        user_id = int(payload.get("sub", ""))
    except (TypeError, ValueError) as exc:
        raise _unauthorized() from exc
    user = db.get(User, user_id)
    if user is None:
        raise _unauthorized()
    return user


def get_current_agent(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Agent:
    """Resolve a Bearer agent token for external Muse bridge endpoints."""
    if credentials is None:
        raise _unauthorized()
    return _agent_from_token(db, credentials.credentials)


def require_admin(user: User = Depends(get_current_user)) -> User:
    """Allow only users with the admin role."""
    if user.role != "admin":
        raise ForbiddenError("需要管理员权限")
    return user
