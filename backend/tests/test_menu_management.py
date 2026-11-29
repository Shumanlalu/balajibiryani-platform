"""Regression tests for kitchen menu management, images and stock consistency."""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.config import settings
from app.db import SessionLocal
from app.models import Item, Order
from app.services import _order_prep_minutes
from tests.conftest import bearer, unwrap


def _register_customer(client: TestClient) -> str:
    username = "stock" + uuid.uuid4().hex[:10]
    registered = unwrap(
        client.post(
            "/api/v1/auth/register",
            json={
                "role": "customer",
                "username": username,
                "password": "Tasty@12345",
                "full_name": "Stock Tester",
            },
        ),
        201,
    )
    return registered["access"]


def _address(client: TestClient, token: str) -> int:
    return unwrap(
        client.post(
            "/api/v1/addresses",
            headers=bearer(token),
            json={
                "label": "Home",
                "line1": "12 Test Street",
                "city": "Bengaluru",
                "pincode": "560001",
                "is_default": True,
            },
        ),
        201,
    )["id"]


def test_restaurant_can_upload_menu_image(client: TestClient, env):
    token = env["restaurant_token"]
    response = client.post(
        "/api/v1/restaurant/mine/uploads/images",
        headers=bearer(token),
        files={"file": ("dish.png", b"\x89PNG\r\n\x1a\nreal-upload-bytes", "image/png")},
    )
    uploaded = unwrap(response, 201)
    assert uploaded["url"].startswith("/uploads/images/")
    stored = settings.upload_dir / uploaded["path"]
    assert stored.is_file()
    assert stored.read_bytes().startswith(b"\x89PNG")
    stored.unlink()

    denied = client.post(
        "/api/v1/restaurant/mine/uploads/images",
        headers=bearer(env["customer"]),
        files={"file": ("dish.png", b"\x89PNG\r\n\x1a\n", "image/png")},
    )
    assert denied.status_code in (403, 404)

    invalid = client.post(
        "/api/v1/restaurant/mine/uploads/images",
        headers=bearer(token),
        files={"file": ("virus.exe", b"not an image", "application/octet-stream")},
    )
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "UPLOAD_INVALID_TYPE"


def test_category_toggle_is_scoped_and_persists(client: TestClient, env):
    token = env["restaurant_token"]
    created = unwrap(
        client.post(
            "/api/v1/restaurant/mine/categories",
            headers=bearer(token),
            json={"name": "Toggle Test", "sort_order": 99},
        ),
        201,
    )
    category_id = created["id"]
    try:
        disabled = unwrap(
            client.post(
                f"/api/v1/restaurant/mine/categories/{category_id}/toggle",
                headers=bearer(token),
                json={"is_active": False},
            )
        )
        assert disabled["is_active"] is False
        rows = unwrap(client.get("/api/v1/restaurant/mine/categories", headers=bearer(token)))["items"]
        assert next(row for row in rows if row["id"] == category_id)["is_active"] is False

        denied = client.post(
            f"/api/v1/restaurant/mine/categories/{category_id}/toggle",
            headers=bearer(env["customer"]),
            json={"is_active": True},
        )
        assert denied.status_code in (401, 403, 404)
    finally:
        assert client.delete(
            f"/api/v1/restaurant/mine/categories/{category_id}", headers=bearer(token)
        ).status_code == 204


def test_tracked_stock_is_reserved_and_restored(client: TestClient, env):
    kitchen = env["restaurant_token"]
    customer = _register_customer(client)
    created = unwrap(
        client.post(
            "/api/v1/restaurant/mine/items",
            headers=bearer(kitchen),
            json={
                "name": "Stock Test Biryani",
                "price_cents": 15000,
                "track_stock": True,
                "stock_qty": 3,
                "prep_time_min": 45,
                "is_vegetarian": True,
            },
        ),
        201,
    )
    item_id = created["id"]
    address_id = _address(client, customer)
    try:
        unwrap(
            client.post(
                "/api/v1/cart/items",
                headers=bearer(customer),
                json={"item_id": item_id, "quantity": 2, "options": []},
            ),
            201,
        )
        order = unwrap(
            client.post(
                "/api/v1/orders",
                headers={**bearer(customer), "Idempotency-Key": uuid.uuid4().hex},
                json={"address_id": address_id, "payment_method": "COD"},
            ),
            201,
        )
        with SessionLocal() as db:
            assert db.get(Item, item_id).stock_qty == 1
            db_order = db.get(Order, order["id"])
            assert _order_prep_minutes(db, db_order) >= 45

        cancelled = unwrap(
            client.post(
                f"/api/v1/orders/{order['id']}/cancel",
                headers=bearer(customer),
                json={"reason": "Stock consistency test"},
            )
        )
        assert cancelled["status"] == "CANCELLED"
        with SessionLocal() as db:
            assert db.get(Item, item_id).stock_qty == 3
            assert db.get(Item, item_id).is_vegetarian is True
    finally:
        assert client.delete(
            f"/api/v1/restaurant/mine/items/{item_id}", headers=bearer(kitchen)
        ).status_code == 204
