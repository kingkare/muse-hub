"""Task card #10: cursor pagination, progress, VM, settings, export."""

import uuid

from app.services import muse_direct_client


def _channel(client, headers):
    """Create a unique group channel for pagination/export tests."""
    slug = f"page-{uuid.uuid4().hex[:8]}"
    response = client.post("/api/channels", headers=headers, json={"slug": slug, "name": slug})
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _seed_messages(client, headers, count=8):
    """Seed a channel with sequential human messages and return ids."""
    channel = _channel(client, headers)
    ids = []
    for index in range(count):
        response = client.post(
            f"/api/channels/{channel['id']}/messages",
            headers=headers,
            json={"content": f"message-{index}"},
        )
        assert response.status_code == 201, response.text
        ids.append(response.json()["data"]["id"])
    return channel, ids


def test_latest_page_returns_newest_three_ascending(client, admin_headers):
    channel, ids = _seed_messages(client, admin_headers)
    response = client.get(
        f"/api/channels/{channel['id']}/messages", params={"page_size": 3}, headers=admin_headers
    )
    data = response.json()["data"]
    assert [item["id"] for item in data["items"]] == ids[-3:]
    assert data["has_more"] is True
    assert data["total"] == 8


def test_before_id_walks_backwards_with_has_more(client, admin_headers):
    channel, ids = _seed_messages(client, admin_headers)
    latest = client.get(
        f"/api/channels/{channel['id']}/messages", params={"page_size": 3}, headers=admin_headers
    ).json()["data"]["items"]
    response = client.get(
        f"/api/channels/{channel['id']}/messages",
        params={"page_size": 3, "before_id": latest[0]["id"]},
        headers=admin_headers,
    )
    data = response.json()["data"]
    assert [item["id"] for item in data["items"]] == ids[-6:-3]
    assert data["has_more"] is True
    older = client.get(
        f"/api/channels/{channel['id']}/messages",
        params={"page_size": 3, "before_id": data["items"][0]["id"]},
        headers=admin_headers,
    ).json()["data"]
    assert [item["id"] for item in older["items"]] == ids[:-6]
    assert older["has_more"] is False


def test_after_id_takes_priority_over_before_id(client, admin_headers):
    channel, ids = _seed_messages(client, admin_headers)
    response = client.get(
        f"/api/channels/{channel['id']}/messages",
        params={"page_size": 100, "after_id": ids[1], "before_id": ids[2]},
        headers=admin_headers,
    )
    data = response.json()["data"]
    assert [item["id"] for item in data["items"]] == ids[2:]


def test_after_id_reports_has_more(client, admin_headers):
    channel, ids = _seed_messages(client, admin_headers)
    data = client.get(
        f"/api/channels/{channel['id']}/messages",
        params={"page_size": 2, "after_id": ids[2]},
        headers=admin_headers,
    ).json()["data"]
    assert [item["id"] for item in data["items"]] == ids[3:5]
    assert data["has_more"] is True


def test_settings_masks_webhook_secret(client, admin_headers):
    response = client.put(
        "/api/settings",
        headers=admin_headers,
        json={"webhook_url": "https://open.feishu.cn/open-apis/bot/v2/hook/secret-token",
              "webhook_type": "feishu", "webhook_events": ["approval"]},
    )
    assert response.status_code == 200, response.text
    preview = client.get("/api/settings", headers=admin_headers).json()["data"]
    assert preview["webhook_url"] == "https://open.feishu.cn/***"
    assert "secret-token" not in preview["webhook_url"]
    assert preview["webhook_events"] == ["approval"]


def test_webhook_url_is_encrypted_at_rest(client, admin_headers):
    """The webhook URL must never be stored as plaintext in app_settings."""
    from app.core.db import SessionLocal
    from app.models import AppSetting

    client.put(
        "/api/settings",
        headers=admin_headers,
        json={"webhook_url": "https://example.com/hook/secret-token",
              "webhook_type": "generic"},
    )
    with SessionLocal() as db:
        raw = db.get(AppSetting, "notifications").value_json
    assert "secret-token" not in raw
    assert "webhook_url_enc" in raw


def test_settings_rejects_invalid_event_and_type(client, admin_headers):
    invalid_type = client.put(
        "/api/settings", headers=admin_headers, json={"webhook_type": "slack"}
    )
    invalid_event = client.put(
        "/api/settings", headers=admin_headers, json={"webhook_events": ["unknown"]}
    )
    assert invalid_type.status_code == 422
    assert invalid_event.status_code == 422


