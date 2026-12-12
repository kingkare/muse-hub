"""Task card #3.5: muse_direct transport and native approval proxy."""

import asyncio
import json
import os
import time
import uuid

import pytest
from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.security import decrypt_secret
from app.models import Agent, AgentRun, InteractionRequest, Message, Task
from app.services import muse_direct_client, muse_direct_runner


def _data(response):
    assert set(response.json()) == {"data"}, response.text
    return response.json()["data"]


def _create_channel(client, headers, name="direct"):
    slug = f"{name}-{uuid.uuid4().hex[:8]}"
    response = client.post(
        "/api/channels", json={"slug": slug, "name": f"#{slug}", "topic": "test"}, headers=headers
    )
    assert response.status_code == 201, response.text
    return _data(response)


def _add_member(client, headers, channel_id, agent_id):
    response = client.post(
        f"/api/channels/{channel_id}/members",
        json={"agent_id": agent_id, "auto_reply": True},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return _data(response)


def _post(client, headers, channel_id, content):
    response = client.post(
        f"/api/channels/{channel_id}/messages", json={"content": content}, headers=headers
    )
    assert response.status_code == 201, response.text
    return _data(response)


def _approval_row(external_id="appr-1", title="读取本地文件", options=None):
    return {
        "id": external_id,
        "session_id": "session-1",
        "title": title,
        "action": "files.read",
        "summary": "Muse 想读取工作区文件",
        "details": {"path": "/workspace/report.md"},
        "expires_at_ms": int(time.time() * 1000) + 60000,
        "revision": 4,
        "options": options if options is not None else [
            {"kind": "allow_once", "label": "允许一次", "scope": None},
            {"kind": "deny", "label": "拒绝", "scope": None},
        ],
    }


def _stored_agent(agent_id):
    with SessionLocal() as db:
        return db.get(Agent, agent_id)


def test_muse_direct_cookie_is_encrypted_and_never_exposed(client, admin_headers, agent_factory):
    agent = agent_factory(
        transport="muse_direct",
        muse_cookie="hatch_sess=plain-cookie-value",
        muse_proxy_url="http://127.0.0.1:7897",
        approval_policy="manual",
    )
    assert agent["has_muse_cookie"] is True
    assert agent["status"] == "idle"
    assert "muse_cookie" not in agent and "muse_cookie_enc" not in agent
    listing = client.get("/api/agents", headers=admin_headers).text
    assert "plain-cookie-value" not in listing and "muse_cookie_enc" not in listing
    stored = _stored_agent(agent["id"])
    assert stored.muse_cookie_enc != "hatch_sess=plain-cookie-value"
    assert decrypt_secret(stored.muse_cookie_enc) == "hatch_sess=plain-cookie-value"


def test_muse_credentials_hot_update_recovers_auth_expired(client, admin_headers, agent_factory, monkeypatch):
    agent = agent_factory(transport="muse_direct", approval_policy="manual")
    assert agent["status"] == "auth_expired"
    def reject(_agent):
        raise muse_direct_client.MuseAuthError("expired")
    monkeypatch.setattr(muse_direct_client, "validate_credentials", reject)
    response = client.put(
        f"/api/agents/{agent['id']}/muse-credentials",
        json={"muse_cookie": "hatch_sess=bad", "approval_policy": "manual"},
        headers=admin_headers,
    )
    assert response.status_code == 401
    assert response.json()["detail"]
    assert _stored_agent(agent["id"]).status == "auth_expired"
    monkeypatch.setattr(muse_direct_client, "validate_credentials", lambda _agent: True)
    response = client.put(
        f"/api/agents/{agent['id']}/muse-credentials",
        json={"muse_cookie": "hatch_sess=good", "approval_policy": "yolo"},
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    updated = _data(response)
    assert updated["status"] == "idle" and updated["has_muse_cookie"] is True
    stored = _stored_agent(agent["id"])
    assert decrypt_secret(stored.muse_cookie_enc) == "hatch_sess=good"
    assert stored.approval_policy == "yolo"


def test_native_approval_sync_deduplicates_and_relays_decision(client, admin_headers, agent_factory, monkeypatch):
    agent = agent_factory(transport="muse_direct", muse_cookie="hatch_sess=manual")
    channel = _create_channel(client, admin_headers, "native")
    _add_member(client, admin_headers, channel["id"], agent["id"])
    monkeypatch.setattr(
        muse_direct_client, "list_pending_approvals", lambda _agent: [_approval_row("appr-manual")]
    )
    with SessionLocal() as db:
        created = muse_direct_runner.sync_agent_approvals(db, db.get(Agent, agent["id"]))
        assert len(created) == 1
        second = muse_direct_runner.sync_agent_approvals(db, db.get(Agent, agent["id"]))
        assert second == []
        interaction_id = created[0].id
    cards = client.get("/api/interactions?status=pending", headers=admin_headers)
    card = next(item for item in _data(cards)["items"] if item["id"] == interaction_id)
    assert card["kind"] == "muse_native_approval"
    assert card["external_approval_id"] == "appr-manual"
    assert [choice["choice_id"] for choice in card["choices"]] == ["allow_once", "deny"]
    calls = []
    monkeypatch.setattr(
        muse_direct_client, "decide_approval",
        lambda _agent, external_id, choice: calls.append((external_id, choice)) or {"ok": True},
    )
    response = client.post(
        f"/api/interactions/{interaction_id}/respond",
        json={"action": "decide", "choice_id": "allow_once", "note": "允许一次"},
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    assert _data(response)["status"] == "approved"
    assert calls == [("appr-manual", "allow_once")]


def test_native_approval_relays_allow_always_scope(client, admin_headers, agent_factory, monkeypatch):
    agent = agent_factory(transport="muse_direct", muse_cookie="hatch_sess=always")
    channel = _create_channel(client, admin_headers, "always")
    _add_member(client, admin_headers, channel["id"], agent["id"])
    options = [{"kind": "allow_always", "label": "永远允许", "scope": "files.read:/workspace"}]
    monkeypatch.setattr(
        muse_direct_client, "list_pending_approvals",
        lambda _agent: [_approval_row("appr-always", options=options)],
    )
    with SessionLocal() as db:
        interaction_id = muse_direct_runner.sync_agent_approvals(db, db.get(Agent, agent["id"]))[0].id
    calls = []
    monkeypatch.setattr(
        muse_direct_client, "decide_approval",
        lambda *args, **kwargs: calls.append((args, kwargs)) or {"ok": True},
    )
    response = client.post(
        f"/api/interactions/{interaction_id}/respond",
        json={"action": "decide", "choice_id": "allow_always"},
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    assert _data(response)["decision_choice"] == "allow_always"
    assert calls and calls[0][1] == {"always_scope": "files.read:/workspace"}


def test_native_approval_requires_configured_pin(client, admin_headers, agent_factory, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "approval_pin", "2468")
    agent = agent_factory(transport="muse_direct", muse_cookie="hatch_sess=pin")
    channel = _create_channel(client, admin_headers, "pin")
    _add_member(client, admin_headers, channel["id"], agent["id"])
    monkeypatch.setattr(
        muse_direct_client, "list_pending_approvals", lambda _agent: [_approval_row("appr-pin")]
    )
    with SessionLocal() as db:
        interaction_id = muse_direct_runner.sync_agent_approvals(db, db.get(Agent, agent["id"]))[0].id
    monkeypatch.setattr(muse_direct_client, "decide_approval", lambda *_args: {"ok": True})
    wrong = client.post(
        f"/api/interactions/{interaction_id}/respond",
        json={"action": "decide", "choice_id": "allow_once", "pin": "0000"},
        headers=admin_headers,
    )
    assert wrong.status_code == 403 and wrong.json()["detail"]
    right = client.post(
        f"/api/interactions/{interaction_id}/respond",
        json={"action": "decide", "choice_id": "deny", "pin": "2468"},
        headers=admin_headers,
    )
    assert right.status_code == 200 and _data(right)["status"] == "rejected"


def test_yolo_auto_approves_and_writes_audit_log(client, admin_headers, agent_factory, monkeypatch):
    agent = agent_factory(transport="muse_direct", muse_cookie="hatch_sess=yolo", approval_policy="yolo")
    channel = _create_channel(client, admin_headers, "yolo")
    _add_member(client, admin_headers, channel["id"], agent["id"])
    monkeypatch.setattr(
        muse_direct_client, "list_pending_approvals", lambda _agent: [_approval_row("appr-yolo")]
    )
    calls = []
    monkeypatch.setattr(
        muse_direct_client, "decide_approval",
        lambda _agent, external_id, choice: calls.append((external_id, choice)) or {"ok": True},
    )
    with SessionLocal() as db:
        created = muse_direct_runner.sync_agent_approvals(db, db.get(Agent, agent["id"]))
        assert len(created) == 1 and created[0].status == "approved"
        assert calls == [("appr-yolo", "allow_once")]
        message = db.get(Message, created[0].message_id)
        assert "YOLO" in message.content
    assert _stored_agent(agent["id"]).status == "idle"


def test_muse_direct_runner_replies_in_group(client, admin_headers, agent_factory, monkeypatch):
    agent = agent_factory(transport="muse_direct", muse_cookie="hatch_sess=group")
    channel = _create_channel(client, admin_headers, "group-run")
    _add_member(client, admin_headers, channel["id"], agent["id"])
    _post(client, admin_headers, channel["id"], f"@{agent['handle']} 请汇报")
    monkeypatch.setattr(muse_direct_client, "send_message", lambda *_args, **_kwargs: "群聊直连回复")
    assert asyncio.run(muse_direct_runner.run_once()) == 1
    messages = _data(client.get(f"/api/channels/{channel['id']}/messages", headers=admin_headers))["items"]
    assert any(item["sender_name"] == agent["handle"] and item["content"] == "群聊直连回复" for item in messages)
    with SessionLocal() as db:
        run = db.scalar(select(AgentRun).where(AgentRun.agent_id == agent["id"]))
        assert run.status == "done"


def test_muse_direct_runner_replies_in_dm_and_marks_auth_expiry(client, admin_headers, agent_factory, monkeypatch):
    agent = agent_factory(transport="muse_direct", muse_cookie="hatch_sess=dm")
    dm = _data(client.post(f"/api/channels/dm/{agent['id']}", headers=admin_headers))
    _post(client, admin_headers, dm["id"], "私聊你好")
    monkeypatch.setattr(muse_direct_client, "send_message", lambda *_args, **_kwargs: "私聊直连回复")
    assert asyncio.run(muse_direct_runner.run_once()) == 1
    messages = _data(client.get(f"/api/channels/{dm['id']}/messages", headers=admin_headers))["items"]
    assert any(item["content"] == "私聊直连回复" for item in messages)

    def expired(*_args, **_kwargs):
        raise muse_direct_client.MuseAuthError("cookie expired")
    monkeypatch.setattr(muse_direct_client, "send_message", expired)
    _post(client, admin_headers, dm["id"], "再试一次")
    assert asyncio.run(muse_direct_runner.run_once()) == 1
    assert _stored_agent(agent["id"]).status == "auth_expired"


def test_muse_direct_runner_pool_task_executes_once(client, admin_headers, agent_factory, monkeypatch):
    first = agent_factory(transport="muse_direct", muse_cookie="hatch_sess=pool-one")
    second = agent_factory(transport="muse_direct", muse_cookie="hatch_sess=pool-two")
    channel = _create_channel(client, admin_headers, "pool-run")
    _add_member(client, admin_headers, channel["id"], first["id"])
    _add_member(client, admin_headers, channel["id"], second["id"])
    response = client.post(
        "/api/tasks",
        json={
            "channel_id": channel["id"],
            "title": "抢单池视频任务",
            "instruction": "生成一个测试视频",
            "required_tags": [],
            "priority": "urgent",
        },
        headers=admin_headers,
    )
    assert response.status_code == 201, response.text
    task = _data(response)
    assert {run["agent_id"] for run in task["agent_runs"]} == {first["id"], second["id"]}

    calls = []

    def fake_send(snapshot, prompt, session_id=None, **_kwargs):
        calls.append((snapshot.id, prompt))
        return "抢单池唯一回复"

    monkeypatch.setattr(muse_direct_client, "send_message", fake_send)
    asyncio.run(muse_direct_runner.run_once())
    assert len(calls) == 1
    assert "抢单池视频任务" in calls[0][1]
    with SessionLocal() as db:
        stored = db.get(Agent, calls[0][0])
        assert stored.status == "idle" and stored.current_task_id is None
        task_row = db.get(Task, task["id"])
        assert task_row.status == "done" and task_row.assignee_agent_id in (first["id"], second["id"])


def test_proxy_environment_is_restored_after_direct_session(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://baseline:8080")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    with muse_direct_client._proxy_environment("http://127.0.0.1:7897"):
        assert os.environ["HTTP_PROXY"] == "http://127.0.0.1:7897"
        assert os.environ["HTTPS_PROXY"] == "http://127.0.0.1:7897"
    assert os.environ["HTTP_PROXY"] == "http://baseline:8080"
    assert "HTTPS_PROXY" not in os.environ


def test_normalize_cookies_handles_bare_json_header_and_jar():
    assert muse_direct_client.normalize_cookies("abc123token") == "hatch_sess=abc123token"
    assert muse_direct_client.normalize_cookies("Cookie: hatch_sess=s1; datr=d1") == "hatch_sess=s1; datr=d1"
    assert muse_direct_client.normalize_cookies('{"hatch_sess": "s2", "datr": "d2"}') == "hatch_sess=s2; datr=d2"
    editor_json = '[{"name": "hatch_sess", "value": "s3"}, {"name": "datr", "value": "d3"}]'
    assert muse_direct_client.normalize_cookies(editor_json) == "hatch_sess=s3; datr=d3"
    jar = "#HttpOnly_.muse.ai\tTRUE\t/\tTRUE\t0\thatch_sess\ts4\n"
    assert muse_direct_client.normalize_cookies(jar) == "hatch_sess=s4"


def test_post_message_closes_running_run_not_newer_queued_run(client, admin_headers, agent_factory):
    from app.core.db import SessionLocal
    from app.models import Agent, AgentRun
    from app.schemas.bridge import AgentMessageIn
    from app.services import bridge_service

    agent = agent_factory(transport="muse_direct", muse_cookie="hatch_sess=test-close-order")
    ch = client.post("/api/channels", headers=admin_headers, json={"slug": f"order-{uuid.uuid4().hex[:6]}", "name": "order"}).json()["data"]
    client.post(f"/api/channels/{ch['id']}/members", headers=admin_headers, json={"agent_id": agent["id"]})
    m1 = client.post(f"/api/channels/{ch['id']}/messages", headers=admin_headers, json={"content": f"@{agent['handle']} first"}).json()["data"]
    m2 = client.post(f"/api/channels/{ch['id']}/messages", headers=admin_headers, json={"content": f"@{agent['handle']} second"}).json()["data"]
    with SessionLocal() as db:
        runs = db.query(AgentRun).filter(AgentRun.agent_id == agent["id"], AgentRun.channel_id == ch["id"]).order_by(AgentRun.id.asc()).all()
        assert len(runs) == 2
        r_running, r_queued = runs[0], runs[1]
        r_running.status = "running"
        db.commit()
        ag = db.get(Agent, agent["id"])
        bridge_service.post_message(db, ag, ch["id"], AgentMessageIn(content="first reply"), run_id=r_running.id)
        db.refresh(r_running)
        db.refresh(r_queued)
        assert r_running.status == "done"
        assert r_queued.status == "queued"
        assert m1["id"] != m2["id"]
