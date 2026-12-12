"""Bidirectional WebSocket <-> Meta Noise-XX RFB stream bridge for VM live screen."""

import asyncio
import contextlib
import logging
import queue
import threading
import time
import uuid

from fastapi import WebSocket, WebSocketDisconnect

from app.core.db import SessionLocal
from app.models import Agent
from app.services.muse_direct_client import _session
from app.services.vm_screen_service import VmScreenSession

logger = logging.getLogger("muse.vm_screen.bridge")
RFB_CHUNK_BYTES = 32768
PUMP_POLL_SECONDS = 0.025
HEARTBEAT_SECONDS = 25.0


def _open_rfb_stream(gw, task_id: str, allow_present_retry: bool = True) -> tuple[int, int, bytes]:
    """Open browser_stream.attach with end_body=False and wait for HTTP 200."""
    from muse_cli.gateway import ApplicationRequest, ROUTES, SERVICE_IDS, ServiceFrame

    route = ROUTES["browser_stream.attach"]
    path = route["path"].replace("{task_id}", str(task_id))
    req = ApplicationRequest(verb=route["http"], path=path, body=b"", end_body=False)
    hdr = req.headers.add()
    hdr.key = "x-request-id"
    hdr.value = str(uuid.uuid4())
    sid = gw.stream
    gw.stream += 1
    frame = ServiceFrame(stream_id=sid)
    frame.request.CopyFrom(req)
    service_id = SERVICE_IDS.get(route.get("service", "daemon"), 0)
    gw._send_envelope(service_id, frame.SerializeToString())

    deadline = time.monotonic() + 12.0
    while time.monotonic() < deadline:
        sf = gw._read_frame(deadline=deadline)
        if sf.stream_id != sid:
            continue
        kind = sf.WhichOneof("kind")
        if kind == "response":
            if sf.response.status == 409 and allow_present_retry:
                gw.call_json("browser_task.present", path_params={"task_id": task_id}, body={}, timeout=20)
                return _open_rfb_stream(gw, task_id, allow_present_retry=False)
            if sf.response.status != 200:
                raise RuntimeError(f"browser_stream.attach rejected: HTTP {sf.response.status}")
            return service_id, sid, bytes(sf.response.body)
        if kind == "reset":
            raise RuntimeError(f"browser_stream.attach reset: {sf.reset.code} {sf.reset.reason}")
    raise TimeoutError("browser_stream.attach handshake timed out")


def _send_rfb_chunks(gw, service_id: int, sid: int, data: bytes) -> None:
    """Chunk outgoing RFB bytes so each Noise frame stays safely below 64KB."""
    from muse_cli.gateway import ServiceFrame

    for offset in range(0, len(data), RFB_CHUNK_BYTES):
        chunk = data[offset : offset + RFB_CHUNK_BYTES]
        sf = ServiceFrame(stream_id=sid)
        sf.body_chunk.data = chunk
        sf.body_chunk.end_body = False
        gw._send_envelope(service_id, sf.SerializeToString())


def _drain_outgoing(gw, service_id: int, sid: int, out_q: queue.Queue[bytes]) -> None:
    """Flush all queued browser->VM RFB bytes on the single libcurl thread."""
    while True:
        try:
            payload = out_q.get_nowait()
        except queue.Empty:
            return
        if payload:
            _send_rfb_chunks(gw, service_id, sid, payload)


def _rfb_pump_thread(
    agent_id: int,
    task_id: str,
    out_q: queue.Queue[bytes],
    in_q: asyncio.Queue[bytes | None],
    stop_evt: threading.Event,
    loop: asyncio.AbstractEventLoop,
) -> None:
    """Single-thread Noise-XX RFB pump (libcurl WebSocket is single-thread safe)."""
    try:
        with SessionLocal() as db:
            agent = db.get(Agent, agent_id)
            if agent is None:
                return
            with _session(agent, slot="vm_screen", use_pool=False) as gw:
                service_id, sid, initial = _open_rfb_stream(gw, task_id)
                if initial:
                    loop.call_soon_threadsafe(in_q.put_nowait, initial)
                while not stop_evt.is_set():
                    _drain_outgoing(gw, service_id, sid, out_q)
                    try:
                        sf = gw._read_frame(deadline=time.monotonic() + PUMP_POLL_SECONDS)
                    except TimeoutError:
                        continue
                    if sf.stream_id != sid:
                        continue
                    kind = sf.WhichOneof("kind")
                    if kind == "body_chunk":
                        if sf.body_chunk.data:
                            loop.call_soon_threadsafe(in_q.put_nowait, bytes(sf.body_chunk.data))
                        if sf.body_chunk.end_body:
                            break
                    elif kind == "reset":
                        break
    except Exception as exc:  # noqa: BLE001
        logger.warning("VM RFB pump closed for agent=%s task=%s: %s", agent_id, task_id, exc)
    finally:
        with contextlib.suppress(RuntimeError):
            loop.call_soon_threadsafe(in_q.put_nowait, None)


def _send_heartbeat_sync(agent_id: int, task_id: str) -> None:
    with SessionLocal() as db:
        agent = db.get(Agent, agent_id)
        if agent is None:
            return
        with _session(agent, slot="approval", use_pool=True) as gw:
            gw.call_json("browser_task.heartbeat", path_params={"task_id": task_id}, body={}, timeout=10)


async def _heartbeat_loop(session: VmScreenSession, stop_evt: threading.Event) -> None:
    while not stop_evt.is_set():
        await asyncio.sleep(HEARTBEAT_SECONDS)
        if stop_evt.is_set():
            break
        with contextlib.suppress(Exception):
            await asyncio.to_thread(_send_heartbeat_sync, session.agent_id, session.task_id)


async def _ws_to_queue(websocket: WebSocket, out_q: queue.Queue[bytes]) -> None:
    try:
        while True:
            data = await websocket.receive_bytes()
            if data:
                out_q.put_nowait(data)
    except (WebSocketDisconnect, asyncio.CancelledError, OSError):
        pass


async def _queue_to_ws(in_q: asyncio.Queue[bytes | None], websocket: WebSocket) -> None:
    try:
        while True:
            chunk = await in_q.get()
            if chunk is None:
                break
            await websocket.send_bytes(chunk)
    except (WebSocketDisconnect, asyncio.CancelledError, OSError):
        pass


async def bridge_rfb_websocket(websocket: WebSocket, session: VmScreenSession) -> None:
    """Accept noVNC binary WebSocket and bridge it live to Meta VM's websockify stream."""
    requested = websocket.headers.get("sec-websocket-protocol", "")
    subprotocol = "binary" if "binary" in [p.strip() for p in requested.split(",")] else None
    await websocket.accept(subprotocol=subprotocol)
    loop = asyncio.get_running_loop()
    out_q: queue.Queue[bytes] = queue.Queue()
    in_q: asyncio.Queue[bytes | None] = asyncio.Queue()
    stop_evt = threading.Event()
    worker = threading.Thread(
        target=_rfb_pump_thread,
        args=(session.agent_id, session.task_id, out_q, in_q, stop_evt, loop),
        daemon=True,
    )
    worker.start()
    t_in = asyncio.create_task(_ws_to_queue(websocket, out_q))
    t_out = asyncio.create_task(_queue_to_ws(in_q, websocket))
    t_hb = asyncio.create_task(_heartbeat_loop(session, stop_evt))
    try:
        await asyncio.wait([t_in, t_out], return_when=asyncio.FIRST_COMPLETED)
    finally:
        stop_evt.set()
        for task in (t_in, t_out, t_hb):
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        with contextlib.suppress(Exception):
            await websocket.close()
