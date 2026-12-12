"""Scheduled reminder destination routing and proactive channel validation."""

import uuid

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Agent, Channel, Message
from app.services.muse_direct_runner import _proactive_channel


def _channel(client, headers, prefix="dest"):
    slug = f"{prefix}-{uuid.uuid4().hex[:8]}"
    response = client.post("/api/channels", headers=headers, json={"slug": slug, "name": slug})
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _job(client, headers, channel_id, title, **extra):
    payload = {"channel_id": channel_id, "title": title, "prompt": "提醒内容",
               "delay_seconds": 30, **extra}
    response = client.post("/api/scheduled-jobs", headers=headers, json=payload)
    return response


def _run(client, headers, job_id):
    response = client.post(f"/api/scheduled-jobs/{job_id}/run-now", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _message_for(job_id):
    with SessionLocal() as db:
        messages = db.scalars(select(Message).order_by(Message.id.desc()).limit(20)).all()
    return next((m for m in messages if (m.meta or {}).get("scheduled_job_id") == job_id), None)


def test_dm_destination_delivers_to_agent_dm(client, admin_headers, agent_factory):
    source = _channel(client, admin_headers)
    agent = agent_factory()
    title = f"私聊提醒-{uuid.uuid4().hex[:6]}"
    created = _job(client, admin_headers, source["id"], title,
                   target_agent_id=agent["id"], destination_type="dm")
    assert created.status_code == 201, created.text
    assert created.json()["data"]["destination_type"] == "dm"
    _run(client, admin_headers, created.json()["data"]["id"])
    message = _message_for(created.json()["data"]["id"])
    assert message is not None and message.channel_id != source["id"]
    with SessionLocal() as db:
        channel = db.get(Channel, message.channel_id)
        assert channel.channel_type == "dm"
        assert channel.dm_agent_id == agent["id"]


def test_group_destination_delivers_to_selected_group(client, admin_headers, agent_factory):
    source = _channel(client, admin_headers)
    target = _channel(client, admin_headers)
    agent = agent_factory()
    joined = client.post(f"/api/channels/{target['id']}/members", headers=admin_headers,
                         json={"agent_id": agent["id"]})
    assert joined.status_code == 201, joined.text
    title = f"群聊提醒-{uuid.uuid4().hex[:6]}"
    created = _job(client, admin_headers, source["id"], title,
                   target_agent_id=agent["id"], destination_type="group",
                   destination_channel_id=target["id"])
    assert created.status_code == 201, created.text
    assert created.json()["data"]["destination_channel_id"] == target["id"]
    _run(client, admin_headers, created.json()["data"]["id"])
    assert _message_for(created.json()["data"]["id"]).channel_id == target["id"]


def test_destination_validation_rejects_incomplete_or_foreign_group(client, admin_headers,
                                                                   agent_factory):
    source = _channel(client, admin_headers)
    target = _channel(client, admin_headers)
    outsider = agent_factory()
    missing = _job(client, admin_headers, source["id"], "无群聊", destination_type="group")
    assert missing.status_code == 400
    not_member = _job(client, admin_headers, source["id"], "非成员", target_agent_id=outsider["id"],
                      destination_type="group", destination_channel_id=target["id"])
    assert not_member.status_code == 400
    no_agent = _job(client, admin_headers, source["id"], "无私聊对象", destination_type="dm")
    assert no_agent.status_code == 400


def test_agent_selected_target_requires_membership(client, admin_headers, agent_factory):
    agent = agent_factory()
    group = _channel(client, admin_headers)
    path = f"/api/agents/{agent['id']}"
    no_channel = client.patch(path, headers=admin_headers, json={"proactive_target": "selected"})
    assert no_channel.status_code == 400
    not_member = client.patch(path, headers=admin_headers,
                              json={"proactive_target": "selected",
                                    "proactive_channel_id": group["id"]})
    assert not_member.status_code == 400
    joined = client.post(f"/api/channels/{group['id']}/members", headers=admin_headers,
                         json={"agent_id": agent["id"]})
    assert joined.status_code == 201, joined.text
    updated = client.patch(path, headers=admin_headers,
                           json={"proactive_target": "selected",
                                 "proactive_channel_id": group["id"]})
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["proactive_channel_id"] == group["id"]
    with SessionLocal() as db:
        resolved = _proactive_channel(db, db.get(Agent, agent["id"]))
        assert resolved is not None and resolved.id == group["id"]
