"""Invite-code generation, registration and access-control tests."""

import uuid
from datetime import timedelta

from app.core.db import SessionLocal
from app.core.security import hash_password
from app.models import InviteCode, User
from app.models.base import utcnow


def _create_code(client, headers, **overrides):
    payload = {"max_uses": 1, "note": "test invite"}
    payload.update(overrides)
    response = client.post("/api/invite-codes", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _register(client, code, username=None, password="register-pass-123"):
    return client.post(
        "/api/auth/register",
        json={
            "username": username or f"user-{uuid.uuid4().hex[:8]}",
            "password": password,
            "invite_code": code,
        },
    )


def test_admin_can_create_and_list_invite_code(client, admin_headers):
    created = _create_code(client, admin_headers, max_uses=3, expires_in_days=7)
    assert len(created["code"]) == 10
    assert created["status"] == "active"
    assert created["remaining_uses"] == 3
    assert created["expires_at"] is not None

    listing = client.get("/api/invite-codes", headers=admin_headers)
    assert listing.status_code == 200, listing.text
    data = listing.json()["data"]
    assert data["total"] >= 1
    assert any(item["id"] == created["id"] for item in data["items"])


def test_register_consumes_invite_and_returns_working_token(client, admin_headers):
    code = _create_code(client, admin_headers)
    username = f"user-{uuid.uuid4().hex[:8]}"
    response = _register(client, code["code"], username)
    assert response.status_code == 201, response.text
    payload = response.json()["data"]
    assert payload["user"]["username"] == username
    assert payload["user"]["role"] == "admin"

    me = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {payload['access_token']}"},
    )
    assert me.status_code == 200
    assert me.json()["data"]["username"] == username

    reused = _register(client, code["code"])
    assert reused.status_code == 400
    listing = client.get("/api/invite-codes", headers=admin_headers).json()["data"]["items"]
    stored = next(item for item in listing if item["id"] == code["id"])
    assert stored["used_count"] == 1
    assert stored["status"] == "used"


def test_register_consumes_code_with_future_expiry(client, admin_headers):
    code = _create_code(client, admin_headers, expires_in_days=7)
    response = _register(client, code["code"])
    assert response.status_code == 201, response.text
    assert response.json()["data"]["user"]["role"] == "admin"


def test_register_rejects_expired_and_disabled_codes(client, admin_headers):
    expired = _create_code(client, admin_headers, expires_in_days=1)
    with SessionLocal() as db:
        row = db.get(InviteCode, expired["id"])
        row.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    assert _register(client, expired["code"]).status_code == 400

    disabled = _create_code(client, admin_headers)
    patched = client.patch(
        f"/api/invite-codes/{disabled['id']}",
        headers=admin_headers,
        json={"disabled": True, "note": "paused"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["data"]["status"] == "disabled"
    assert _register(client, disabled["code"]).status_code == 400


def test_register_rejects_duplicate_username_without_spending_code(client, admin_headers):
    code = _create_code(client, admin_headers)
    duplicate = _register(client, code["code"], "admin")
    assert duplicate.status_code == 409
    fresh = _register(client, code["code"])
    assert fresh.status_code == 201, fresh.text


def test_non_admin_cannot_manage_invite_codes(client):
    username = f"member-{uuid.uuid4().hex[:8]}"
    with SessionLocal() as db:
        db.add(User(username=username, password_hash=hash_password("member-pass-123"), role="member"))
        db.commit()
    login = client.post(
        "/api/auth/login",
        json={"username": username, "password": "member-pass-123"},
    )
    headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
    assert client.get("/api/invite-codes", headers=headers).status_code == 403
    assert client.post("/api/invite-codes", headers=headers, json={}).status_code == 403
