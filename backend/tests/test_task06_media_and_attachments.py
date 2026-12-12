"""Task card #6: validated media upload, download and message attachments."""

import io
import re
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.exceptions import NotFoundError
from app.models import Message
from app.services import media_service, muse_direct_client, muse_direct_runner


def _data(response):
    assert set(response.json()) == {"data"}, response.text
    return response.json()["data"]


def _channel(client, headers):
    slug = f"media-{uuid.uuid4().hex[:8]}"
    response = client.post(
        "/api/channels", json={"slug": slug, "name": f"#{slug}", "topic": "media"}, headers=headers
    )
    assert response.status_code == 201, response.text
    return _data(response)


def _upload(client, headers, name="photo.png", data=b"\x89PNG\r\n\x1a\n", mime="image/png"):
    response = client.post("/api/media/upload", files={"file": (name, data, mime)}, headers=headers)
    assert response.status_code == 200, response.text
    return _data(response)


def test_upload_and_download_media_with_token(client, admin_headers):
    uploaded = _upload(client, admin_headers)
    assert re.fullmatch(r"[a-f0-9]{32}\.png", uploaded["file_id"])
    assert uploaded["kind"] == "image"
    assert client.get(uploaded["url"]).status_code == 401
    token = admin_headers["Authorization"].split()[1]
    response = client.get(uploaded["url"], params={"token": token})
    assert response.status_code == 200
    assert response.content == b"\x89PNG\r\n\x1a\n"


def test_upload_rejects_bad_extension_and_oversized_file(client, admin_headers):
    bad = client.post(
        "/api/media/upload", files={"file": ("evil.exe", b"MZ", "application/octet-stream")}, headers=admin_headers
    )
    huge = client.post(
        "/api/media/upload",
        files={"file": ("huge.png", b"x" * (media_service.MAX_UPLOAD_BYTES + 1), "image/png")},
        headers=admin_headers,
    )
    assert bad.status_code == 400
    assert huge.status_code == 413


def test_upload_sanitizes_filename_and_rejects_unknown_id(client, admin_headers):
    uploaded = _upload(client, admin_headers, name="../../evil.png")
    assert uploaded["filename"] == "evil.png"
    assert client.get("/api/media/not-a-file.png", headers=admin_headers).status_code == 404
    with pytest.raises(NotFoundError):
        media_service.get_file_path("../escape.png")


def test_message_attachment_ids_are_resolved_into_meta(client, admin_headers):
    uploaded = _upload(client, admin_headers, name="note.txt", data=b"hello", mime="text/plain")
    channel = _channel(client, admin_headers)
    response = client.post(
        f"/api/channels/{channel['id']}/messages",
        json={"content": "附件消息", "attachment_ids": [uploaded["file_id"]]},
        headers=admin_headers,
    )
    assert response.status_code == 201, response.text
    meta = _data(response)["meta"]
    assert meta["attachments"][0]["file_id"] == uploaded["file_id"]
    assert meta["attachments"][0]["filename"] == "note.txt"


def test_message_attachment_limits_and_missing_files(client, admin_headers):
    uploaded = _upload(client, admin_headers)
    channel = _channel(client, admin_headers)
    too_many = client.post(
        f"/api/channels/{channel['id']}/messages",
        json={"content": "太多", "attachment_ids": [uploaded["file_id"]] * 7},
        headers=admin_headers,
    )
    missing = client.post(
        f"/api/channels/{channel['id']}/messages",
        json={"content": "缺失", "attachment_ids": ["a" * 32 + ".png"]},
        headers=admin_headers,
    )
    assert too_many.status_code == 422
    assert missing.status_code == 400


def test_vm_files_are_saved_as_message_attachments(monkeypatch):
    monkeypatch.setattr(muse_direct_client, "download_vm_file", lambda _agent, _ref: b"vm-image")
    meta = muse_direct_runner._save_vm_attachments(
        SimpleNamespace(id=1), [{"path": "sandbox://tmp/screen.png", "label": "screen.png"}]
    )
    assert len(meta) == 1
    assert meta[0]["kind"] == "image"
    path, _metadata = media_service.get_file_path(meta[0]["file_id"])
    assert path.read_bytes() == b"vm-image"
