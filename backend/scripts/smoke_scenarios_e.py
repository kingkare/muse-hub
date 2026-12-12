"""Smoke scenarios 15-18: VM files, proxy, OpenAI compatibility and export."""

from __future__ import annotations

import base64
import contextlib

from smoke_support import Skipped, require


class _VmGateway:
    """Record VM gateway calls and return deterministic file fixtures."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict, dict]] = []
        self.download_ref = ""

    def call_json(self, method, path_params=None, body=None, timeout=None):
        self.calls.append((method, path_params or {}, body or {}))
        if method == "fs.list":
            return {"entries": [
                {"path": "your_files/a.png", "name": "a.png", "size": 12, "type": "file",
                 "modifiedAt": "2026-01-01T00:00:00Z"},
                {"path": "your_files/reports", "name": "reports", "type": "directory", "modifiedAt": "2026-01-01T00:00:00Z"},
                {"path": "your_files/.ssh", "name": ".ssh", "type": "directory"},
            ]}
        if method == "fs.write":
            return {"path": (body or {}).get("path", "")}
        return {"ok": True, "path": (body or {}).get("path", "")}

    def download_file(self, ref, timeout=0):
        self.download_ref = ref
        return b"VM-DATA"


def _patch_vm(smoke, gateway):
    from app.services import muse_direct_client

    original = muse_direct_client._session

    @contextlib.contextmanager
    def fake(_agent, **_kwargs):
        yield gateway

    muse_direct_client._session = fake
    return original


def check_vm_files(smoke) -> str:
    """List/upload/download/delete plus traversal and persona-file rejection."""
    if not smoke.local:
        raise Skipped("VM gateway stub is local-only")
    from app.services import muse_direct_client

    agent = smoke.agent("smoke-vm-a")
    gateway = _VmGateway()
    original = _patch_vm(smoke, gateway)
    try:
        listed = smoke.request("GET", f"/api/agents/{agent['id']}/vm-files?subdir=your_files")
        names = [item["name"] for item in listed["files"]]
        require("a.png" in names and ".ssh" not in names, "VM list filter mismatch")
        directory = next(item for item in listed["files"] if item["name"] == "reports")
        require(directory["is_dir"] is True and directory["modified_at"], "directory metadata missing")
        uploaded = smoke.request("POST", f"/api/agents/{agent['id']}/vm-files/upload",
                                 files={"file": ("smoke.txt", b"hello", "text/plain")})
        require(uploaded["name"] == "smoke.txt" and uploaded["size"] == 5, "upload result mismatch")
        write_call = next(call for call in gateway.calls if call[0] == "fs.write")
        require(write_call[2]["path"] == "workspace/your_files/smoke.txt", "upload path mismatch")
        require(base64.b64decode(write_call[2]["data_base64"]) == b"hello", "upload body mismatch")
        download = smoke.raw("GET", f"/api/agents/{agent['id']}/vm-files/download?path=your_files/a.png&token={smoke.token}")
        require(download.status_code == 200 and download.content == b"VM-DATA", "download failed")
        require("attachment" in download.headers.get("content-disposition", ""), "download headers missing")
        traversal = smoke.raw("DELETE", f"/api/agents/{agent['id']}/vm-files?path=../secret")
        require(traversal.status_code == 400, f"traversal returned {traversal.status_code}")
        soul = smoke.raw("DELETE", f"/api/agents/{agent['id']}/vm-files?path=SOUL.md")
        require(soul.status_code == 400, f"persona delete returned {soul.status_code}")
        deleted = smoke.request("DELETE", f"/api/agents/{agent['id']}/vm-files?path=your_files/a.png")
        require(deleted["deleted"] is not None, "delete result missing")
    finally:
        muse_direct_client._session = original
    return "list metadata + upload body + token download + traversal/persona 400 + delete"


def check_proxy(smoke) -> str:
    """Proxy update is masked, hot-read by client and probes report latency."""
    if not smoke.local:
        raise Skipped("hot proxy probe needs local settings access")
    from app.routes import settings as settings_routes
    from app.services import muse_direct_client

    updated = smoke.request("PUT", "/api/settings",
                            json={"default_proxy": "socks5h://127.0.0.1:1080"})
    require(updated["default_proxy"] == "socks5h://127.0.0.1:1080", "proxy not saved")
    require(muse_direct_client._default_proxy() == "socks5h://127.0.0.1:1080", "client did not hot-read proxy")
    bad = smoke.raw("PUT", "/api/settings", json={"default_proxy": "ftp://127.0.0.1:21"})
    require(bad.status_code == 400, f"invalid proxy returned {bad.status_code}")
    original = settings_routes._probe_one

    async def probe(_client, name, _url):
        return {"name": name, "ok": True, "status_code": 200, "latency_ms": 3, "error": None}

    settings_routes._probe_one = probe
    try:
        result = smoke.request("POST", "/api/settings/check-network",
                               json={"proxy_url": "socks5h://127.0.0.1:1080"})
    finally:
        settings_routes._probe_one = original
        smoke.request("PUT", "/api/settings", json={"default_proxy": ""})
    require(result["ok"] is True and all(row["ok"] for row in result["targets"]), "network probe failed")
    require(all("latency_ms" in row for row in result["targets"]), "latency missing")
    return f"hot proxy={updated['default_proxy']}, invalid 400, targets={len(result['targets'])}"


def check_openai(smoke) -> str:
    """Models, non-stream/stream chat and immediate old-key invalidation."""
    if not smoke.local:
        raise Skipped("OpenAI routing stub is local-only")
    from app.routes import openai_compat

    smoke.agent("smoke-openai-a")
    rotated = smoke.request("POST", "/api/settings/rotate-api-key")
    key = rotated["openai_api_key"]
    headers = {"Authorization": f"Bearer {key}"}
    models = smoke.raw("GET", "/v1/models", auth=False, headers=headers).json()["data"]
    require(any(item["id"] == "muse-pool" for item in models), "muse-pool model missing")
    original = openai_compat._reply_text

    async def reply(_agent, _prompt):
        return "OpenAI smoke reply"

    openai_compat._reply_text = reply
    try:
        body = {"model": "muse-pool", "messages": [{"role": "user", "content": "你好"}], "stream": False}
        completion = smoke.raw("POST", "/v1/chat/completions", auth=False, headers=headers, json=body)
        require(completion.status_code == 200, f"completion returned {completion.status_code}")
        require(completion.json()["choices"][0]["message"]["content"] == "OpenAI smoke reply", "reply mismatch")
        body["stream"] = True
        streamed = smoke.raw("POST", "/v1/chat/completions", auth=False, headers=headers, json=body)
        require("text/event-stream" in streamed.headers.get("content-type", ""), "stream content type")
        require("data: [DONE]" in streamed.text, "stream DONE missing")
    finally:
        openai_compat._reply_text = original
    rotated2 = smoke.request("POST", "/api/settings/rotate-api-key")
    old = smoke.raw("GET", "/v1/models", auth=False, headers=headers)
    require(old.status_code == 401, f"old key returned {old.status_code}")
    fresh = smoke.raw("GET", "/v1/models", auth=False,
                      headers={"Authorization": f"Bearer {rotated2['openai_api_key']}"})
    require(fresh.status_code == 200, "new key rejected")
    return "models, non-stream, SSE DONE, old key 401, new key 200"


def check_export(smoke) -> str:
    """Markdown export is an attachment, complete and secret-free."""
    channel_id = smoke.channel("smoke-export")
    agent = smoke.agent("smoke-export-a")
    smoke.member(channel_id, agent["id"])
    smoke.post(channel_id, "导出冒烟第一行")
    smoke.request("POST", f"/api/channels/{channel_id}/secret-dispatch", json={
        "target_agent_id": agent["id"], "label": "export", "account": "demo_user@example.com",
        "secret": "Export_Sentinel_7788", "note": "",
    })
    response = smoke.raw("GET", f"/api/channels/{channel_id}/export?format=markdown")
    require(response.status_code == 200, f"export returned {response.status_code}")
    disposition = response.headers.get("content-disposition", "")
    require("attachment" in disposition and "filename*=UTF-8''" in disposition, "export disposition")
    require("text/markdown" in response.headers.get("content-type", ""), "export content type")
    require("导出冒烟第一行" in response.text, "export lost message content")
    require("Export_Sentinel_7788" not in response.text, "export leaked secret")
    require("dem***@example.com" in response.text, "export lost masked receipt")
    bad = smoke.raw("GET", f"/api/channels/{channel_id}/export?format=pdf")
    require(bad.status_code == 400, f"non-markdown returned {bad.status_code}")
    return "attachment headers, full Markdown, secret-free, masked receipt, pdf 400"
