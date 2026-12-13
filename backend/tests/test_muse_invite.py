"""Tests for Muse native invite-code access."""

from app.services import muse_direct_client

SAMPLE = {
    "invite_state": "ELIGIBLE",
    "code": "LRJT19",
    "invite_link": "https://muse.ai/join",
    "max_uses": 30,
    "use_count": 0,
    "share_text": "Check out Muse.\n\nCode: LRJT19\nhttps://muse.ai/join",
    "title": "Invite friends and get additional usage",
    "subtitle": "30 uses left.",
    "has_redeemed_invite_code": True,
    "reward": None,
}


def _direct_agent(agent_factory):
    return agent_factory(transport="muse_direct", muse_cookie="hatch_sess=test-session", model_id=None)


def test_normalize_invite_derives_remaining_uses():
    normalized = muse_direct_client.normalize_invite({**SAMPLE, "uses_remaining": None})
    assert normalized["code"] == "LRJT19"
    assert normalized["uses_remaining"] == 30
    assert normalized["share_text"].startswith("Check out Muse.")


def test_muse_invite_route_returns_native_code(client, admin_headers, agent_factory, monkeypatch):
    agent = _direct_agent(agent_factory)
    monkeypatch.setattr(
        muse_direct_client, "fetch_invite", lambda _agent, generate=False: muse_direct_client.normalize_invite(SAMPLE)
    )
    response = client.get(f"/api/agents/{agent['id']}/muse-invite", headers=admin_headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["code"] == "LRJT19"
    assert data["max_uses"] == 30
    assert data["uses_remaining"] == 30
    assert data["has_redeemed_invite_code"] is True


def test_generate_muse_invite_calls_generation(client, admin_headers, agent_factory, monkeypatch):
    agent = _direct_agent(agent_factory)
    calls = []

    def fake(_agent, generate=False):
        calls.append(generate)
        return SAMPLE

    monkeypatch.setattr(muse_direct_client, "fetch_invite", fake)
    response = client.post(f"/api/agents/{agent['id']}/muse-invite/generate", headers=admin_headers)
    assert response.status_code == 200, response.text
    assert calls == [True]


def test_muse_invite_route_rejects_non_direct_agent(client, admin_headers, agent_factory):
    agent = agent_factory()
    response = client.get(f"/api/agents/{agent['id']}/muse-invite", headers=admin_headers)
    assert response.status_code == 409
    assert "Muse 直连" in response.json()["detail"]


def test_muse_invite_bulk_returns_rows_for_direct_agents(client, admin_headers, agent_factory, monkeypatch):
    first = _direct_agent(agent_factory)
    second = _direct_agent(agent_factory)
    agent_factory()
    monkeypatch.setattr(muse_direct_client, "fetch_invite", lambda _agent, generate=False: SAMPLE)
    response = client.get("/api/agents/muse-invites", headers=admin_headers)
    assert response.status_code == 200, response.text
    rows = response.json()["data"]
    created = [row for row in rows if row["agent_id"] in {first["id"], second["id"]}]
    assert {row["agent_id"] for row in created} == {first["id"], second["id"]}
    assert all(row["ok"] and row["error_code"] is None for row in created)
    assert created[0]["invite"]["code"] == "LRJT19"


def test_muse_invite_bulk_keeps_cookie_failure_per_account(client, admin_headers, agent_factory, monkeypatch):
    expired_agent = _direct_agent(agent_factory)
    expired_id = expired_agent["id"]

    def expired(_agent, generate=False):
        raise muse_direct_client.MuseAuthError("expired")

    monkeypatch.setattr(muse_direct_client, "fetch_invite", expired)
    response = client.get("/api/agents/muse-invites", headers=admin_headers)
    assert response.status_code == 200, response.text
    row = next(item for item in response.json()["data"] if item["agent_id"] == expired_id)
    assert row["ok"] is False
    assert row["error_code"] == "cookie_expired"
    assert row["invite"] is None
