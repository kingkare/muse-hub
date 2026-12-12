"""Smoke scenarios 6-8: live status, secret burn, choice and approval cards."""

from __future__ import annotations

import json
import logging

from smoke_support import Skipped, require

SENTINEL = "Smoke_Sentinel_Secret_5521"


def check_live_status(smoke) -> str:
    """Live status exposes queue position, elapsed time, stall and recent steps."""
    channel_id = smoke.channel("smoke-live")
    agent = smoke.agent("smoke-live-a")
    smoke.member(channel_id, agent["id"])
    running_id, _ = smoke.add_run(channel_id, agent["id"], status="running", age_seconds=45)
    queued_id, _ = smoke.add_run(channel_id, agent["id"], status="queued")
    smoke.add_step(running_id, "正在浏览器操作: 点击登录", stalled=True)
    payload = smoke.request("GET", f"/api/channels/{channel_id}/live-status")
    items = {item["run_id"]: item for item in payload["items"]}
    require(running_id in items and queued_id in items, "live-status missing runs")
    running, queued = items[running_id], items[queued_id]
    require(running["elapsed_seconds"] >= 45 and running["stalled"] is True, "running stall mismatch")
    require(queued["queue_position"] == 2 and queued["stalled"] is False, "queue position mismatch")
    require(running["recent_steps"] and running["recent_steps"][-1]["kind"] == "progress", "step missing")
    require("点击登录" in running["current_step"], "current_step not from progress detail")
    return f"running elapsed={running['elapsed_seconds']}s stalled, queued position=2, steps={len(running['recent_steps'])}"


class _LogCapture(logging.Handler):
    """Collect formatted log records for plaintext scanning."""

    def __init__(self) -> None:
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


def check_secret(smoke) -> str:
    """Secret dispatch never persists plaintext and external queue is one-shot."""
    if not smoke.local:
        raise Skipped("secret dispatch needs local DB and delivery capture")
    from app.services import secret_service

    channel_id = smoke.channel("smoke-secret")
    agent = smoke.agent("smoke-secret-a")
    smoke.member(channel_id, agent["id"])
    deliveries: list[dict] = []
    original = secret_service.schedule_delivery
    secret_service.schedule_delivery = deliveries.append
    capture = _LogCapture()
    logging.getLogger().addHandler(capture)
    try:
        receipt = smoke.request("POST", f"/api/channels/{channel_id}/secret-dispatch", json={
            "target_agent_id": agent["id"], "label": "demo", "account": "demo_user@example.com",
            "secret": SENTINEL, "note": "smoke",
        })
    finally:
        secret_service.schedule_delivery = original
        logging.getLogger().removeHandler(capture)
    require(receipt["msg_type"] == "secret_receipt", "receipt type mismatch")
    masked = receipt["meta"]["secret_receipt"]["masked_account"]
    require(masked == "dem***@example.com", f"mask mismatch: {masked}")
    require(deliveries and SENTINEL in deliveries[0]["prompt"], "delivery prompt missing secret")
    require(not smoke.scan_db(SENTINEL), "plaintext secret found in database")
    require(not any(SENTINEL in line for line in capture.messages), "plaintext secret found in logs")
    export = smoke.raw("GET", f"/api/channels/{channel_id}/export?format=markdown")
    require(SENTINEL not in export.text, "plaintext secret found in export")
    external = smoke.agent("smoke-secret-ext", transport="external_poll")
    token = external["agent_token"]
    smoke.request("POST", f"/api/channels/{channel_id}/secret-dispatch", json={
        "target_agent_id": external["id"], "label": "ext", "account": "10001234567",
        "secret": SENTINEL, "note": "",
    })
    first = smoke.raw("GET", "/api/agent-bridge/poll?timeout=0&limit=10", auth=False,
                      headers={"Authorization": f"Bearer {token}"}).json()["data"]
    second = smoke.raw("GET", "/api/agent-bridge/poll?timeout=0&limit=10", auth=False,
                       headers={"Authorization": f"Bearer {token}"}).json()["data"]
    require(first.get("secrets"), "external secret queue empty")
    require(not second.get("secrets"), "external secret delivered twice")
    return "masked receipt, zero DB/log/export plaintext, external one-shot"


