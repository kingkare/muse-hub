"""Tests for Reading a direct Muse account's remaining allowance."""

from app.services import muse_direct_client

SAMPLE = {
    "subscriptionType": "FREE",
    "tier": {"tierId": "hatch_free", "name": "Muse 免费版", "tierCode": "HATCH_FREE", "isPaid": False, "rank": 0},
    "usage": {"state": "METERED", "percentUsed": 1, "resetsAt": 1797472137, "quotaStatus": "SUFFICIENT"},
    "statusSubtitle": "周限额重置时间：12月17日",
    "usageRowLabel": "免费版",
    "usageRowValueLabel": "已使用 1%",
    "topupBalance": 40000000,
    "topupTotal": 40000000,
    "topupRowLabel": "额外的使用额度",
    "topupRowValueLabel": "已使用 0%（剩余 10 亿个词元）",
    "entryPointCtaLabel": "升级",
}


def _direct_agent(agent_factory):
    return agent_factory(transport="muse_direct", muse_cookie="hatch_sess=test-session", model_id=None)


def test_parse_subscription_action_extracts_usage():
    text = '0:{"a":"$@1","q":"","i":false}\n1:' + __import__("json").dumps(
        {"success": True, "subscription": SAMPLE}, ensure_ascii=False
    )
    parsed = muse_direct_client._parse_subscription_action(text)
    assert parsed["usage"]["percentUsed"] == 1
    assert parsed["topupBalance"] == 40000000


def test_muse_quota_route_returns_normalized_allowance(client, admin_headers, agent_factory, monkeypatch):
    agent = _direct_agent(agent_factory)
    monkeypatch.setattr(muse_direct_client, "fetch_subscription", lambda _agent: SAMPLE)
    response = client.get(f"/api/agents/{agent['id']}/muse-quota", headers=admin_headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["tier_name"] == "Muse 免费版"
    assert data["percent_used"] == 1
    assert data["resets_at"] == 1797472137
    assert data["topup_balance"] == 40000000
    assert data["topup_row_value_label"].startswith("已使用 0%")


def test_muse_quota_route_rejects_non_direct_agent(client, admin_headers, agent_factory):
    agent = agent_factory()
    response = client.get(f"/api/agents/{agent['id']}/muse-quota", headers=admin_headers)
    assert response.status_code == 409
    assert "Muse 直连" in response.json()["detail"]


def test_muse_quota_route_maps_expired_cookie(client, admin_headers, agent_factory, monkeypatch):
    agent = _direct_agent(agent_factory)

    def expired(_agent):
        raise muse_direct_client.MuseAuthError("expired")

    monkeypatch.setattr(muse_direct_client, "fetch_subscription", expired)
    response = client.get(f"/api/agents/{agent['id']}/muse-quota", headers=admin_headers)
    assert response.status_code == 401
    assert "Cookie" in response.json()["detail"]
