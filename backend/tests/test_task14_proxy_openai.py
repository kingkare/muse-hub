"""Task card #14: hot proxy, encrypted OpenAI key and /v1 facade."""

import json

from app.core.db import SessionLocal
from app.models import AppSetting
from app.services import muse_direct_client, notification_service


def _muse_agent(agent_factory):
    return agent_factory(transport="muse_direct", muse_cookie="session=test-cookie")


def test_settings_proxy_validation(client, admin_headers):
    ok = client.put("/api/settings", headers=admin_headers,
                    json={"default_proxy": "socks5://127.0.0.1:1080"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["data"]["default_proxy"] == "socks5://127.0.0.1:1080"
    bad = client.put("/api/settings", headers=admin_headers,
                     json={"default_proxy": "ftp://127.0.0.1:21"})
    assert bad.status_code == 400
    cleared = client.put("/api/settings", headers=admin_headers, json={"default_proxy": ""})
    assert cleared.status_code == 200
    assert cleared.json()["data"]["default_proxy"] == ""


def test_rotate_key_is_encrypted_and_masked(client, admin_headers):
    rotated = client.post("/api/settings/rotate-api-key", headers=admin_headers)
    assert rotated.status_code == 200, rotated.text
    token = rotated.json()["data"]["openai_api_key"]
    assert token.startswith("sk-muse-")
    preview = client.get("/api/settings", headers=admin_headers).json()["data"]
    assert preview["openai_api_key"] == "sk-muse-***"
    with SessionLocal() as db:
        row = db.get(AppSetting, "notifications")
        assert row is not None
        assert token not in row.value_json
        assert "openai_api_key_enc" in json.loads(row.value_json)


def test_openai_models_requires_and_accepts_key(client, admin_headers, agent_factory, monkeypatch):
    agent = _muse_agent(agent_factory)
    token = client.post("/api/settings/rotate-api-key", headers=admin_headers).json()["data"]["openai_api_key"]
    wrong = client.get("/v1/models", headers={"Authorization": "Bearer wrong"})
    assert wrong.status_code == 401
    models = client.get("/v1/models", headers={"Authorization": f"Bearer {token}"})
    assert models.status_code == 200, models.text
    ids = [row["id"] for row in models.json()["data"]]
    assert "muse-pool" in ids
    assert f"muse:{agent['handle']}" in ids
    monkeypatch.setattr(notification_service, "get_settings",
                        lambda db: {"openai_api_key": "", "default_proxy": ""})
    missing = client.get("/v1/models", headers={"Authorization": f"Bearer {token}"})
    assert missing.status_code == 503


def test_chat_completion_direct_and_stream(client, admin_headers, agent_factory, monkeypatch):
    agent = _muse_agent(agent_factory)
    token = client.post("/api/settings/rotate-api-key", headers=admin_headers).json()["data"]["openai_api_key"]
    headers = {"Authorization": f"Bearer {token}"}
    calls = []

    def fake_send(muse_agent, text, session_id=None, **kwargs):
        calls.append((muse_agent.handle, text))
        return {"text": "你好，来自 Muse"}

    monkeypatch.setattr(muse_direct_client, "send_message_rich", fake_send)
    payload = {"model": f"muse:{agent['handle']}",
               "messages": [{"role": "user", "content": "请汇报进度"}]}
    completed = client.post("/v1/chat/completions", headers=headers, json=payload)
    assert completed.status_code == 200, completed.text
    body = completed.json()
    assert body["object"] == "chat.completion"
    assert body["choices"][0]["message"]["content"] == "你好，来自 Muse"
    assert calls and calls[0][0] == agent["handle"]
    streamed = client.post("/v1/chat/completions", headers=headers,
                           json={**payload, "stream": True})
    assert streamed.status_code == 200
    assert "data: " in streamed.text
    assert "data: [DONE]" in streamed.text
    assert "你好，来自 Muse" in streamed.text


def test_openai_rejects_unknown_model(client, admin_headers):
    token = client.post("/api/settings/rotate-api-key", headers=admin_headers).json()["data"]["openai_api_key"]
    response = client.post(
        "/v1/chat/completions", headers={"Authorization": f"Bearer {token}"},
        json={"model": "gpt-4o", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert response.status_code == 400
    assert "不支持的模型" in response.json()["detail"]


def test_rotate_api_key_requires_admin(client):
    response = client.post("/api/settings/rotate-api-key")
    assert response.status_code == 401
