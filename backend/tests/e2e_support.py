"""Shared helpers for the full-journey end-to-end tests."""

import os
import sqlite3
import uuid

from app.core.db import SessionLocal
from app.models import Agent, AgentRun, Message
from app.models.base import utcnow


def data(response):
    """Require the unified success envelope and return its payload."""
    assert response.status_code < 400, response.text
    body = response.json()
    assert set(body) == {"data"}, response.text
    return body["data"]


def channel(client, headers, name="e2e", max_hops=6):
    """Create an isolated group channel."""
    slug = f"{name}-{uuid.uuid4().hex[:10]}"
    response = client.post(
        "/api/channels",
        json={"slug": slug, "name": f"#{slug}", "topic": "end-to-end", "max_hops": max_hops},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return data(response)


def member(client, headers, channel_id, agent_id, auto_reply=True):
    """Join one agent to a channel."""
    response = client.post(
        f"/api/channels/{channel_id}/members",
        json={"agent_id": agent_id, "auto_reply": auto_reply},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return data(response)


def post(client, headers, channel_id, content, **extra):
    """Post one human message through the public route."""
    response = client.post(
        f"/api/channels/{channel_id}/messages",
        json={"content": content, **extra},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return data(response)


def direct_agent(client, headers, factory, **overrides):
    """Create a logged-in direct Muse agent."""
    overrides.setdefault("transport", "muse_direct")
    overrides.setdefault("muse_cookie", "hatch_sess=e2e-cookie")
    overrides.setdefault("display_name", "E2E Direct")
    return factory(**overrides)


def stored_agent(agent_id):
    """Load an agent from the test database."""
    with SessionLocal() as db:
        return db.get(Agent, agent_id)


def add_run(channel_id, agent_id, status="running", age_seconds=0, trigger_content="E2E trigger"):
    """Insert one message and run, optionally backdating the run."""
    with SessionLocal() as db:
        message = Message(
            channel_id=channel_id, sender_type="human", sender_name="admin",
            msg_type="chat", content=trigger_content, mentions_json="[]",
            meta_json="{}", hop_count=0,
        )
        db.add(message)
        db.flush()
        started = utcnow().timestamp() - age_seconds
        from datetime import datetime, timezone
        run = AgentRun(
            channel_id=channel_id, trigger_message_id=message.id, agent_id=agent_id,
            trigger_type="mention", status=status, hop_count=0,
            started_at=datetime.fromtimestamp(started, tz=timezone.utc) if age_seconds else utcnow(),
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        return run.id, message.id


def scan_db_for(text):
    """Return table names whose text columns contain the exact marker."""
    path = os.environ["DB_PATH"]
    hits = []
    conn = sqlite3.connect(path)
    try:
        tables = [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )]
        for table in tables:
            rows = conn.execute(f'SELECT * FROM "{table}"').fetchall()
            for row in rows:
                for value in row:
                    blob = value.encode() if isinstance(value, str) else value
                    if isinstance(blob, bytes) and text.encode() in blob:
                        hits.append(table)
                        break
    finally:
        conn.close()
    return sorted(set(hits))
