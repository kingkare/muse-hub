"""Smoke scenarios 1-5: auth, WebSocket, channels, run ordering and stop."""

from __future__ import annotations

import asyncio

from smoke_support import Failure, Skipped, require

RATE_LIMIT_IP = "203.0.113.77"


def check_auth(smoke) -> str:
    """Correct login, wrong password, missing token and rate limiting."""
    bad = smoke.raw("POST", "/api/auth/login", auth=False,
                    json={"username": smoke.username, "password": "wrong-smoke-pass"})
    require(bad.status_code == 401, f"wrong password returned {bad.status_code}")
    missing = smoke.raw("GET", "/api/agents", auth=False)
    require(missing.status_code == 401, f"missing token returned {missing.status_code}")
    if not smoke.local:
        raise Skipped("remote readonly: skip deliberate 10x login lockout")
    for _ in range(10):
        smoke.raw("POST", "/api/auth/login", auth=False, headers={"X-Forwarded-For": RATE_LIMIT_IP},
                  json={"username": smoke.username, "password": "wrong-smoke-pass"})
    limited = smoke.raw("POST", "/api/auth/login", auth=False, headers={"X-Forwarded-For": RATE_LIMIT_IP},
                        json={"username": smoke.username, "password": "wrong-smoke-pass"})
    from app.routes import auth as auth_routes

    auth_routes._login_failures.pop(RATE_LIMIT_IP, None)
    require(limited.status_code == 429, f"11th failure returned {limited.status_code}")
    return "401 wrong password, 401 no token, 429 after 10 failures"


def check_websocket(smoke) -> str:
    """Subscribe with a JWT and receive a live message.created event."""
    if not smoke.local:
        raise Skipped("remote websocket probe requires a live server adapter")
    channel_id = smoke.channel("smoke-ws")
    path = f"/api/ws?token={smoke.token}"
    with smoke.client.websocket_connect(path) as websocket:
        websocket.send_json({"type": "subscribe", "channel_id": channel_id})
        ack = websocket.receive_json()
        require(ack.get("action") == "subscribe", "subscribe was not acknowledged")
        smoke.post(channel_id, "ws smoke message")
        for _ in range(4):
            event = websocket.receive_json()
            if event.get("event", {}).get("kind") == "message.created":
                return "subscribe ack + message.created received"
    raise Failure("message.created was not received")


def check_channels(smoke) -> str:
    """Create, rename, resize, add/remove, mute and delete a channel."""
    channel_id = smoke.channel("smoke-lifecycle", max_hops=3)
    agent = smoke.agent("smoke-life-a")
    smoke.member(channel_id, agent["id"])
    patched = smoke.request("PATCH", f"/api/channels/{channel_id}",
                            json={"name": "smoke-renamed", "max_hops": 2})
    require(patched["name"] == "smoke-renamed" and patched["max_hops"] == 2, "channel patch failed")
    member = smoke.request("PATCH", f"/api/channels/{channel_id}/members/{agent['id']}",
                           json={"auto_reply": False})
    require(member["auto_reply"] is False, "auto_reply patch failed")
    smoke.add_run(channel_id, agent["id"], status="queued")
    muted = smoke.request("POST", f"/api/channels/{channel_id}/mute", json={"muted": True})
    require(muted["is_muted"] is True and muted["cancelled_runs"] >= 1, "mute did not cancel queue")
    smoke.request("DELETE", f"/api/channels/{channel_id}")
    smoke.channels.remove(channel_id)
    return "create/patch/member/mute/delete + queued cancelled"


def _finish_old_run(smoke, run_id: int, agent_id: int) -> None:
    from types import SimpleNamespace

    from app.models import AgentRun

    async def finish() -> None:
        from app.services import muse_direct_runner

        with smoke.session() as db:
            run = db.get(AgentRun, run_id)
            agent = db.get(type(run).__mro__[0], agent_id) if False else None
            from app.models import Agent

            agent = db.get(Agent, agent_id)
            task = SimpleNamespace(id=None, title="smoke", instruction="smoke")
            await muse_direct_runner._finish_success(
                db, run, agent, task, "", {"text": "old run reply", "files": [], "choices": []})

    asyncio.run(finish())


def check_concurrent(smoke) -> str:
    """A running reply closes the old run while the queued run stays queued."""
    if not smoke.local:
        raise Skipped("internal run-state probe is local-only")
    channel_id = smoke.channel("smoke-order")
    agent = smoke.agent("smoke-order-a")
    smoke.member(channel_id, agent["id"])
    running_id, _ = smoke.add_run(channel_id, agent["id"], status="running", age_seconds=5)
    queued_id, _ = smoke.add_run(channel_id, agent["id"], status="queued")
    _finish_old_run(smoke, running_id, agent["id"])
    from app.models import AgentRun

    with smoke.session() as db:
        require(db.get(AgentRun, running_id).status == "done", "old running run not closed")
        require(db.get(AgentRun, queued_id).status == "queued", "queued run was mutated")
    return "old run done, queued preserved"


def check_stop(smoke) -> str:
    """Stop one agent and then the whole channel, cancelling local runs."""
    if not smoke.local:
        raise Skipped("internal cancel probe is local-only")
    channel_id = smoke.channel("smoke-stop")
    agent = smoke.agent("smoke-stop-a")
    smoke.member(channel_id, agent["id"])
    calls: list[tuple[str, str]] = []
    from app.services import muse_direct_client

    original = muse_direct_client.cancel_chat
    muse_direct_client.cancel_chat = lambda snapshot, session_id=None: calls.append(
        (str(getattr(snapshot, "id", "")), "approval"))
    try:
        running_id, _ = smoke.add_run(channel_id, agent["id"], status="running", age_seconds=3)
        queued_id, _ = smoke.add_run(channel_id, agent["id"], status="queued")
        stopped = smoke.request("POST", f"/api/channels/{channel_id}/stop-generating",
                                json={"agent_id": agent["id"]})
        require(set(stopped["cancelled_run_ids"]) == {running_id, queued_id}, "per-agent stop mismatch")
        later_id, _ = smoke.add_run(channel_id, agent["id"], status="queued")
        all_stop = smoke.request("POST", f"/api/channels/{channel_id}/stop-generating", json={})
        require(later_id in all_stop["cancelled_run_ids"], "channel stop missed queued run")
        require(calls, "cancel_chat was not called")
    finally:
        muse_direct_client.cancel_chat = original
    from app.models import Agent

    with smoke.session() as db:
        require(db.get(Agent, agent["id"]).status == "idle", "agent not idle after stop")
    return "agent + channel stop, cancel_chat slot=approval, idle restored"
