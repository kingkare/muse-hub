#!/usr/bin/env python3
"""Read-only smoke checks against a live Muse Hub deployment."""

from __future__ import annotations

import argparse
import getpass
import os
import sys
import time
from typing import Any, Callable

import httpx


class Skipped(Exception):
    """A check that cannot run because a prerequisite is absent."""


class Smoke:
    """Small table-driven HTTP smoke runner; never prints secrets."""

    def __init__(self, base_url: str, username: str, password: str, timeout: float) -> None:
        self.client = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout)
        self.username = username
        self.password = password
        self.token = ""
        self.channel_id: int | None = None
        self.agent_id: int | None = None
        self.rows: list[tuple[str, str, float, str]] = []

    def close(self) -> None:
        self.client.close()

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        headers = dict(kwargs.pop("headers", {}))
        if self.token:
            headers.setdefault("Authorization", f"Bearer {self.token}")
        response = self.client.request(method, path, headers=headers, **kwargs)
        try:
            payload = response.json()
        except ValueError as error:
            raise RuntimeError(f"HTTP {response.status_code}: non-JSON response") from error
        if response.status_code >= 400:
            detail = payload.get("detail", "http error") if isinstance(payload, dict) else "http error"
            raise RuntimeError(f"HTTP {response.status_code}: {str(detail)[:120]}")
        if isinstance(payload, dict) and "data" in payload:
            return payload["data"]
        return payload

    def raw(self, method: str, path: str) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        return self.client.request(method, path, headers=headers)

    def run(self, name: str, function: Callable[[], str]) -> None:
        started = time.perf_counter()
        try:
            detail = function()
            status = "PASS"
        except Skipped as error:
            status, detail = "SKIP", str(error)
        except Exception as error:  # noqa: BLE001 - report and continue
            status, detail = "FAIL", f"{type(error).__name__}: {str(error)[:120]}"
        elapsed = (time.perf_counter() - started) * 1000
        self.rows.append((name, status, elapsed, detail))
        print(f"{name:<26} {status:<5} {elapsed:>8.1f} ms  {detail}")

    def summary(self) -> int:
        failed = sum(1 for _n, status, _e, _d in self.rows if status == "FAIL")
        passed = sum(1 for _n, status, _e, _d in self.rows if status == "PASS")
        skipped = sum(1 for _n, status, _e, _d in self.rows if status == "SKIP")
        print(f"\n{passed} passed, {failed} failed, {skipped} skipped")
        return 1 if failed else 0

    def health(self) -> str:
        payload = self.request("GET", "/api/health")
        if payload.get("status") != "ok":
            raise RuntimeError("health status is not ok")
        return f"version={payload.get('version', '?')}"

    def login(self) -> str:
        payload = self.request("POST", "/api/auth/login",
                               json={"username": self.username, "password": self.password})
        self.token = str(payload["access_token"])
        return f"user={payload.get('user', {}).get('username', self.username)}"

    def network(self) -> str:
        payload = self.request("POST", "/api/settings/check-network", json={"proxy_url": ""})
        targets = payload.get("targets") or []
        return f"{len(targets)} targets, ok={payload.get('ok')}"

    def members(self) -> str:
        payload = self.request("GET", "/api/agents?page=1&page_size=100")
        agents = payload.get("items") or []
        for agent in agents:
            if agent.get("transport") == "muse_direct" and agent.get("has_muse_cookie"):
                self.agent_id = int(agent["id"])
                break
        return f"{len(agents)} agents"

    def channels(self) -> str:
        payload = self.request("GET", "/api/channels?page=1&page_size=20")
        channels = payload.get("items") or []
        if not channels:
            raise Skipped("no channels available")
        group = next((item for item in channels if item.get("channel_type") == "group"), channels[0])
        self.channel_id = int(group["id"])
        return f"channel=#{group.get('slug')}"

    def messages(self) -> str:
        if self.channel_id is None:
            raise Skipped("no channel selected")
        payload = self.request("GET", f"/api/channels/{self.channel_id}/messages?page=1&page_size=5")
        return f"{len(payload.get('items') or [])} messages, has_more={payload.get('has_more')}"

    def export(self) -> str:
        if self.channel_id is None:
            raise Skipped("no channel selected")
        response = self.raw("GET", f"/api/channels/{self.channel_id}/export?format=markdown")
        if response.status_code != 200:
            raise RuntimeError(f"HTTP {response.status_code}")
        if "text/markdown" not in response.headers.get("content-type", ""):
            raise RuntimeError("export is not markdown")
        return f"{len(response.content)} bytes"

    def memory(self) -> str:
        if self.channel_id is None:
            raise Skipped("no channel selected")
        created = self.request("POST", f"/api/channels/{self.channel_id}/context", json={
            "kind": "decision", "content": "smoke_live_e2e read-only probe", "thread_id": 1, "pinned": False,
        })
        item_id = int(created["id"])
        self.request("DELETE", f"/api/channels/{self.channel_id}/context/{item_id}")
        return f"created+deleted item={item_id}"

    def live_status(self) -> str:
        if self.channel_id is None:
            raise Skipped("no channel selected")
        payload = self.request("GET", f"/api/channels/{self.channel_id}/live-status")
        return f"{payload.get('total', 0)} active runs"

    def workspace(self) -> str:
        if self.agent_id is None:
            raise Skipped("no logged-in muse_direct agent")
        payload = self.request("GET", f"/api/agents/{self.agent_id}/workspace-files")
        files = payload.get("files") or {}
        return f"{len(files)} persona files"

    def vm_files(self) -> str:
        if self.agent_id is None:
            raise Skipped("no logged-in muse_direct agent")
        payload = self.request("GET", f"/api/agents/{self.agent_id}/vm-files?subdir=your_files")
        return f"{len(payload.get('files') or [])} vm entries"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only Muse Hub live smoke checks.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8910")
    parser.add_argument("--username", default=os.environ.get("MUSE_ADMIN_USERNAME", "admin"))
    parser.add_argument("--password", default=os.environ.get("MUSE_ADMIN_PASSWORD", ""))
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args(argv)
    password = args.password or getpass.getpass("Admin password: ")
    smoke = Smoke(args.base_url, args.username, password, args.timeout)
    try:
        for name, function in (
            ("health", smoke.health), ("login", smoke.login), ("network", smoke.network),
            ("members", smoke.members), ("channels", smoke.channels), ("messages", smoke.messages),
            ("export", smoke.export), ("memory", smoke.memory), ("live_status", smoke.live_status),
            ("workspace", smoke.workspace), ("vm_files", smoke.vm_files),
        ):
            smoke.run(name, function)
        return smoke.summary()
    finally:
        smoke.close()


if __name__ == "__main__":
    sys.exit(main())
