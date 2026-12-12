"""Task card #7: one-shot secret dispatch, channel operations and prompt preview."""

import uuid

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Channel, Message


def _data(response):
    assert set(response.json()) == {"data"}, response.text
    return response.json()["data"]


def _agent_headers(agent):
    return {"Authorization": f"Bearer {agent['agent_token']}"}


def _handshake(client, agent):
    response = client.post("/api/agent-bridge/handshake", json={"greeting": "ready"}, headers=_agent_headers(agent))
    assert response.status_code == 200, response.text
    return _data(response)


def _channel(client, headers):
    slug = f"secret-{uuid.uuid4().hex[:8]}"
    response = client.post(
        "/api/channels", json={"slug": slug, "name": f"#{slug}", "topic": "secret"}, headers=headers
    )
    assert response.status_code == 201, response.text
    return _data(response)


def _member(client, headers, channel_id, agent_id):
    response = client.post(
        f"/api/channels/{channel_id}/members",
        json={"agent_id": agent_id, "auto_reply": True},
        headers=headers,
    )
    assert response.status_code == 201, response.text


def test_secret_dispatch_is_one_shot_masked_and_never_persisted(client, admin_headers, agent_factory):
    agent = agent_factory(transport="external_poll")
    _handshake(client, agent)
    channel = _channel(client, admin_headers)
    secret = "super-secret-123"
    response = client.post(
        f"/api/channels/{channel['id']}/secret-dispatch",
        json={"target_agent_id": agent["id"], "label": "邮箱", "account": "demo.user@example.com", "secret": secret},
        headers=admin_headers,
    )
    assert response.status_code == 201, response.text
    assert secret not in response.text
    receipt = _data(response)
    assert receipt["msg_type"] == "secret_receipt"
    assert receipt["meta"]["secret_receipt"]["masked_account"] == "dem***@example.com"
    with SessionLocal() as db:
        stored = db.get(Message, receipt["id"])
        assert secret not in (stored.content or "")
        assert "secret" not in stored.meta
    poll = _data(client.get("/api/agent-bridge/poll", params={"timeout": 0}, headers=_agent_headers(agent)))
    assert poll["secrets"][0]["secret"] == secret
    second = _data(client.get("/api/agent-bridge/poll", params={"timeout": 0}, headers=_agent_headers(agent)))
    assert second["secrets"] == []


def test_secret_dispatch_rejects_missing_target_without_leak(client, admin_headers):
    channel = _channel(client, admin_headers)
    response = client.post(
        f"/api/channels/{channel['id']}/secret-dispatch",
        json={"target_agent_id": 999999, "label": "验证码", "secret": "never-leak-me"},
        headers=admin_headers,
    )
    assert response.status_code == 404
    assert "never-leak-me" not in response.text


def test_prompt_preview_uses_real_assembly(client, admin_headers, agent_factory):
    agent = agent_factory(
        transport="muse_direct", muse_cookie="hatch_sess=x", system_prompt="Only answer in haiku."
    )
    channel = _channel(client, admin_headers)
    _member(client, admin_headers, channel["id"], agent["id"])
    response = client.get(
        f"/api/agents/{agent['id']}/prompt-preview",
        params={"channel_id": channel["id"]},
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    prompt = _data(response)["prompt"]
    assert agent["handle"] in prompt and "Only answer in haiku." in prompt


def test_general_channel_is_protected_but_custom_channel_can_be_deleted(client, admin_headers):
    with SessionLocal() as db:
        general_id = db.scalar(select(Channel.id).where(Channel.slug == "general"))
    blocked = client.delete(f"/api/channels/{general_id}", headers=admin_headers)
    assert blocked.status_code == 409
    channel = _channel(client, admin_headers)
    deleted = client.delete(f"/api/channels/{channel['id']}", headers=admin_headers)
    assert deleted.status_code == 200, deleted.text
    assert client.get(f"/api/channels/{channel['id']}", headers=admin_headers).status_code == 404


def test_clear_messages_removes_history(client, admin_headers):
    channel = _channel(client, admin_headers)
    created = client.post(
        f"/api/channels/{channel['id']}/messages", json={"content": "清理我"}, headers=admin_headers
    )
    assert created.status_code == 201
    response = client.post(f"/api/channels/{channel['id']}/clear-messages", json={}, headers=admin_headers)
    assert response.status_code == 200, response.text
    assert _data(response)["deleted"] >= 1
    messages = _data(client.get(f"/api/channels/{channel['id']}/messages", headers=admin_headers))
    assert messages["items"] == [] and messages["total"] == 0


def test_member_auto_reply_can_be_toggled(client, admin_headers, agent_factory):
    agent = agent_factory(transport="external_mcp")
    channel = _channel(client, admin_headers)
    _member(client, admin_headers, channel["id"], agent["id"])
    response = client.patch(
        f"/api/channels/{channel['id']}/members/{agent['id']}",
        json={"auto_reply": False},
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    assert _data(response)["auto_reply"] is False
