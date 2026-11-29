"""Regression tests for authentication and verification queue root-cause fixes."""
from __future__ import annotations

import uuid
from datetime import datetime

from app.db import SessionLocal
from app.models import User, Verification
from tests.conftest import bearer, unwrap


def _unique(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:8]


def test_case_insensitive_email_login(client):
    username = _unique("emailuser")
    email = f"{username}@Example.Test"
    password = "Tasty@12345"
    registered = unwrap(
        client.post(
            "/api/v1/auth/register",
            json={"role": "customer", "username": username, "password": password, "email": email},
        ),
        201,
    )
    assert registered["user"]["email"] == email.lower()
    logged_in = unwrap(
        client.post("/api/v1/auth/login", json={"username": email.upper(), "password": password})
    )
    me = unwrap(client.get("/api/v1/auth/me", headers=bearer(logged_in["access"])))
    assert me["username"] == username


def test_repeated_successful_logins_do_not_hit_rate_limit(client):
    password = "Customer@12345"
    for _ in range(12):
        response = client.post("/api/v1/auth/login", json={"username": "customer", "password": password})
        assert response.status_code == 200, response.text


def test_logout_revokes_only_presented_session(client):
    username = _unique("logoutuser")
    password = "Tasty@12345"
    first = unwrap(
        client.post(
            "/api/v1/auth/register",
            json={"role": "customer", "username": username, "password": password},
        ),
        201,
    )
    second = unwrap(client.post("/api/v1/auth/login", json={"username": username, "password": password}))

    out = client.post(
        "/api/v1/auth/logout",
        headers=bearer(first["access"]),
        json={"refresh": first["refresh"]},
    )
    assert out.status_code == 204, out.text

    revoked = client.post("/api/v1/auth/refresh", json={"refresh": first["refresh"]})
    assert revoked.status_code == 401
    other_device = client.post("/api/v1/auth/refresh", json={"refresh": second["refresh"]})
    assert other_device.status_code == 200, other_device.text


def test_admin_patch_cannot_overwrite_auth_columns(client, env):
    username = _unique("protecteduser")
    password = "Tasty@12345"
    registered = unwrap(
        client.post(
            "/api/v1/auth/register",
            json={"role": "customer", "username": username, "password": password},
        ),
        201,
    )
    user_id = registered["user"]["id"]
    response = client.patch(
        f"/api/v1/admin/users/{user_id}",
        headers=bearer(env["owner"]),
        json={
            "password_hash": "not-a-bcrypt-hash",
            "failed_attempts": 99,
            "locked_until": "2030-01-01T00:00:00",
            "mfa_secret": "pasted-secret",
            "mfa_enabled": True,
        },
    )
    assert response.status_code == 200, response.text

    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        assert user.locked_until is None
        assert user.failed_attempts == 0
        assert user.mfa_enabled is False
        assert user.password_hash != "not-a-bcrypt-hash"
    finally:
        db.close()

    # The original password still works and the account is not locked.
    relogin = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert relogin.status_code == 200, relogin.text


def test_restaurant_registration_creates_reviewable_verification(client, env):
    username = _unique("reviewkitchen")
    restaurant_name = "QA Review Kitchen " + username[-6:]
    reason = "QA rejection reason " + username
    registered = unwrap(
        client.post(
            "/api/v1/auth/register",
            json={
                "role": "restaurant",
                "username": username,
                "password": "Kitchen@12345",
                "restaurant_name": restaurant_name,
                "phone": "9000000009",
            },
        ),
        201,
    )
    user_id = registered["user"]["id"]

    db = SessionLocal()
    try:
        row = (
            db.query(Verification)
            .filter(
                Verification.user_id == user_id,
                Verification.entity_type == "RESTAURANT",
                Verification.status == "PENDING",
            )
            .first()
        )
        assert row is not None
        verification_id = row.id
    finally:
        db.close()

    restaurant = unwrap(
        client.get(
            f"/api/v1/admin/restaurants?approval_status=PENDING&limit=100",
            headers=bearer(env["owner"]),
        )
    )["items"]
    match = next(item for item in restaurant if item["name"] == restaurant_name)
    decided = client.post(
        f"/api/v1/admin/restaurants/{match['id']}/verify",
        headers=bearer(env["owner"]),
        json={"approve": False, "note": reason},
    )
    assert decided.status_code == 200, decided.text

    db = SessionLocal()
    try:
        reviewed = db.get(Verification, verification_id)
        assert reviewed.status == "REJECTED"
        assert reason in (reviewed.note or "")
        assert reviewed.reviewed_at is not None
        assert isinstance(reviewed.reviewed_at, datetime)
    finally:
        db.close()


def test_delivery_me_exposes_approval_status(client, env):
    me = unwrap(client.get("/api/v1/delivery/me", headers=bearer(env["delivery"])))
    assert me["approval_status"] == "APPROVED"
    assert me["is_approved"] is True
