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


def test_admin_restaurant_edit_saves_all_editable_fields(client: TestClient, env):
    """Admin restaurant Save writes every form field without touching workflow state."""
    owner = bearer(env["owner"])
    restaurant_id = env["restaurant_id"]
    path = f"/api/v1/admin/restaurants/{restaurant_id}"
    before = unwrap(client.get(path, headers=owner))

    updated = unwrap(
        client.patch(
            path,
            headers=owner,
            json={
                "name": "Balaji Biryani Kitchen Updated",
                "description": "Admin edit test",
                "phone": "9876501111",
                "email": "admin-edit@example.com",
                "city": "Bhubaneswar",
                "pincode": "751001",
                "address_line": "12 Test Road",
                "prep_time_min": 25,
                "capacity": 31,
                "latitude": 20.271912,
                "longitude": 85.840317,
                "geo_accuracy_m": 35,
                "logo_url": "/uploads/images/logo.png",
                "banner_url": "/uploads/images/banner.png",
                "is_open": False,
                "is_paused": True,
                "busy_mode": True,
                "approval_status": "REJECTED",
            },
        )
    )
    assert updated["name"] == "Balaji Biryani Kitchen Updated"
    assert updated["description"] == "Admin edit test"
    assert updated["phone"] == "9876501111"
    assert updated["email"] == "admin-edit@example.com"
    assert updated["city"] == "Bhubaneswar"
    assert updated["pincode"] == "751001"
    assert updated["address_line"] == "12 Test Road"
    assert updated["prep_time_min"] == 25
    assert updated["capacity"] == 31
    assert updated["latitude"] == 20.271912
    assert updated["longitude"] == 85.840317
    assert updated["geo_accuracy_m"] == 35
    assert updated["logo_url"] == "/uploads/images/logo.png"
    assert updated["banner_url"] == "/uploads/images/banner.png"
    assert updated["is_open"] is False
    assert updated["is_paused"] is True
    assert updated["busy_mode"] is True

    after = unwrap(client.get(path, headers=owner))
    assert after["slug"] == before["slug"]
    assert after["approval_status"] == before["approval_status"]
    assert after["verified_at"] == before["verified_at"]

    restore = {
        key: before[key]
        for key in (
            "name", "description", "phone", "email", "city", "pincode", "address_line",
            "prep_time_min", "capacity", "latitude", "longitude", "geo_accuracy_m",
            "logo_url", "banner_url", "is_open", "is_paused", "busy_mode",
        )
    }
    unwrap(client.patch(path, headers=owner, json=restore))


def test_admin_restaurant_edit_rejects_bad_numbers(client: TestClient, env):
    owner = bearer(env["owner"])
    path = f"/api/v1/admin/restaurants/{env['restaurant_id']}"
    before = unwrap(client.get(path, headers=owner))
    for bad in ({"prep_time_min": 0}, {"capacity": -1}, {"capacity": "abc"}, {"prep_time_min": 1.5}):
        response = client.patch(path, headers=owner, json=bad)
        assert response.status_code == 400, response.text
    assert unwrap(client.get(path, headers=owner))["prep_time_min"] == before["prep_time_min"]
    assert unwrap(client.get(path, headers=owner))["capacity"] == before["capacity"]


def test_admin_restaurant_create_generates_slug(client: TestClient, env):
    owner = bearer(env["owner"])
    created = unwrap(
        client.post(
            "/api/v1/admin/restaurants",
            headers=owner,
            json={"name": "Admin Created Kitchen", "city": "Cuttack", "prep_time_min": 12, "capacity": 9},
        ),
        201,
    )
    assert created["slug"] == "admin-created-kitchen"
    assert created["prep_time_min"] == 12
    assert created["capacity"] == 9
    assert client.delete(f"/api/v1/admin/restaurants/{created['id']}", headers=owner).status_code == 204
