"""Shared runner, HTTP and SQLite helpers for the full smoke suite."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import timedelta
from typing import Any, Callable

from sqlalchemy import inspect


class Skipped(Exception):
    """A check that cannot run in this mode or environment."""


class Failure(AssertionError):
    """A check that ran but violated an expected contract."""


def require(condition: bool, message: str) -> None:
    """Raise a readable failure when a smoke assertion is false."""
    if not condition:
        raise Failure(message)


class Smoke:
    """Table-driven HTTP smoke runner with optional local app internals."""

    def __init__(self, client: Any, local: bool, username: str, password: str) -> None:
        self.client = client
        self.local = local
        self.username = username
        self.password = password
        self.token = ""
        self.agent_id: int | None = None
        self.channels: list[int] = []
        self.agents: list[int] = []
        self.rows: list[tuple[str, str, float, str]] = []

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        """Call the API with the admin token and unwrap the data envelope."""
        response = self.raw(method, path, **kwargs)
        if response.status_code >= 400:
            detail = self._detail(response)
            raise Failure(f"HTTP {response.status_code}: {detail}")
        payload = response.json()
        return payload["data"] if isinstance(payload, dict) and "data" in payload else payload

    def raw(self, method: str, path: str, auth: bool = True, **kwargs: Any) -> Any:
        """Perform a request without raising on HTTP errors."""
        headers = dict(kwargs.pop("headers", {}))
        if auth and self.token:
            headers.setdefault("Authorization", f"Bearer {self.token}")
        return self.client.request(method, path, headers=headers, **kwargs)

    def expect(self, method: str, path: str, status: int, **kwargs: Any) -> Any:
        """Assert one exact HTTP status and return the response."""
        response = self.raw(method, path, **kwargs)
        if response.status_code != status:
            raise Failure(f"{method} {path}: expected {status}, got {response.status_code}")
        return response

    @staticmethod
    def _detail(response: Any) -> str:
        try:
            body = response.json()
        except ValueError:
            return "non-JSON response"
        detail = body.get("detail") if isinstance(body, dict) else None
        return str(detail or "http error")[:160]

    def login(self) -> str:
        """Authenticate the admin account and retain the JWT."""
        payload = self.request("POST", "/api/auth/login", auth=False,
                               json={"username": self.username, "password": self.password})
        self.token = str(payload["access_token"])
        return f"user={payload.get('user', {}).get('username', self.username)}"

    def channel(self, name: str = "smoke", max_hops: int = 6) -> int:
        """Create an isolated group channel tracked for cleanup."""
        slug = f"smoke-{int(time.time() * 1000) % 100000000}-{len(self.channels)}"
        payload = self.request("POST", "/api/channels", json={
            "slug": slug, "name": name, "topic": "smoke", "max_hops": max_hops,
        })
        channel_id = int(payload["id"])
        self.channels.append(channel_id)
        return channel_id

    def agent(self, handle: str, transport: str = "muse_direct", **extra: Any) -> dict:
        """Create a test agent tracked for cleanup."""
        body = {"handle": handle, "display_name": handle.title(), "transport": transport}
        if transport == "muse_direct":
            body["muse_cookie"] = f"hatch_sess=smoke-{handle}"
        body.update(extra)
        payload = self.request("POST", "/api/agents", json=body)
        self.agents.append(int(payload["id"]))
        return payload

    def member(self, channel_id: int, agent_id: int, auto_reply: bool = True) -> Any:
        """Add an agent to a channel."""
        return self.request("POST", f"/api/channels/{channel_id}/members",
                            json={"agent_id": agent_id, "auto_reply": auto_reply})

    def post(self, channel_id: int, content: str, dispatch_mode: str = "chat") -> dict:
        """Post one human message through normal routing."""
        return self.request("POST", f"/api/channels/{channel_id}/messages",
                            json={"content": content, "dispatch_mode": dispatch_mode})

    def session(self) -> Any:
        """Open one local SQLAlchemy session."""
        from app.core.db import SessionLocal

        return SessionLocal()

    def add_run(self, channel_id: int, agent_id: int, status: str = "queued",
                age_seconds: int = 0, trigger: str = "smoke trigger") -> tuple[int, int]:
        """Insert one message and AgentRun fixture, returning (run_id, message_id)."""
        from app.models import AgentRun, Message
        from app.models.base import utcnow

        with self.session() as db:
            message = Message(channel_id=channel_id, sender_type="human", sender_name="smoke",
                              msg_type="chat", content=trigger, mentions_json="[]", meta_json="{}")
            db.add(message)
            db.flush()
            started = utcnow() - timedelta(seconds=age_seconds) if status == "running" else None
            run = AgentRun(channel_id=channel_id, trigger_message_id=message.id, agent_id=agent_id,
                           trigger_type="mention", status=status, hop_count=0, started_at=started)
            db.add(run)
            db.commit()
            return run.id, message.id

    def add_step(self, run_id: int, text: str, stalled: bool = False, step_no: int = 1) -> None:
        """Insert one progress step for live-status assertions."""
        from app.models import AgentRunStep

        detail = {"current_step": text, "text": text, "elapsed_seconds": 20, "stalled": stalled}
        with self.session() as db:
            db.add(AgentRunStep(run_id=run_id, step_no=step_no, kind="progress",
                                detail_json=json.dumps(detail, ensure_ascii=False)))
            db.commit()

    def scan_db(self, needle: str) -> list[str]:
        """Return table names whose text columns contain a sentinel value."""
        from app.core.db import engine

        hits: list[str] = []
        with sqlite3.connect(engine.url.database) as conn:
            tables = [row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            for table in tables:
                columns = [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')]
                for column in columns:
                    query = f'SELECT 1 FROM "{table}" WHERE CAST("{column}" AS TEXT) LIKE ? LIMIT 1'
                    if conn.execute(query, (f"%{needle}%",)).fetchone():
                        hits.append(table)
                        break
        return hits

    def cleanup(self) -> None:
        """Delete every channel and agent created by this run."""
        for channel_id in reversed(self.channels):
            self.raw("DELETE", f"/api/channels/{channel_id}")
        for agent_id in reversed(self.agents):
            self.raw("DELETE", f"/api/agents/{agent_id}")
        self.channels.clear()
        self.agents.clear()

    def run(self, name: str, function: Callable[[], str]) -> None:
        """Execute one check and print a PASS/FAIL/SKIP timing row."""
        started = time.perf_counter()
        try:
            detail = function()
            status = "PASS"
        except Skipped as error:
            status, detail = "SKIP", str(error)
        except Exception as error:  # noqa: BLE001 - continue the table
            status, detail = "FAIL", f"{type(error).__name__}: {str(error)[:180]}"
        elapsed = (time.perf_counter() - started) * 1000
        self.rows.append((name, status, elapsed, detail))
        print(f"{name:<30} {status:<5} {elapsed:>9.1f} ms  {detail}")

    def summary(self) -> int:
        """Print totals and return a shell exit code."""
        passed = sum(1 for row in self.rows if row[1] == "PASS")
        skipped = sum(1 for row in self.rows if row[1] == "SKIP")
        failed = sum(1 for row in self.rows if row[1] == "FAIL")
        print(f"\n{passed} passed, {failed} failed, {skipped} skipped")
        return 1 if failed else 0
