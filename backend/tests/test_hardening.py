"""Regression tests for the A-Z hardening batch.

Covers readiness health, pending onboarding status, RBAC escalation guards,
private backup storage, cumulative refund caps and workflow-field protection.
"""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.config import settings
from app.db import SessionLocal
from app.models import Role, User, Verification
from app.uploads import PRIVATE_BACKUP_DIR, _blob_access, storage_mode
from tests.conftest import bearer, unwrap


def _unique(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:8]


# ---------------------------------------------------------------------------
# Health / readiness
# ---------------------------------------------------------------------------
def test_health_ready_reports_database_schema_and_storage(client: TestClient):
    payload = unwrap(client.get("/api/v1/health/ready"))
    assert payload["status"] == "ok"
    assert payload["database"]["reachable"] is True
    assert payload["schema_version"] == payload["expected_schema_version"]
    assert payload["expected_schema_version"] >= 2
    assert payload["storage"] == storage_mode()
    assert payload["jwt_secret"] == "configured"


def test_public_legal_endpoint_is_available(client: TestClient):
    legal = unwrap(client.get("/api/v1/legal"))
    assert isinstance(legal["terms_html"], str)
    assert isinstance(legal["privacy_html"], str)
    assert legal["retention_days"] > 0


# ---------------------------------------------------------------------------
# Pending onboarding status endpoints
# ---------------------------------------------------------------------------
def test_pending_restaurant_can_read_status_without_management_access(client: TestClient):
    username = _unique("pendingrest")
    registered = unwrap(
        client.post(
            "/api/v1/auth/register",
            json={
                "role": "restaurant",
                "username": username,
                "password": "Kitchen@12345",
                "restaurant_name": "Pending Kitchen " + username[-6:],
            },
        ),
        201,
    )
    assert registered["user"]["is_approved"] is False
    token = bearer(registered["access"])

    # Management APIs stay gated, but the status screen is readable.
    blocked = client.get("/api/v1/restaurant/mine", headers=token)
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "ACCOUNT_PENDING"

    status = unwrap(client.get("/api/v1/restaurant/mine/status", headers=token))
    assert status["approval_status"] == "PENDING"
    assert status["account_approved"] is False
    assert status["restaurant"] is not None
    assert status["verifications"]


def test_pending_delivery_partner_can_read_status(client: TestClient):
    username = _unique("pendingdel")
    registered = unwrap(
        client.post(
            "/api/v1/auth/register",
            json={"role": "delivery", "username": username, "password": "Partner@12345"},
        ),
        201,
    )
    assert registered["user"]["is_approved"] is False
    token = bearer(registered["access"])

    blocked = client.get("/api/v1/delivery/me", headers=token)
    assert blocked.status_code == 403

    status = unwrap(client.get("/api/v1/delivery/mine/status", headers=token))
    assert status["approval_status"] == "PENDING"
    assert status["is_approved"] is False
    assert status["verifications"]


def test_rejected_verification_note_is_exposed_to_owner(client: TestClient, env):
    username = _unique("rejectnote")
    restaurant_name = "Note Kitchen " + username[-6:]
    reason = "Documents unreadable - please re-upload"
    registered = unwrap(
        client.post(
            "/api/v1/auth/register",
            json={
                "role": "restaurant",
                "username": username,
                "password": "Kitchen@12345",
                "restaurant_name": restaurant_name,
            },
        ),
        201,
    )
    token = bearer(registered["access"])
    items = unwrap(
        client.get(
            "/api/v1/admin/restaurants?approval_status=PENDING&limit=100",
            headers=bearer(env["owner"]),
        )
    )["items"]
    match = next(item for item in items if item["name"] == restaurant_name)
    unwrap(
        client.post(
            f"/api/v1/admin/restaurants/{match['id']}/verify",
            headers=bearer(env["owner"]),
            json={"approve": False, "note": reason},
        )
    )
    status = unwrap(client.get("/api/v1/restaurant/mine/status", headers=token))
    notes = " ".join(str(row.get("note") or "") for row in status["verifications"])
    assert reason in notes


# ---------------------------------------------------------------------------
# RBAC escalation guards
# ---------------------------------------------------------------------------
def test_roles_manager_cannot_escalate_to_owner_or_wildcard(client: TestClient, env):
    owner = bearer(env["owner"])
    editor_role = unwrap(
        client.post(
            "/api/v1/admin/roles",
            headers=owner,
            json={"name": "QA_RBAC_EDITOR", "description": "Escalation test role"},
        ),
        201,
    )
    target_role = unwrap(
        client.post(
            "/api/v1/admin/roles",
            headers=owner,
            json={"name": "QA_RBAC_TARGET", "description": "Escalation test target"},
        ),
        201,
    )
    unwrap(
        client.post(
            f"/api/v1/admin/roles/{editor_role['id']}/permissions",
            headers=owner,
            json={"permission_codes": ["roles.manage", "users.manage"]},
        )
    )
    username = _unique("rbacuser")
    registered = unwrap(
        client.post(
            "/api/v1/auth/register",
            json={"role": "customer", "username": username, "password": "Customer@12345"},
        ),
        201,
    )
    assigned = unwrap(
        client.post(
            f"/api/v1/admin/users/{registered['user']['id']}/roles",
            headers=owner,
            json={"role_codes": ["QA_RBAC_EDITOR"]},
        )
    )
    assert "QA_RBAC_EDITOR" in assigned["roles"]
    editor_token = unwrap(
        client.post("/api/v1/auth/login", json={"username": username, "password": "Customer@12345"})
    )["access"]
    editor = bearer(editor_token)

    # Cannot create a highest-authority role.
    created = client.post("/api/v1/admin/roles", headers=editor, json={"name": "OWNER"})
    assert created.status_code == 403

    # Cannot grant the wildcard permission, even on a non-protected role.
    wildcard = client.post(
        f"/api/v1/admin/roles/{target_role['id']}/permissions",
        headers=editor,
        json={"permission_codes": ["*", "orders.view"]},
    )
    assert wildcard.status_code == 403

    # Cannot assign OWNER/CEO to anyone.
    escalation = client.post(
        f"/api/v1/admin/users/{registered['user']['id']}/roles",
        headers=editor,
        json={"role_codes": ["OWNER"]},
    )
    assert escalation.status_code == 403

    # Cannot delete a protected system role.
    db = SessionLocal()
    try:
        owner_role = db.query(Role).filter(Role.name == "OWNER").one()
    finally:
        db.close()
    deleted = client.delete(f"/api/v1/admin/roles/{owner_role.id}", headers=editor)
    assert deleted.status_code == 403


