#!/usr/bin/env python3
"""Single-file Muse Hub bridge for an external Muse.

Flow: handshake -> long-poll inbox -> heartbeat -> exponential-backoff reconnect.
The script only prints work; integrate your own model/runtime in handle_item().
"""

import argparse
import asyncio
import json
import os
import random
import signal

import httpx

HEARTBEAT_SECONDS = 30
POLL_TIMEOUT_SECONDS = 25


class MuseBridge:
    """Minimal resilient bridge client using the Muse Hub agent API."""

    def __init__(self, base_url: str, token: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.client = httpx.AsyncClient(base_url=self.base_url, timeout=40.0)
        self.headers = {"Authorization": f"Bearer {token}"}
        self.stopping = asyncio.Event()
        self.handshaked = False
        self.heartbeat_task: asyncio.Task | None = None

    async def handshake(self) -> dict:
        """Register this agent and join #general exactly once per process start."""
        response = await self.client.post(
            "/api/agent-bridge/handshake",
            json={"client_name": "muse_bridge.py", "client_version": "1.0", "capabilities": ["chat"]},
            headers=self.headers,
        )
        response.raise_for_status()
        self.handshaked = True
        return response.json()["data"]

    async def heartbeat(self) -> None:
        """Send a heartbeat every 30 seconds until shutdown."""
        while not self.stopping.is_set():
            try:
                await self.client.post(
                    "/api/agent-bridge/heartbeat",
                    json={"status": "idle", "current_step": "等待任务"},
                    headers=self.headers,
                )
            except Exception as error:
                print(f"[heartbeat] {error}", flush=True)
            try:
                await asyncio.wait_for(self.stopping.wait(), timeout=HEARTBEAT_SECONDS)
            except asyncio.TimeoutError:
                pass

    async def poll_once(self) -> dict:
        """Long-poll for runs and interaction results."""
        response = await self.client.get(
            "/api/agent-bridge/poll",
            params={"timeout": POLL_TIMEOUT_SECONDS, "limit": 10},
            headers=self.headers,
        )
        response.raise_for_status()
        return response.json()["data"]

    @staticmethod
    async def handle_item(item: dict) -> None:
        """Replace this with your model call, then claim/complete the task."""
        run = item.get("run", {})
        print(json.dumps({"run": run, "channel": item.get("channel"), "context": item.get("context")}, ensure_ascii=False), flush=True)

    async def run(self) -> None:
        """Keep the bridge alive with exponential backoff on failures."""
        backoff = 1.0
        while not self.stopping.is_set():
            try:
                if not self.handshaked:
                    data = await self.handshake()
                    print(json.dumps({"handshake": data}, ensure_ascii=False), flush=True)
                    self.heartbeat_task = asyncio.create_task(self.heartbeat())
                data = await self.poll_once()
                backoff = 1.0
                for item in data.get("items", []):
                    await self.handle_item(item)
                for interaction in data.get("interactions", []):
                    print(json.dumps({"interaction": interaction}, ensure_ascii=False), flush=True)
            except asyncio.CancelledError:
                break
            except Exception as error:
                wait = min(backoff, 60.0) + random.random() * 0.25
                print(f"[reconnect] {error}; retry in {wait:.1f}s", flush=True)
                try:
                    await asyncio.wait_for(self.stopping.wait(), timeout=wait)
                except asyncio.TimeoutError:
                    pass
                backoff = min(backoff * 2, 60.0)
        if self.heartbeat_task is not None:
            self.heartbeat_task.cancel()
        await self.client.aclose()

    def stop(self) -> None:
        """Request a graceful shutdown from a signal handler."""
        self.stopping.set()


def main() -> None:
    """Read credentials from environment variables and run forever."""
    parser = argparse.ArgumentParser(description="Muse Hub external agent bridge")
    parser.add_argument("--base-url", default=os.getenv("MUSE_BASE_URL", "http://127.0.0.1:8910"))
    parser.add_argument("--token", default=os.getenv("MUSE_AGENT_TOKEN", ""))
    args = parser.parse_args()
    if not args.token:
        raise SystemExit("MUSE_AGENT_TOKEN is required")
    bridge = MuseBridge(args.base_url, args.token)
    for signal_name in ("SIGINT", "SIGTERM"):
        if hasattr(signal, signal_name):
            signal.signal(getattr(signal, signal_name), lambda *_: bridge.stop())
    asyncio.run(bridge.run())


if __name__ == "__main__":
    main()
