"""Regression tests for contact disclosure, live polling and partial menu updates."""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models import Item, Order, User
from tests.conftest import bearer, login, unwrap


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
                "contact": "9876512345",
            },
        ),
        201,
    )["id"]


def _create_order(client: TestClient, env):
    customer = env["customer"]
    address_id = _address(client, customer)
    unwrap(
        client.post(
            "/api/v1/cart/items",
            headers=bearer(customer),
            json={"item_id": env["item_id"], "quantity": 1, "options": []},
        ),
        201,
    )
    return unwrap(
        client.post(
            "/api/v1/orders",
            headers={**bearer(customer), "Idempotency-Key": uuid.uuid4().hex},
            json={"address_id": address_id, "payment_method": "COD"},
        ),
        201,
    )


def _assigned_order(client: TestClient, env) -> Order:
    order = _create_order(client, env)
    oid = order["id"]
    unwrap(client.post(f"/api/v1/admin/orders/{oid}/approve", headers=bearer(env["owner"])))
    unwrap(client.post(f"/api/v1/orders/{oid}/prepare", headers=bearer(env["restaurant_token"])))
    unwrap(client.post(f"/api/v1/orders/{oid}/ready", headers=bearer(env["restaurant_token"])))
    unwrap(
        client.post(
            f"/api/v1/admin/orders/{oid}/assign",
            headers=bearer(env["owner"]),
            json={"partner_id": env["partner_id"]},
        )
    )
    with SessionLocal() as db:
        return db.get(Order, oid)


def test_order_contact_is_scoped_and_audited(client: TestClient, env):
    order = _assigned_order(client, env)
    with SessionLocal() as db:
        partner_phone = db.get(User, env["partner_id"]).phone

    contact = unwrap(
        client.get(f"/api/v1/orders/{order.id}/contact", headers=bearer(env["customer"]))
    )
    assert contact["viewer_role"] == "customer"
    delivery = next(c for c in contact["contacts"] if c["label"] == "Delivery partner")
    assert delivery["phone"] == partner_phone
    assert delivery["tel"].startswith("tel:")
    assert delivery["masked"].startswith("••••")

    rider = unwrap(
        client.get(f"/api/v1/orders/{order.id}/contact", headers=bearer(env["delivery"]))
    )
    assert rider["viewer_role"] == "partner"
    assert any(c["label"] == "Customer" for c in rider["contacts"])

    kitchen = unwrap(
        client.get(f"/api/v1/orders/{order.id}/contact", headers=bearer(env["restaurant_token"]))
    )
    assert kitchen["viewer_role"] == "restaurant"
    assert {c["label"] for c in kitchen["contacts"]} >= {"Customer", "Delivery partner"}

    other = "other" + uuid.uuid4().hex[:8]
    unwrap(
        client.post(
            "/api/v1/auth/register",
            json={
                "role": "customer",
                "username": other,
                "password": "Tasty@12345",
                "full_name": "Other Customer",
            },
        ),
        201,
    )
    denied = client.get(
        f"/api/v1/orders/{order.id}/contact", headers=bearer(login(client, other, "Tasty@12345"))
    )
    assert denied.status_code in (403, 404)

    anonymous = client.get(f"/api/v1/orders/{order.id}/contact")
    assert anonymous.status_code in (401, 403)

    audits = unwrap(client.get("/api/v1/admin/audit?limit=100", headers=bearer(env["owner"])))["items"]
    assert any(row["action"] == "CONTACT_VIEW" for row in audits)

    # Polling payload must never carry private phone numbers.
    tracking = unwrap(
        client.get(f"/api/v1/orders/{order.id}/tracking", headers=bearer(env["customer"]))
    )
    assert "phone" not in str(tracking)


def test_live_deliveries_supports_conditional_polling(client: TestClient, env):
    first = client.get("/api/v1/admin/live-deliveries", headers=bearer(env["owner"]))
    assert first.status_code == 200
    etag = first.headers.get("etag")
    assert etag
    second = client.get(
        "/api/v1/admin/live-deliveries",
        headers={**bearer(env["owner"]), "If-None-Match": etag},
    )
    assert second.status_code == 304
    assert second.headers.get("etag") == etag
    denied = client.get("/api/v1/admin/live-deliveries", headers=bearer(env["customer"]))
    assert denied.status_code == 403


def test_admin_orders_date_filter(client: TestClient, env):
    _create_order(client, env)
    today = date.today().isoformat()
    rows = unwrap(
        client.get(
            f"/api/v1/admin/orders?from={today}&to={today}&limit=100",
            headers=bearer(env["owner"]),
        )
    )
    assert rows["total"] >= 1
    future = (date.today() + timedelta(days=5)).isoformat()
    empty = unwrap(
        client.get(
            f"/api/v1/admin/orders?from={future}&limit=100",
            headers=bearer(env["owner"]),
        )
    )
    assert empty["total"] == 0


def test_partial_item_patch_preserves_other_fields(client: TestClient, env):
    token = env["restaurant_token"]
    created = unwrap(
        client.post(
            "/api/v1/restaurant/mine/items",
            headers=bearer(token),
            json={
                "name": "Patch Test Item",
                "price_cents": 12000,
                "prep_time_min": 12,
                "is_vegetarian": True,
                "track_stock": True,
                "stock_qty": 7,
                "sort_order": 4,
            },
        ),
        201,
    )
    item_id = created["id"]
    try:
        patched = unwrap(
            client.patch(
                f"/api/v1/restaurant/mine/items/{item_id}",
                headers=bearer(token),
                json={"prep_time_min": 33},
            )
        )
        assert patched["prep_time_min"] == 33
        assert patched["price_cents"] == 12000
        assert patched["is_vegetarian"] is True
        assert patched["track_stock"] is True
        assert patched["stock_qty"] == 7
        assert patched["sort_order"] == 4
        category = unwrap(
            client.post(
                "/api/v1/restaurant/mine/categories",
                headers=bearer(token),
                json={"name": "Patch Category", "sort_order": 2},
            ),
            201,
        )
        assigned = unwrap(
            client.patch(
                f"/api/v1/restaurant/mine/items/{item_id}",
                headers=bearer(token),
                json={"category_id": category["id"]},
            )
        )
        assert assigned["category_id"] == category["id"]
        cleared = unwrap(
            client.patch(
                f"/api/v1/restaurant/mine/items/{item_id}",
                headers=bearer(token),
                json={"category_id": None},
            )
        )
        assert cleared["category_id"] is None
        assert cleared["prep_time_min"] == 33
        assert client.delete(
            f"/api/v1/restaurant/mine/categories/{category['id']}", headers=bearer(token)
        ).status_code == 204
        with SessionLocal() as db:
            stored = db.get(Item, item_id)
            assert stored.prep_time_min == 33
            assert stored.stock_qty == 7
            assert stored.category_id is None
    finally:
        assert client.delete(
            f"/api/v1/restaurant/mine/items/{item_id}", headers=bearer(token)
        ).status_code == 204
