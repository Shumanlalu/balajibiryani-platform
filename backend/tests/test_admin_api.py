"""Admin JSON API coverage: generic CRUD, roles, backups, audio, maintenance."""
from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import bearer, unwrap


def test_generic_admin_crud(client: TestClient, env):
    owner = bearer(env["owner"])
    coupon = unwrap(
        client.post(
            "/api/v1/admin/coupons",
            headers=owner,
            json={
                "code": "ADMINTEST",
                "type": "FIXED",
                "value": 50,
                "min_order_cents": 100,
                "usage_limit": 5,
                "is_active": True,
            },
        ),
        201,
    )
    assert coupon["code"] == "ADMINTEST"
    patched = unwrap(
        client.patch(f"/api/v1/admin/coupons/{coupon['id']}", headers=owner, json={"is_active": False})
    )
    assert patched["is_active"] is False
    listed = unwrap(client.get("/api/v1/admin/coupons", headers=owner))
    assert any(item["id"] == coupon["id"] for item in listed["items"])
    assert client.delete(f"/api/v1/admin/coupons/{coupon['id']}", headers=owner).status_code == 204


def test_roles_and_user_role_assignment(client: TestClient, env):
    owner = bearer(env["owner"])
    role = unwrap(
        client.post(
            "/api/v1/admin/roles",
            headers=owner,
            json={"name": "TEST_AUDITOR", "description": "Temporary test role"},
        ),
        201,
    )
    unwrap(
        client.post(
            f"/api/v1/admin/roles/{role['id']}/permissions",
            headers=owner,
            json={"permission_codes": ["audit.view"]},
        )
    )
    users = unwrap(client.get("/api/v1/admin/users?username=customer2", headers=owner))
    user_id = users["items"][0]["id"]
    updated = unwrap(
        client.post(
            f"/api/v1/admin/users/{user_id}/roles",
            headers=owner,
            json={"role_codes": ["TEST_AUDITOR"]},
        )
    )
    assert "TEST_AUDITOR" in updated["roles"]
    assert "audit.view" in updated["permissions"]
    assert client.delete(f"/api/v1/admin/roles/{role['id']}", headers=owner).status_code == 204


def test_backup_audio_and_maintenance(client: TestClient, env):
    owner = bearer(env["owner"])
    backup = unwrap(client.post("/api/v1/admin/backups", headers=owner), 201)
    assert backup["size_bytes"] > 0
    backups = unwrap(client.get("/api/v1/admin/backups", headers=owner))
    assert any(item["id"] == backup["id"] for item in backups["items"])

    audio = unwrap(
        client.post(
            "/api/v1/admin/audio",
            headers=owner,
            data={"event_code": "TEST_BEEP", "name": "Test beep", "is_enabled": "true", "volume": "60"},
            files={"file": ("beep.mp3", b"ID3-test-audio", "audio/mpeg")},
        ),
        201,
    )
    assert audio["event_code"] == "TEST_BEEP"
    streamed = client.get("/api/v1/audio/TEST_BEEP")
    assert streamed.status_code == 200
    assert streamed.content == b"ID3-test-audio"
    assert client.delete(f"/api/v1/admin/audio/{audio['id']}", headers=owner).status_code == 204

    maintenance = unwrap(
        client.post(
            "/api/v1/admin/maintenance",
            headers=owner,
            json={"enabled": True, "message": "Chai break"},
        )
    )
    assert maintenance["enabled"] is True
    assert unwrap(client.get("/api/v1/support/config"))["maintenance"]["enabled"] is True
    unwrap(
        client.post(
            "/api/v1/admin/maintenance",
            headers=owner,
            json={"enabled": False, "message": "Back to work"},
        )
    )