def _choice_message(smoke, channel_id: int, agent: dict) -> int:
    from app.models import Message

    meta = {"choices": [{"id": "smoke-widget", "options": ["是", "否"], "selected": None}]}
    with smoke.session() as db:
        message = Message(channel_id=channel_id, sender_type="agent", sender_id=agent["id"],
                          sender_name=agent["handle"], msg_type="chat", content="请选择",
                          mentions_json="[]", meta_json=json.dumps(meta, ensure_ascii=False))
        db.add(message)
        db.commit()
        return message.id


def _probe_choice(smoke, channel_id: int, agent: dict) -> None:
    """Lock a valid widget option and reject an unknown one."""
    message_id = _choice_message(smoke, channel_id, agent)
    chosen = smoke.request("POST", f"/api/messages/{message_id}/choose",
                           json={"widget_id": "smoke-widget", "option": "是"})
    require(chosen["meta"]["choices"][0]["selected"] == "是", "choice not locked")
    bad = smoke.raw("POST", f"/api/messages/{message_id}/choose",
                    json={"widget_id": "smoke-widget", "option": "也许"})
    require(bad.status_code == 409, f"invalid option returned {bad.status_code}")


def check_choice_and_approval(smoke) -> str:
    """Choice locking plus approval reject and PIN-guarded native decisions."""
    if not smoke.local:
        raise Skipped("native approval probe needs a local database")
    from app.core.config import settings
    from app.models import Agent, InteractionRequest
    from app.schemas.interaction import InteractionCreate
    from app.services import interaction_service, muse_direct_client

    channel_id = smoke.channel("smoke-card")
    agent = smoke.agent("smoke-card-a")
    smoke.member(channel_id, agent["id"])
    _probe_choice(smoke, channel_id, agent)
    with smoke.session() as db:
        card, _ = interaction_service.create_interaction(db, db.get(Agent, agent["id"]), InteractionCreate(
            channel_id=channel_id, kind="approval", title="Smoke approve", description="smoke"))
        card_id = card.id
    approved = smoke.request("POST", f"/api/interactions/{card_id}/respond", json={"action": "approve"})
    require(approved["status"] == "approved", "approval card not approved")
    calls: list[tuple[str, str]] = []
    original = muse_direct_client.decide_approval
    muse_direct_client.decide_approval = lambda _agent, external_id, choice, **_kw: calls.append(
        (external_id, choice))
    old_pin = settings.approval_pin
    settings.approval_pin = "135790"
    try:
        with smoke.session() as db:
            card, _ = interaction_service.create_interaction(db, db.get(Agent, agent["id"]), InteractionCreate(
                channel_id=channel_id, kind="muse_native_approval", title="Native smoke",
                description="native"))
            card.external_approval_id = "appr-smoke-1"
            card.choices_json = json.dumps([{"choice_id": "allow_once", "label": "允许一次"}])
            db.commit()
            native_id = card.id
        wrong = smoke.raw("POST", f"/api/interactions/{native_id}/respond",
                          json={"action": "decide", "choice_id": "allow_once", "pin": "000000"})
        require(wrong.status_code == 403, f"wrong PIN returned {wrong.status_code}")
        ok = smoke.request("POST", f"/api/interactions/{native_id}/respond",
                           json={"action": "decide", "choice_id": "allow_once", "pin": "135790"})
        require(ok["status"] == "approved" and calls[-1] == ("appr-smoke-1", "allow_once"), "native decision mismatch")
    finally:
        settings.approval_pin = old_pin
        muse_direct_client.decide_approval = original
    with smoke.session() as db:
        require(db.get(Agent, agent["id"]).status == "idle", "agent not restored to idle")
        require(db.get(InteractionRequest, native_id).decision_choice == "allow_once", "decision not persisted")
    return "choice locked, invalid 409, approval approved, native PIN 403 then allow_once"