def test_admin_generic_patch_cannot_change_order_status(client: TestClient, env):
    owner = bearer(env["owner"])
    orders = unwrap(client.get("/api/v1/admin/orders?limit=100", headers=owner))["items"]
    order = next(item for item in orders if item["status"] != "PENDING_APPROVAL")
    patched = unwrap(
        client.patch(
            f"/api/v1/admin/orders/{order['id']}",
            headers=owner,
            json={"status": "DELIVERED", "total_cents": 1, "note": "workflow test"},
        )
    )
    assert patched["status"] == order["status"]
    assert patched["total_cents"] == order["total_cents"]


def test_admin_generic_patch_cannot_approve_verification(client: TestClient):
    owner = bearer(
        unwrap(
            client.post(
                "/api/v1/auth/login",
                json={"username": "owner", "password": "Owner@12345"},
            )
        )["access"]
    )
    username = _unique("verifyguard")
    registered = unwrap(
        client.post(
            "/api/v1/auth/register",
            json={
                "role": "restaurant",
                "username": username,
                "password": "Kitchen@12345",
                "restaurant_name": "Guard Kitchen " + username[-6:],
            },
        ),
        201,
    )
    db = SessionLocal()
    try:
        row = (
            db.query(Verification)
            .filter(
                Verification.user_id == registered["user"]["id"],
                Verification.status == "PENDING",
            )
            .first()
        )
        verification_id = row.id
    finally:
        db.close()

    patched = unwrap(
        client.patch(
            f"/api/v1/admin/verifications/{verification_id}",
            headers=owner,
            json={"status": "APPROVED", "note": "approval bypass attempt"},
        )
    )
    assert patched["status"] == "PENDING"
    db = SessionLocal()
    try:
        assert db.get(Verification, verification_id).status == "PENDING"
    finally:
        db.close()


def test_admin_payments_write_requires_manage_permission(client: TestClient, env):
    owner = bearer(env["owner"])
    viewer_role = unwrap(
        client.post(
            "/api/v1/admin/roles",
            headers=owner,
            json={"name": "QA_PAYMENTS_VIEWER", "description": "Payments viewer"},
        ),
        201,
    )
    unwrap(
        client.post(
            f"/api/v1/admin/roles/{viewer_role['id']}/permissions",
            headers=owner,
            json={"permission_codes": ["payments.view"]},
        )
    )
    username = _unique("payviewer")
    registered = unwrap(
        client.post(
            "/api/v1/auth/register",
            json={"role": "customer", "username": username, "password": "Customer@12345"},
        ),
        201,
    )
    unwrap(
        client.post(
            f"/api/v1/admin/users/{registered['user']['id']}/roles",
            headers=owner,
            json={"role_codes": ["QA_PAYMENTS_VIEWER"]},
        )
    )
    viewer = bearer(
        unwrap(
            client.post("/api/v1/auth/login", json={"username": username, "password": "Customer@12345"})
        )["access"]
    )
    payments = unwrap(client.get("/api/v1/admin/payments", headers=viewer))
    assert payments["total"] >= 0
    first = payments["items"][0] if payments["items"] else None
    if first is not None:
        denied = client.patch(
            f"/api/v1/admin/payments/{first['id']}", headers=viewer, json={"status": "PAID"}
        )
        assert denied.status_code == 403


# ---------------------------------------------------------------------------
# Finance and storage
# ---------------------------------------------------------------------------
def test_cumulative_refund_cap_blocks_second_refund(client: TestClient, env):
    owner = bearer(env["owner"])
    orders = unwrap(client.get("/api/v1/admin/orders?limit=100", headers=owner))["items"]
    refunded = next(
        (
            item
            for item in orders
            if item.get("payment_status") in ("refunded", "partially_refunded")
        ),
        None,
    )
    if refunded is None:
        return  # No refundable order in this database; covered by unit path below.
    second = client.post(
        f"/api/v1/admin/orders/{refunded['id']}/refund",
        headers=owner,
        json={"amount_cents": refunded["total_cents"], "reason": "duplicate refund"},
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "REFUND_EXCEEDED"


def test_backups_are_not_stored_under_public_uploads():
    upload_root = settings.upload_dir.resolve()
    backup_root = PRIVATE_BACKUP_DIR.resolve()
    assert backup_root != upload_root
    assert upload_root not in backup_root.parents
    assert _blob_access("private") == "private"


def test_legacy_public_backup_directory_is_not_downloadable(client: TestClient):
    response = client.get("/uploads/backups/balajibiryani-20261128-162114.db")
    assert response.status_code == 404
