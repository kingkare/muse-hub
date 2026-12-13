"""Admin-only agent management endpoints."""

import asyncio
import inspect
import mimetypes
from types import SimpleNamespace
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from sqlalchemy import select
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.exceptions import AppError, NotFoundError
from app.routes.deps import bearer_scheme, require_admin
from app.schemas.agent import (
    AgentCreate,
    AgentCreated,
    AgentHealthCheckRequest,
    AgentMuseCredentials,
    AgentMuseInvite,
    AgentMuseInviteRow,
    AgentMuseQuota,
    AgentMuseQuotaRow,
    AgentOut,
    AgentStatus,
    AgentTokenOut,
    AgentUpdate,
    Transport,
)
from app.schemas.common import Data, DeletedOut, Page
from app.schemas.workspace import BurnPersonaRequest, UserProfileSyncRequest, WorkspaceFilesUpdate
from app.models import Agent
from app.services import error_text
from app.services import agent_service, cloud_login_cdp, muse_direct_client, muse_direct_runner, workspace_service

router = APIRouter(
    prefix="/api/agents",
    tags=["agents"],
    dependencies=[Depends(require_admin)],
)


@router.get("", response_model=Data[Page[AgentOut]])
def list_agents(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: AgentStatus | None = Query(default=None),
    transport: Transport | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    """List agents with pagination and optional runtime filters."""
    agents, total = agent_service.list_agents(db, page, page_size, status, transport)
    items = [AgentOut.model_validate(agent) for agent in agents]
    return {"data": {"items": items, "total": total, "page": page, "page_size": page_size}}


@router.post("", response_model=Data[AgentCreated], status_code=201)
def create_agent(payload: AgentCreate, db: Session = Depends(get_db)) -> dict:
    """Create an agent; the plaintext token is returned exactly once."""
    agent, token = agent_service.create_agent(db, payload)
    created = AgentCreated(
        **AgentOut.model_validate(agent).model_dump(),
        agent_token=token,
        bootstrap_snippet=agent_service.build_bootstrap_snippet(agent, token),
        bootstrap_prompt=agent_service.build_bootstrap_prompt(agent, token),
    )
    return {"data": created}


@router.post("/sync-user-profile", response_model=Data[dict])
def sync_user_profile(payload: UserProfileSyncRequest, db: Session = Depends(get_db)) -> dict:
    """Broadcast USER.md or AGENTS.md to selected or all logged-in direct Muse agents."""
    return {"data": workspace_service.sync_user_profile(
        db, payload.content, target_file=payload.target_file,
        backup_before_burn=payload.backup_before_burn, agent_ids=payload.agent_ids,
    )}


@router.get("/{agent_id}/workspace-files", response_model=Data[dict])
def read_workspace_files(agent_id: int, db: Session = Depends(get_db)) -> dict:
    """Read the five whitelisted persona files for one agent."""
    agent = workspace_service.get_direct_agent(db, agent_id)
    try:
        files = workspace_service.read_workspace(agent)
    except Exception as exc:  # noqa: BLE001 - surface transport failures as 400
        from app.core.exceptions import AppError
        raise AppError(f"读取工作区失败：{exc}") from exc
    return {"data": {"agent_id": agent.id, "files": files}}


@router.put("/{agent_id}/workspace-files", response_model=Data[dict])
def write_workspace_files(agent_id: int, payload: WorkspaceFilesUpdate,
                          db: Session = Depends(get_db)) -> dict:
    """Write whitelisted persona files and refresh the system prompt."""
    agent = workspace_service.get_direct_agent(db, agent_id)
    try:
        files = workspace_service.write_workspace(db, agent, payload.files)
    except Exception as exc:  # noqa: BLE001 - surface transport failures as 400
        from app.core.exceptions import AppError
        if isinstance(exc, AppError):
            raise
        raise AppError(f"写入工作区失败：{exc}") from exc
    return {"data": {"agent_id": agent.id, "files": files}}


@router.post("/{agent_id}/burn-persona", response_model=Data[dict])
def burn_persona(agent_id: int, payload: BurnPersonaRequest, db: Session = Depends(get_db)) -> dict:
    """Write SOUL.md, IDENTITY.md and AGENTS.md into the Muse VM and enable slim chat prompts."""
    agent = workspace_service.get_direct_agent(db, agent_id)
    try:
        result = workspace_service.burn_persona_files(
            db, agent, payload.label, payload.role, payload.prompt,
            tagline=payload.tagline, write_team_rules=payload.write_team_rules,
            backup_before_burn=payload.backup_before_burn,
        )
    except Exception as exc:  # noqa: BLE001
        if isinstance(exc, AppError):
            raise
        raise AppError(f"烧录角色文件失败：{exc}") from exc
    return {"data": result}


@router.get("/{agent_id}/meta-sessions", response_model=Data[dict])
def list_meta_sessions(agent_id: int, db: Session = Depends(get_db)) -> dict:
    """List official Meta Muse chat sessions so users can attach an existing thread."""
    agent = workspace_service.get_direct_agent(db, agent_id)
    try:
        sessions = muse_direct_client.list_meta_sessions(agent)
    except Exception as exc:  # noqa: BLE001
        raise AppError(f"拉取官方会话列表失败：{exc}") from exc
    return {"data": {"agent_id": agent.id, "sessions": sessions}}


@router.get("/muse-invites", response_model=Data[list[AgentMuseInviteRow]])
def list_muse_invites(db: Session = Depends(get_db)) -> dict:
    """Return every direct account's native Muse invite, including failures."""
    return {"data": [AgentMuseInviteRow(**row) for row in agent_service.get_muse_invites(db)]}


@router.get("/{agent_id}/muse-invite", response_model=Data[AgentMuseInvite])
def get_muse_invite(agent_id: int, db: Session = Depends(get_db)) -> dict:
    """Return one direct account's native Muse invite code and share copy."""
    return {"data": AgentMuseInvite(**agent_service.get_muse_invite(db, agent_id))}


@router.post("/{agent_id}/muse-invite/generate", response_model=Data[AgentMuseInvite])
def generate_muse_invite(agent_id: int, db: Session = Depends(get_db)) -> dict:
    """Ask Muse to issue this account's native invite link and code."""
    return {"data": AgentMuseInvite(**agent_service.get_muse_invite(db, agent_id, generate=True))}


@router.get("/{agent_id}/muse-quota", response_model=Data[AgentMuseQuota])
def get_muse_quota(agent_id: int, db: Session = Depends(get_db)) -> dict:
    """Return the account's plan, weekly usage and top-up token balance."""
    return {"data": AgentMuseQuota(**agent_service.get_muse_quota(db, agent_id))}


@router.get("/muse-quotas", response_model=Data[list[AgentMuseQuotaRow]])
def list_muse_quotas(db: Session = Depends(get_db)) -> dict:
    """Return a fleet-wide allowance snapshot, including per-account failures."""
    return {"data": [AgentMuseQuotaRow(**row) for row in agent_service.get_muse_quotas(db)]}


@router.get("/{agent_id}/vm-files", response_model=Data[dict])
def list_vm_files(agent_id: int, subdir: str = Query(default="your_files"),
                  db: Session = Depends(get_db)) -> dict:
    """List files in one validated VM subdirectory."""
    return {"data": workspace_service.list_vm_files(db, agent_id, subdir)}




MAX_VM_UPLOAD_BYTES = 10 * 1024 * 1024


@router.post("/{agent_id}/vm-files/upload", response_model=Data[dict])
def upload_vm_file(
    agent_id: int,
    file: UploadFile = File(...),
    subdir: str = Form(default="your_files"),
    db: Session = Depends(get_db),
) -> dict:
    """Upload one artifact to a validated VM directory."""
    data = file.file.read(MAX_VM_UPLOAD_BYTES + 1)
    if not data:
        raise AppError("上传文件不能为空")
    if len(data) > MAX_VM_UPLOAD_BYTES:
        raise AppError("文件大小不能超过 10MB", status_code=413)
    result = workspace_service.upload_vm_file(db, agent_id, file.filename or "upload.bin", data, subdir)
    return {"data": result}


@router.delete("/{agent_id}/vm-files", response_model=Data[dict])
def delete_vm_file(
    agent_id: int,
    path: str = Query(min_length=1, max_length=512),
    db: Session = Depends(get_db),
) -> dict:
    """Delete one ordinary VM artifact, never a persona or system file."""
    return {"data": workspace_service.delete_vm_file(db, agent_id, path)}


def _health_probe(agent: SimpleNamespace) -> dict:
    """Probe one agent and normalize every failure into a result row."""
    base = {"agent_id": agent.id, "handle": agent.handle}
    try:
        return {**base, **muse_direct_client.probe_health(agent)}
    except muse_direct_client.MuseAuthError as exc:
        return {**base, "ok": False, "latency_ms": 0, "status": "auth_expired", "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - report per-agent failures
        return {**base, "ok": False, "latency_ms": 0, "status": "error", "error": error_text._friendly_error(exc)}


async def _refresh_one(agent_id: int) -> bool:
    """Invoke headless_refresh supporting both async production and sync test mocks."""
    result = cloud_login_cdp.headless_refresh(agent_id)
    if inspect.isawaitable(result):
        return bool(await result)
    return bool(result)


async def _collect_health(agents: list[SimpleNamespace], auto_refresh: bool) -> list[dict]:
    """Probe agents concurrently and optionally refresh expired cookies once."""
    rows = await asyncio.gather(*(asyncio.to_thread(_health_probe, item) for item in agents))
    expired = [row for row in rows if row["status"] == "auth_expired"]
    if auto_refresh and expired:
        refreshed = await asyncio.gather(*(_refresh_one(row["agent_id"]) for row in expired))
        for row, ok in zip(expired, refreshed):
            row["refreshed"] = bool(ok)
    return list(rows)


@router.post("/health-check", response_model=Data[dict])
async def health_check(
    payload: AgentHealthCheckRequest | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """Probe every logged-in direct Muse member's VM health."""
    query = select(Agent).where(Agent.transport == "muse_direct", Agent.muse_cookie_enc.is_not(None))
    agents = list(db.scalars(query.order_by(Agent.id.asc())).all())
    snapshots = [SimpleNamespace(id=a.id, handle=a.handle, muse_cookie_enc=a.muse_cookie_enc,
                                 muse_proxy_url=a.muse_proxy_url, muse_session_id=a.muse_session_id)
                 for a in agents]
    auto_refresh = bool(payload and payload.auto_refresh)
    results = await _collect_health(snapshots, auto_refresh)
    return {"data": {"results": results, "checked": len(results)}}


@router.get("/{agent_id}", response_model=Data[AgentOut])
def get_agent(agent_id: int, db: Session = Depends(get_db)) -> dict:
    """Return a single agent's public profile."""
    agent = agent_service.get_agent(db, agent_id)
    return {"data": AgentOut.model_validate(agent)}


@router.patch("/{agent_id}", response_model=Data[AgentOut])
def update_agent(agent_id: int, payload: AgentUpdate, db: Session = Depends(get_db)) -> dict:
    """Update role, prompt, model, capabilities or display name."""
    agent = agent_service.update_agent(db, agent_id, payload)
    return {"data": AgentOut.model_validate(agent)}


@router.put("/{agent_id}/muse-credentials", response_model=Data[AgentOut])
def update_muse_credentials(
    agent_id: int,
    payload: AgentMuseCredentials,
    db: Session = Depends(get_db),
) -> dict:
    """Hot-update and verify direct-Muse credentials, recovering auth_expired."""
    agent = agent_service.update_muse_credentials(db, agent_id, payload)
    return {"data": AgentOut.model_validate(agent)}


@router.get("/{agent_id}/prompt-preview", response_model=Data[dict])
def prompt_preview(
    agent_id: int,
    channel_id: int | None = Query(default=None, gt=0),
    db: Session = Depends(get_db),
) -> dict:
    """Return the exact prompt the direct runner would assemble right now."""
    preview = muse_direct_runner.preview_prompt(db, agent_id, channel_id)
    if preview is None:
        raise NotFoundError("智能体或频道不存在")
    return {"data": preview}


@router.post("/{agent_id}/rotate-token", response_model=Data[AgentTokenOut])
def rotate_token(agent_id: int, db: Session = Depends(get_db)) -> dict:
    """Rotate an agent token; only the new plaintext token is returned."""
    agent, token = agent_service.rotate_agent_token(db, agent_id)
    return {
        "data": AgentTokenOut(
            agent_id=agent.id,
            agent_token=token,
            bootstrap_prompt=agent_service.build_bootstrap_prompt(agent, token),
        )
    }


@router.delete("/{agent_id}", response_model=Data[DeletedOut])
def delete_agent(agent_id: int, db: Session = Depends(get_db)) -> dict:
    """Delete an agent and its channel memberships."""
    agent_service.delete_agent(db, agent_id)
    return {"data": DeletedOut(id=agent_id)}


download_router = APIRouter(prefix="/api/agents", tags=["agents"])


@download_router.get("/{agent_id}/vm-files/download")
def download_vm_file(
    agent_id: int,
    path: str = Query(..., min_length=1),
    ticket: str | None = None,
    token: str | None = None,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Response:
    """Stream a validated VM file, accepting ticket, Bearer or legacy query token."""
    from app.routes.media import _media_user

    _media_user(token, credentials, db, ticket=ticket)
    data, filename = workspace_service.download_vm_file(db, agent_id, path)
    media_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    encoded = quote(filename)
    headers = {"Content-Disposition": f"attachment; filename=\"{encoded}\"; filename*=UTF-8''{encoded}"}
    return Response(content=data, media_type=media_type, headers=headers)