def test_test_webhook_reports_delivery(client, admin_headers, monkeypatch):
    from app.services import notification_service

    client.put(
        "/api/settings", headers=admin_headers,
        json={"webhook_url": "https://example.com/hook", "webhook_type": "generic"},
    )

    async def delivered(_config):
        return True

    monkeypatch.setattr(notification_service, "send_test_webhook", delivered)
    response = client.post("/api/settings/test-webhook", headers=admin_headers)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["delivered"] is True


def test_change_password_flow(client, admin_headers):
    old_password = "admin-test-password"
    new_password = "new-password-123"
    wrong = client.post(
        "/api/auth/change-password", headers=admin_headers,
        json={"old_password": "wrong-password", "new_password": new_password},
    )
    assert wrong.status_code == 400
    changed = client.post(
        "/api/auth/change-password", headers=admin_headers,
        json={"old_password": old_password, "new_password": new_password},
    )
    assert changed.status_code == 200, changed.text
    login = client.post("/api/auth/login", json={"username": "admin", "password": new_password})
    assert login.status_code == 200
    new_headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
    restored = client.post(
        "/api/auth/change-password", headers=new_headers,
        json={"old_password": new_password, "new_password": old_password},
    )
    assert restored.status_code == 200, restored.text


def test_change_password_rejects_short_new_password(client, admin_headers):
    response = client.post(
        "/api/auth/change-password", headers=admin_headers,
        json={"old_password": "admin-test-password", "new_password": "123"},
    )
    assert response.status_code == 422


def test_export_markdown_contains_attachment(client, admin_headers):
    channel = _channel(client, admin_headers)
    upload = client.post(
        "/api/media/upload", headers=admin_headers,
        files={"file": ("evidence.txt", b"hello-export", "text/plain")},
    )
    file_id = upload.json()["data"]["file_id"]
    client.post(
        f"/api/channels/{channel['id']}/messages", headers=admin_headers,
        json={"content": "export-body", "attachment_ids": [file_id]},
    )
    response = client.get(f"/api/channels/{channel['id']}/export", headers=admin_headers)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/markdown")
    assert f'filename="{channel["slug"]}.md"' in response.headers["content-disposition"]
    assert "export-body" in response.text
    assert "evidence.txt" in response.text


def test_export_accepts_query_token(client, admin_headers):
    channel = _channel(client, admin_headers)
    client.post(f"/api/channels/{channel['id']}/messages", headers=admin_headers,
                json={"content": "token-export"})
    token = admin_headers["Authorization"].split(" ", 1)[1]
    response = client.get(
        f"/api/channels/{channel['id']}/export", params={"token": token, "format": "markdown"}
    )
    assert response.status_code == 200
    assert "token-export" in response.text


def test_export_rejects_unknown_format(client, admin_headers):
    channel = _channel(client, admin_headers)
    response = client.get(
        f"/api/channels/{channel['id']}/export", params={"format": "pdf"}, headers=admin_headers
    )
    assert response.status_code == 400


def test_progress_text_maps_tool_and_search():
    assert muse_direct_client._progress_text({
        "event_name": "tool.call", "payload": {"tool": "python"}
    }) == "正在执行工具: python"
    assert muse_direct_client._progress_text({
        "event_name": "tool.start", "payload": {"query": "web search"}
    }) == "正在检索网页..."


def test_progress_emission_is_throttled():
    seen = []
    last = [0.0]
    event = {"event_name": "thinking", "payload": {}}
    muse_direct_client._emit_progress(event, seen.append, last)
    muse_direct_client._emit_progress(event, seen.append, last)
    assert seen == ["正在思考..."]
    last[0] -= 2.0
    muse_direct_client._emit_progress(event, seen.append, last)
    assert seen == ["正在思考...", "正在思考..."]


def test_send_message_rich_forwards_progress_callback(monkeypatch):
    seen = []

    def fake_send(_agent, _params, _scope, _timeout, use_pool, on_progress=None):
        assert use_pool is True
        on_progress("正在执行工具: python")
        return {"text": "ok", "choices": [], "files": [], "card": None, "seq": 1}

    monkeypatch.setattr(muse_direct_client, "_send_rich_once", fake_send)
    rich = muse_direct_client.send_message_rich(object(), "hello", on_progress=seen.append)
    assert rich["text"] == "ok"
    assert seen == ["正在执行工具: python"]
