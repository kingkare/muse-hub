"""Task contract, idempotent creation and append-only event tests."""

import uuid

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Message, TaskEvent


def _data(response):
    """Return the success payload or fail with the raw response."""
    assert response.status_code in (200, 201), response.text
    return response.json()["data"]


def _channel(client, headers):
    slug = f"contract-{uuid.uuid4().hex[:10]}"
    response = client.post(
        "/api/channels",
        json={"slug": slug, "name": slug, "topic": "contract", "max_hops": 3},
        headers=headers,
    )
    return _data(response)


def _payload(channel_id, key):
    return {
        "channel_id": channel_id,
        "title": "契约任务",
        "instruction": "输出验收报告",
        "expected_output": "一份 markdown 验收报告",
        "acceptance_criteria": ["包含测试命令", "包含结果截图"],
        "idempotency_key": key,
        "priority": "high",
    }


def test_task_contract_and_created_event_are_persisted(client, admin_headers):
    channel = _channel(client, admin_headers)
    response = client.post(
        "/api/tasks", json=_payload(channel["id"], "contract-1"), headers=admin_headers
    )
    task = _data(response)
    assert response.status_code == 201
    assert task["expected_output"] == "一份 markdown 验收报告"
    assert task["acceptance_criteria"] == ["包含测试命令", "包含结果截图"]
    assert [event["event_type"] for event in task["events"]] == ["created"]
    assert task["events"][0]["actor"] == "admin"
    assert task["events"][0]["detail"]["required_tags"] == []


def test_patch_appends_status_event(client, admin_headers):
    channel = _channel(client, admin_headers)
    task = _data(client.post(
        "/api/tasks", json=_payload(channel["id"], "contract-2"), headers=admin_headers
    ))
    response = client.patch(
        f"/api/tasks/{task['id']}", json={"status": "running"}, headers=admin_headers
    )
    detail = _data(response)
    assert detail["status"] == "running"
    assert [event["event_type"] for event in detail["events"]] == ["created", "status_changed"]
    assert detail["events"][-1]["detail"] == {
        "from": ["pending"], "to": "running", "reason": "patch",
    }


def test_idempotent_create_replays_without_duplicates(client, admin_headers):
    channel = _channel(client, admin_headers)
    first = client.post(
        "/api/tasks", json=_payload(channel["id"], "same-key"), headers=admin_headers
    )
    second = client.post(
        "/api/tasks", json=_payload(channel["id"], "same-key"), headers=admin_headers
    )
    assert first.status_code == 201
    assert second.status_code == 200
    assert _data(first)["id"] == _data(second)["id"]
    with SessionLocal() as db:
        task_id = _data(first)["id"]
        events = list(db.scalars(select(TaskEvent).where(TaskEvent.task_id == task_id)).all())
        cards = list(db.scalars(select(Message).where(Message.task_id == task_id)).all())
        assert len(events) == 1
        assert len(cards) == 1


def test_idempotency_key_is_scoped_to_channel(client, admin_headers):
    channel_a = _channel(client, admin_headers)
    channel_b = _channel(client, admin_headers)
    first = _data(client.post(
        "/api/tasks", json=_payload(channel_a["id"], "shared-key"), headers=admin_headers
    ))
    second = _data(client.post(
        "/api/tasks", json=_payload(channel_b["id"], "shared-key"), headers=admin_headers
    ))
    assert first["id"] != second["id"]


def test_invalid_idempotency_key_returns_422(client, admin_headers):
    channel = _channel(client, admin_headers)
    payload = _payload(channel["id"], "bad key!")
    response = client.post("/api/tasks", json=payload, headers=admin_headers)
    assert response.status_code == 422
    assert "detail" in response.json()
