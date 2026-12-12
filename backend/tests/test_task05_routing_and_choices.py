"""Task card #5: single-target routing, message metadata, choices and proactive pushes."""

import json
import uuid

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Agent, Message
from app.services import muse_direct_client, muse_direct_runner


def _data(response):
    assert set(response.json()) == {"data"}, response.text
    return response.json()["data"]


def _channel(client, headers):
    slug = f"route-{uuid.uuid4().hex[:8]}"
    response = client.post(
        "/api/channels", json={"slug": slug, "name": f"#{slug}", "topic": "test"}, headers=headers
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


def _post(client, headers, channel_id, content, **extra):
    response = client.post(
        f"/api/channels/{channel_id}/messages", json={"content": content, **extra}, headers=headers
    )
    assert response.status_code == 201, response.text
    return _data(response)


def _direct(agent_factory, name):
    return agent_factory(handle=name, display_name=name, transport="muse_direct", muse_cookie="hatch_sess=x")


def test_plain_chat_without_mention_triggers_one_agent(client, admin_headers, agent_factory):
    first = _direct(agent_factory, f"alpha-{uuid.uuid4().hex[:6]}")
    second = _direct(agent_factory, f"beta-{uuid.uuid4().hex[:6]}")
    channel = _channel(client, admin_headers)
    _member(client, admin_headers, channel["id"], first["id"])
    _member(client, admin_headers, channel["id"], second["id"])
    data = _post(client, admin_headers, channel["id"], "普通群聊消息，没有点名")
    assert len(data["triggered_agent_ids"]) == 1


def test_discuss_mode_can_trigger_two_agents(client, admin_headers, agent_factory):
    first = _direct(agent_factory, f"gamma-{uuid.uuid4().hex[:6]}")
    second = _direct(agent_factory, f"delta-{uuid.uuid4().hex[:6]}")
    channel = _channel(client, admin_headers)
    _member(client, admin_headers, channel["id"], first["id"])
    _member(client, admin_headers, channel["id"], second["id"])
    data = _post(client, admin_headers, channel["id"], "请讨论并给出结论", dispatch_mode="discuss")
    assert len(data["triggered_agent_ids"]) == 2


def test_choose_updates_selected_and_replies_to_original_agent(client, admin_headers, agent_factory):
    agent = _direct(agent_factory, f"chooser-{uuid.uuid4().hex[:6]}")
    channel = _channel(client, admin_headers)
    _member(client, admin_headers, channel["id"], agent["id"])
    with SessionLocal() as db:
        message = Message(
            channel_id=channel["id"], sender_type="agent", sender_id=agent["id"],
            sender_name=agent["handle"], msg_type="chat", content="请选择",
            mentions_json="[]", hop_count=0,
            meta_json=json.dumps({"choices": [{"id": "widget-1", "options": ["是", "否"], "selected": None}]}),
        )
        db.add(message)
        db.commit()
        message_id = message.id
    response = client.post(
        f"/api/messages/{message_id}/choose", json={"widget_id": "widget-1", "option": "是"}, headers=admin_headers
    )
    assert response.status_code == 200, response.text
    updated = _data(response)
    assert updated["meta"]["choices"][0]["selected"] == "是"
    messages = _data(client.get(f"/api/channels/{channel['id']}/messages", headers=admin_headers))["items"]
    assert any(item["content"] == f"@{agent['handle']} 是" for item in messages)


def test_choose_rejects_unknown_option_and_widget(client, admin_headers, agent_factory):
    agent = _direct(agent_factory, f"chooser-bad-{uuid.uuid4().hex[:6]}")
    channel = _channel(client, admin_headers)
    _member(client, admin_headers, channel["id"], agent["id"])
    with SessionLocal() as db:
        message = Message(
            channel_id=channel["id"], sender_type="agent", sender_id=agent["id"],
            sender_name=agent["handle"], msg_type="chat", content="请选择",
            mentions_json="[]", hop_count=0,
            meta_json=json.dumps({"choices": [{"id": "w-1", "options": ["A"], "selected": None}]}),
        )
        db.add(message)
        db.commit()
        message_id = message.id
    bad_option = client.post(
        f"/api/messages/{message_id}/choose", json={"widget_id": "w-1", "option": "B"}, headers=admin_headers
    )
    bad_widget = client.post(
        f"/api/messages/{message_id}/choose", json={"widget_id": "missing", "option": "A"}, headers=admin_headers
    )
    assert bad_option.status_code == 409
    assert bad_widget.status_code == 404


def test_proactive_first_sync_only_aligns_cursor(client, admin_headers, agent_factory, monkeypatch):
    agent = _direct(agent_factory, f"push-first-{uuid.uuid4().hex[:6]}")
    channel = _channel(client, admin_headers)
    _member(client, admin_headers, channel["id"], agent["id"])
    with SessionLocal() as db:
        row = db.get(Agent, agent["id"])
        row.last_seen_seq = 0
        db.commit()
    monkeypatch.setattr(muse_direct_client, "list_chat_events", lambda *_a, **_k: [{"seq": 9}])
    changed, ids = muse_direct_runner._proactive_agent(agent["id"])
    assert changed is False and ids == []
    with SessionLocal() as db:
        assert db.get(Agent, agent["id"]).last_seen_seq == 9


def test_proactive_push_writes_rich_message_and_advances_cursor(client, admin_headers, agent_factory, monkeypatch):
    agent = _direct(agent_factory, f"push-rich-{uuid.uuid4().hex[:6]}")
    channel = _channel(client, admin_headers)
    _member(client, admin_headers, channel["id"], agent["id"])
    with SessionLocal() as db:
        row = db.get(Agent, agent["id"])
        row.last_seen_seq = 5
        db.commit()
    events = [{"seq": 6}, {"seq": 7}]
    monkeypatch.setattr(muse_direct_client, "list_chat_events", lambda *_a, **_k: events)
    monkeypatch.setattr(
        muse_direct_client, "rich_message",
        lambda event: {"text": f"推送 {event['seq']}", "choices": [{"id": "w", "options": ["好"], "selected": None}],
                       "files": [], "push": event["seq"] == 6, "final": True, "seq": event["seq"]},
    )
    changed, ids = muse_direct_runner._proactive_agent(agent["id"])
    assert changed is False and len(ids) == 1
    with SessionLocal() as db:
        stored = db.get(Message, ids[0])
        assert stored.meta["choices"][0]["options"] == ["好"]
        assert db.get(Agent, agent["id"]).last_seen_seq == 7
