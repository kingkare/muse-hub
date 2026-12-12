"""Task card #9: native persona workspace and VM file browsing."""

import uuid

import pytest

from app.services import muse_direct_client


def _muse_agent(agent_factory, **overrides):
    """Create a muse_direct agent with a synthetic encrypted cookie."""
    payload = {"transport": "muse_direct", "muse_cookie": "hatch_sess=workspace-test"}
    payload.update(overrides)
    return agent_factory(**payload)


def _channel(client, headers, prefix="workspace"):
    """Create a uniquely named group channel."""
    slug = f"{prefix}-{uuid.uuid4().hex[:8]}"
    response = client.post("/api/channels", headers=headers, json={"slug": slug, "name": slug})
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_workspace_read_returns_all_persona_files(client, admin_headers, agent_factory, monkeypatch):
    agent = _muse_agent(agent_factory)
    monkeypatch.setattr(muse_direct_client, "read_workspace_file", lambda _agent, name: f"# {name}")
    response = client.get(f"/api/agents/{agent['id']}/workspace-files", headers=admin_headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["agent_id"] == agent["id"]
    assert set(data["files"]) == set(muse_direct_client.WORKSPACE_PERSONA_FILES)
    assert data["files"]["SOUL.md"] == "# SOUL.md"


def test_workspace_write_rejects_unknown_filename(client, admin_headers, agent_factory):
    agent = _muse_agent(agent_factory)
    response = client.put(
        f"/api/agents/{agent['id']}/workspace-files",
        headers=admin_headers,
        json={"files": {"../evil.md": "bad"}},
    )
    assert response.status_code == 400
    assert "不允许" in response.json()["detail"]


def test_workspace_write_updates_system_prompt(client, admin_headers, agent_factory, monkeypatch):
    agent = _muse_agent(agent_factory)
    monkeypatch.setattr(muse_direct_client, "write_workspace_file", lambda _a, _n, _c: {"ok": True})
    response = client.put(
        f"/api/agents/{agent['id']}/workspace-files",
        headers=admin_headers,
        json={"files": {"SOUL.md": "SOUL-CONTENT", "USER.md": "USER-CONTENT"}},
    )
    assert response.status_code == 200, response.text
    stored = client.get(f"/api/agents/{agent['id']}", headers=admin_headers).json()["data"]
    assert "SOUL-CONTENT" in stored["system_prompt"]
    assert "USER-CONTENT" not in stored["system_prompt"]


def test_sync_user_profile_writes_every_direct_agent(client, admin_headers, agent_factory, monkeypatch):
    first = _muse_agent(agent_factory)
    second = _muse_agent(agent_factory)
    external = agent_factory()
    seen = []
    monkeypatch.setattr(
        muse_direct_client, "write_workspace_file",
        lambda agent, _name, _content: seen.append(agent.id) or {"ok": True},
    )
    response = client.post(
        "/api/agents/sync-user-profile", headers=admin_headers, json={"content": "USER-PROFILE"}
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert {first["id"], second["id"]} <= set(data["synced_agent_ids"])
    assert external["id"] not in seen
    assert data["failed"] == []


def test_sync_user_profile_reports_partial_failures(client, admin_headers, agent_factory, monkeypatch):
    first = _muse_agent(agent_factory)
    second = _muse_agent(agent_factory)

    def fail_first(agent, _name, _content):
        if agent.id == first["id"]:
            raise RuntimeError("vm offline")
        return {"ok": True}

    monkeypatch.setattr(muse_direct_client, "write_workspace_file", fail_first)
    response = client.post(
        "/api/agents/sync-user-profile", headers=admin_headers, json={"content": "USER-PROFILE"}
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["failed"] == [first["id"]]
    assert second["id"] in data["synced_agent_ids"]
    assert first["id"] not in data["synced_agent_ids"]


def test_workspace_requires_direct_agent(client, admin_headers, agent_factory):
    agent = agent_factory()
    response = client.get(f"/api/agents/{agent['id']}/workspace-files", headers=admin_headers)
    assert response.status_code == 409


def test_vm_files_rejects_traversal(client, admin_headers, agent_factory, monkeypatch):
    agent = _muse_agent(agent_factory)
    monkeypatch.setattr(muse_direct_client, "list_workspace_files",
                        lambda *_a, **_k: pytest.fail("must not reach the gateway"))
    response = client.get(
        f"/api/agents/{agent['id']}/vm-files", params={"subdir": "../secret"}, headers=admin_headers
    )
    assert response.status_code == 400


def test_vm_files_lists_normalized_entries(client, admin_headers, agent_factory, monkeypatch):
    agent = _muse_agent(agent_factory)
    monkeypatch.setattr(muse_direct_client, "list_workspace_files", lambda _a, _s: [{
        "path": "your_files/a.txt", "name": "a.txt", "size": 3, "kind": "file",
        "is_dir": False, "modified_at": None,
    }])
    response = client.get(
        f"/api/agents/{agent['id']}/vm-files", params={"subdir": "your_files"}, headers=admin_headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["files"][0]["name"] == "a.txt"


def test_vm_file_download_accepts_query_token(client, admin_headers, agent_factory, monkeypatch):
    agent = _muse_agent(agent_factory)
    monkeypatch.setattr(muse_direct_client, "download_workspace_file", lambda _a, _p: b"payload")
    token = admin_headers["Authorization"].split(" ", 1)[1]
    response = client.get(
        f"/api/agents/{agent['id']}/vm-files/download",
        params={"path": "your_files/a.txt", "token": token},
    )
    assert response.status_code == 200
    assert response.content == b"payload"
    assert "attachment" in response.headers["content-disposition"]
    assert "a.txt" in response.headers["content-disposition"]


def test_vm_file_download_rejects_traversal(client, admin_headers, agent_factory):
    agent = _muse_agent(agent_factory)
    response = client.get(
        f"/api/agents/{agent['id']}/vm-files/download",
        params={"path": "../../etc/passwd"}, headers=admin_headers,
    )
    assert response.status_code == 400


def test_sync_fleet_agents_md_with_backup_and_filter(client, admin_headers, agent_factory, monkeypatch):
    first = _muse_agent(agent_factory)
    second = _muse_agent(agent_factory)
    writes, backups = [], []
    monkeypatch.setattr(muse_direct_client, "read_workspace_file", lambda _a, name: f"old-{name}")
    monkeypatch.setattr(
        muse_direct_client, "upload_workspace_bytes",
        lambda agent, fname, _b, subdir="your_files": backups.append((agent.id, subdir, fname)) or {"path": f"{subdir}/{fname}"},
    )
    monkeypatch.setattr(
        muse_direct_client, "write_workspace_file",
        lambda agent, name, content: writes.append((agent.id, name, content)) or {"ok": True},
    )
    res = client.post(
        "/api/agents/sync-user-profile",
        headers=admin_headers,
        json={"content": "# Fleet Rules", "target_file": "AGENTS.md", "backup_before_burn": True, "agent_ids": [first["id"]]},
    )
    assert res.status_code == 200, res.text
    data = res.json()["data"]
    assert data["target_file"] == "AGENTS.md"
    assert data["synced_agent_ids"] == [first["id"]]
    assert second["id"] not in [w[0] for w in writes]
    assert writes == [(first["id"], "AGENTS.md", "# Fleet Rules")]
    assert len(data["backups"]) == 1 and backups[0][1] == "your_files/backups"
