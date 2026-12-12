"""Task card #11: structured channel memory."""

import uuid

from app.models import Message
from app.services import context_service


def _channel(client, headers):
    slug = f"ctx-{uuid.uuid4().hex[:8]}"
    response = client.post("/api/channels", headers=headers, json={"slug": slug, "name": slug})
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _message(sender_type="human", msg_type="chat", content="", sender_name="Alice"):
    return Message(channel_id=1, sender_type=sender_type, sender_name=sender_name,
                   msg_type=msg_type, content=content)


def test_summary_filters_noise_and_bounds_length():
    messages = [
        _message(sender_type="system", content="系统通知：任务已创建"),
        _message(msg_type="secret_receipt", content="🔒 加密投递 secret"),
        _message(content="？"),
        _message(content="好的"),
        _message(content="我们完成了登录页开发，产物文件 app/login.py，请继续联调。"),
        _message(content="我们完成了登录页开发，产物文件 app/login.py，请继续联调。"),
        _message(content="[[hatch_widget:abc123]] 下一步完善错误处理。"),
    ]
    summary = context_service._summary_content(messages)
    assert summary.startswith("### 阶段要点")
    assert "系统通知" not in summary
    assert "secret" not in summary
    assert "登录页" in summary
    assert "app/login.py" in summary
    assert len(summary) <= 450


def test_context_item_can_be_edited(client, admin_headers):
    channel = _channel(client, admin_headers)
    created = client.post(
        f"/api/channels/{channel['id']}/context", headers=admin_headers,
        json={"kind": "decision", "content": "旧决定", "thread_id": 1},
    )
    assert created.status_code == 201, created.text
    item_id = created.json()["data"]["id"]
    response = client.patch(
        f"/api/channels/{channel['id']}/context/{item_id}", headers=admin_headers,
        json={"kind": "fact", "content": "新事实内容"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["kind"] == "fact"
    assert response.json()["data"]["content"] == "新事实内容"


def test_summarize_even_with_short_history_and_list_history(client, admin_headers):
    channel = _channel(client, admin_headers)
    for index in range(3):
        response = client.post(
            f"/api/channels/{channel['id']}/messages", headers=admin_headers,
            json={"content": f"第{index}步完成登录模块并生成 artifact-{index}.py"},
        )
        assert response.status_code == 201, response.text
    first = client.post(f"/api/channels/{channel['id']}/context/summarize",
                        headers=admin_headers, json={})
    assert first.status_code == 200, first.text
    assert first.json()["data"]["kind"] == "thread_summary"
    assert "### 阶段要点" in first.json()["data"]["content"]
    second = client.post(f"/api/channels/{channel['id']}/context/summarize",
                         headers=admin_headers, json={})
    assert second.status_code == 200, second.text
    history = client.get(f"/api/channels/{channel['id']}/context/history",
                         headers=admin_headers)
    assert history.status_code == 200, history.text
    payload = history.json()["data"]
    assert payload["total"] == 2
    assert payload["items"][0]["id"] == second.json()["data"]["id"]
    bundle = client.get(f"/api/channels/{channel['id']}/context", headers=admin_headers)
    assert bundle.json()["data"]["summary"]["id"] == second.json()["data"]["id"]


def test_summarize_rejects_empty_channel(client, admin_headers):
    channel = _channel(client, admin_headers)
    response = client.post(f"/api/channels/{channel['id']}/context/summarize",
                           headers=admin_headers, json={})
    assert response.status_code == 409
    assert "暂无消息" in response.json()["detail"]


def test_context_patch_rejects_invalid_content_and_kind(client, admin_headers):
    channel = _channel(client, admin_headers)
    created = client.post(
        f"/api/channels/{channel['id']}/context", headers=admin_headers,
        json={"kind": "decision", "content": "原始", "thread_id": 1},
    )
    item_id = created.json()["data"]["id"]
    too_long = client.patch(
        f"/api/channels/{channel['id']}/context/{item_id}", headers=admin_headers,
        json={"content": "x" * 2001},
    )
    assert too_long.status_code == 422
    bad_kind = client.patch(
        f"/api/channels/{channel['id']}/context/{item_id}", headers=admin_headers,
        json={"kind": "open_question"},
    )
    assert bad_kind.status_code == 422
