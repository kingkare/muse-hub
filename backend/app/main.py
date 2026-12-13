"""FastAPI application entrypoint and lifespan bootstrap."""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import BACKEND_DIR, settings
from app.core.db import SessionLocal, init_db
from app.core.exceptions import register_exception_handlers
from app.routes import (
    agent_bridge, agents, auth, channels, cloud_login, context, health, interactions, invite_codes, mcp, media,
    messages, openai_compat, role_presets, scheduled_jobs, settings as settings_routes, tasks, vm_screen, ws,
)
from app.services import cloud_login_service, hosted_runner, muse_direct_runner, scheduler_service, task_service
from app.services.bootstrap import bootstrap_defaults, recover_orphaned_runs


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Create tables, seed defaults and run the lease reaper."""
    init_db()
    with SessionLocal() as db:
        bootstrap_defaults(db)
        recover_orphaned_runs(db)
    reaper = asyncio.create_task(task_service.lease_reaper_loop())
    runners = []
    if settings.enable_hosted_runner:
        runners.append(asyncio.create_task(
            hosted_runner.hosted_runner_loop(settings.hosted_runner_interval_seconds)
        ))
    if settings.enable_muse_direct_runner:
        runners.append(asyncio.create_task(
            muse_direct_runner.muse_direct_runner_loop(settings.muse_direct_runner_interval_seconds)
        ))
    if settings.enable_scheduler:
        runners.append(asyncio.create_task(
            scheduler_service.scheduler_loop(settings.scheduler_interval_seconds)
        ))
    try:
        yield
    finally:
        reaper.cancel()
        with suppress(asyncio.CancelledError):
            await reaper
        for runner in runners:
            runner.cancel()
        for runner in runners:
            with suppress(asyncio.CancelledError):
                await runner
        await cloud_login_service.shutdown_all()


def _cors_origins() -> list[str]:
    raw = settings.cors_origins.strip()
    if raw == "*" or not raw:
        return ["*"]
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def _resolve_static_dir() -> Path | None:
    """Resolve STATIC_DIR relative to backend/ when it contains index.html."""
    raw = settings.static_dir.strip()
    if not raw:
        return None
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = (BACKEND_DIR / path).resolve()
    return path if (path / "index.html").is_file() else None


def _mount_frontend(application: FastAPI) -> None:
    """Serve the built Vue SPA without intercepting /api or /mcp routes."""
    static_dir = _resolve_static_dir()
    if static_dir is None:
        return
    assets_dir = static_dir / "assets"
    if assets_dir.is_dir():
        application.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")
    novnc_dir = Path(settings.novnc_dir)
    if novnc_dir.is_dir():
        @application.get("/novnc/package.json", include_in_schema=False)
        def novnc_package_json():
            return {"name": "novnc", "version": "1.5.0"}

        application.mount("/novnc", StaticFiles(directory=str(novnc_dir)), name="novnc")
    index_file = static_dir / "index.html"

    @application.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str):
        if full_path in ("api", "mcp", "novnc") or full_path.startswith(("api/", "mcp/", "novnc/")):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (static_dir / full_path).resolve()
        if full_path and candidate.is_file() and static_dir in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index_file)


def create_app() -> FastAPI:
    """Build the application with middleware, handlers and routers."""
    logging.basicConfig(level=settings.log_level.upper())
    docs_enabled = settings.environment.lower() != "production"
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    origins = _cors_origins()
    application.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=origins != ["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(application)
    application.include_router(health.router)
    application.include_router(auth.router)
    application.include_router(invite_codes.router)
    application.include_router(agents.router)
    application.include_router(agents.download_router)
    application.include_router(channels.router)
    application.include_router(channels.export_router)
    application.include_router(messages.router)
    application.include_router(scheduled_jobs.router)
    application.include_router(role_presets.router)
    application.include_router(openai_compat.router)
    application.include_router(media.router)
    application.include_router(tasks.router)
    application.include_router(context.router)
    application.include_router(interactions.router)
    application.include_router(agent_bridge.router)
    application.include_router(mcp.router)
    application.include_router(ws.router)
    application.include_router(cloud_login.router)
    application.include_router(settings_routes.router)
    application.include_router(vm_screen.router)
    _mount_frontend(application)
    return application


app = create_app()
