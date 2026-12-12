"""Smoke scenarios 9-10: media attachments and three-tier memory burning."""

from __future__ import annotations

import base64

from smoke_support import require

PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def check_media(smoke) -> str:
    """Chinese no-extension upload, message attachment, token download and rejects."""
    from app.services import media_service, muse_direct_runner

    uploaded = smoke.request("POST", "/api/media/upload",
                             files={"file": ("中文截图", PNG_BYTES, "image/png")})
    file_id = uploaded["file_id"]
    require(file_id.endswith(".png"), f"unexpected file id {file_id}")
    require(uploaded["filename"].endswith(".png"), "display name was not normalized")
    channel_id = smoke.channel("smoke-media")
    posted = smoke.request("POST", f"/api/channels/{channel_id}/messages",
                           json={"content": "smoke image", "attachment_ids": [file_id]})
    require(posted["meta"]["attachments"][0]["file_id"] == file_id, "attachment not stored")
    download = smoke.raw("GET", f"/api/media/{file_id}?token={smoke.token}")
    require(download.status_code == 200 and download.content == PNG_BYTES, "token download failed")
    exe = smoke.raw("POST", "/api/media/upload", files={"file": ("bad.exe", b"MZ", "application/octet-stream")})
    require(exe.status_code == 400, f"exe upload returned {exe.status_code}")
    oversized = smoke.raw("POST", "/api/media/upload",
                          files={"file": ("big.png", b"0" * (media_service.MAX_UPLOAD_BYTES + 1), "image/png")})
    require(oversized.status_code == 413, f"oversize returned {oversized.status_code}")
    original = muse_direct_runner.muse_direct_client.download_vm_file
    muse_direct_runner.muse_direct_client.download_vm_file = lambda _agent, _ref: PNG_BYTES
    try:
        agent = smoke.agent("smoke-media-a")
        saved = muse_direct_runner._save_vm_attachments(
            type("A", (), {"handle": "smoke-media-a"})(),
            [{"path": "workspace/your_files/真实截图.png", "label": "截图", "mime": "image/png"}])
    finally:
        muse_direct_runner.muse_direct_client.download_vm_file = original
    require(saved and saved[0]["file_id"].endswith(".png"), "VM attachment lost real extension")
    return f"upload {file_id}, attached, token download, exe 400, oversize 413, VM attachment .png"


def _memory_gateway(workspace_service):
    """Patch workspace VM calls with an in-memory file plus backup recorder."""
    state = {"text": "# 私人笔记\n", "writes": [], "backups": []}
    originals = (workspace_service.muse_direct_client.read_workspace_file,
                 workspace_service.muse_direct_client.write_workspace_file,
                 workspace_service.muse_direct_client.upload_workspace_bytes)

    def read(_agent, _name):
        return state["text"]

    def write(_agent, _name, content):
        state["text"] = content
        state["writes"].append(content)

    def upload(_agent, name, data, subdir="your_files"):
        state["backups"].append((name, subdir, data.decode("utf-8")))
        return {"path": f"workspace/{subdir}/{name}"}

    workspace_service.muse_direct_client.read_workspace_file = read
    workspace_service.muse_direct_client.write_workspace_file = write
    workspace_service.muse_direct_client.upload_workspace_bytes = upload
    return state, originals


def _restore(workspace_service, originals) -> None:
    (workspace_service.muse_direct_client.read_workspace_file,
     workspace_service.muse_direct_client.write_workspace_file,
     workspace_service.muse_direct_client.upload_workspace_bytes) = originals


def check_memory(smoke) -> str:
    """Pin/edit/delete Tier1, summarize/history, burn with backup and idempotent block."""
    from app.services import workspace_service

    channel_id = smoke.channel("smoke-memory")
    first = smoke.request("POST", f"/api/channels/{channel_id}/context",
                          json={"kind": "decision", "content": "使用 SQLite WAL"})
    edited = smoke.request("PATCH", f"/api/channels/{channel_id}/context/{first['id']}",
                           json={"content": "使用 SQLite WAL 并开启 busy_timeout"})
    require("busy_timeout" in edited["content"], "context patch failed")
    bundle = smoke.request("GET", f"/api/channels/{channel_id}/context")
    require(any(item["id"] == first["id"] for item in bundle["tier1"]), "pinned item missing from Tier1")
    doomed = smoke.request("POST", f"/api/channels/{channel_id}/context",
                           json={"kind": "fact", "content": "临时事实"})
    smoke.request("DELETE", f"/api/channels/{channel_id}/context/{doomed['id']}")
    smoke.post(channel_id, "我们决定先完成冒烟再重构")
    smoke.post(channel_id, "导出必须脱敏")
    summary = smoke.request("POST", f"/api/channels/{channel_id}/context/summarize",
                            json={"thread_id": None})
    require(summary["kind"] == "thread_summary" and "阶段要点" in summary["content"], "summary missing")
    history = smoke.request("GET", f"/api/channels/{channel_id}/context/history")
    require(history["total"] >= 1, "summary history empty")
    agent = smoke.agent("smoke-memory-a")
    smoke.member(channel_id, agent["id"])
    state, originals = _memory_gateway(workspace_service)
    try:
        result = smoke.request("POST", f"/api/channels/{channel_id}/context/burn-memory", json={
            "item_ids": [first["id"]], "include_summary": True, "agent_ids": [agent["id"]],
            "target_file": "MEMORY.md", "backup_before_burn": True,
        })
        second = smoke.request("POST", f"/api/channels/{channel_id}/context/burn-memory", json={
            "item_ids": [first["id"]], "include_summary": False, "agent_ids": [agent["id"]],
            "target_file": "MEMORY.md", "backup_before_burn": True,
        })
    finally:
        _restore(workspace_service, originals)
    require(agent["id"] in result["burned_agent_ids"], "burn did not report agent")
    require(result["backups"], "burn did not create backup")
    require(second["item_count"] == 1, "second burn count mismatch")
    require(state["text"].count("<!-- muse-hub-memory:start -->") == 1, "memory block duplicated")
    require("私人笔记" in state["text"], "private VM notes were destroyed")
    require(state["backups"] and state["backups"][0][1] == "your_files/backups", "backup subdir mismatch")
    return "Tier1 pin/edit/delete, summary/history, burn backup + single idempotent block"
