"""Core integration tests for auth, RBAC, pricing, state machine and OTP proof."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models import AuditLog, Delivery, Order, Restaurant, User
from tests.conftest import bearer, login, unwrap


def _address(client: TestClient, token: str) -> int:
    return unwrap(
        client.post(
            "/api/v1/addresses",
            headers=bearer(token),
            json={"label": "Home", "line1": "42 Spice Street", "city": "Bengaluru", "pincode": "560001", "is_default": True},
        ),
        201,
    )["id"]


def _add_item(client: TestClient, token: str, item_id: int, option_id: int, quantity: int = 2) -> None:
    unwrap(
        client.post(
            "/api/v1/cart/items",
            headers=bearer(token),
            json={"item_id": item_id, "quantity": quantity, "options": [option_id]},
        ),
        201,
    )


def test_public_catalogue_and_support_config(client: TestClient):
    restaurants = unwrap(client.get("/api/v1/restaurants"))
    assert restaurants["total"] >= 1
    support = unwrap(client.get("/api/v1/support/config"))
    assert support["phone"] and support["email"]
    assert "ORDER_INVALID_STATE" in support["errors"]


def test_auth_register_rbac_cookie_and_refresh(client: TestClient, env):
    payload = {
        "role": "customer",
        "username": "brandnew",
        "password": "Tasty@12345",
        "full_name": "New Friend",
    }
    registered = unwrap(client.post("/api/v1/auth/register", json=payload), 201)
    token = registered["access"]
    assert registered["user"]["is_approved"] is True
    assert unwrap(client.get("/api/v1/auth/me", headers=bearer(token)))["username"] == "brandnew"

    denied = client.get("/api/v1/admin/restaurants", headers=bearer(token))
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN"
    assert denied.json()["error"]["support"]["email"]

    # Web admin UI cookie fallback: same JWT, same permission checks.
    owner_cookie = {"Cookie": f"balajibiryani_admin_token={env['owner']}"}
    assert unwrap(client.get("/api/v1/auth/me", headers=owner_cookie))["username"] == "owner"
    refresh_cookie = {"Cookie": f"balajibiryani_admin_refresh={registered['refresh']}"}
    refreshed = unwrap(client.post("/api/v1/auth/refresh", headers=refresh_cookie))
    assert refreshed["access"] and refreshed["refresh"]

    # Brute-force lockout after five failures.
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"username": "brandnew", "password": "WrongPassword1"})
    locked = client.post("/api/v1/auth/login", json={"username": "brandnew", "password": "WrongPassword1"})
    assert locked.status_code == 423
    assert locked.json()["error"]["code"] == "ACCOUNT_LOCKED"


def test_approval_gate_for_restaurant_signup(client: TestClient, env):
    user = unwrap(
        client.post(
            "/api/v1/auth/register",
            json={
                "role": "restaurant",
                "username": "newkitchen",
                "password": "Kitchen@12345",
                "restaurant_name": "New Kitchen",
                "phone": "9876502222",
            },
        ),
        201,
    )
    assert user["user"]["is_approved"] is False
    token = user["access"]
    pending = client.get("/api/v1/restaurant/mine", headers=bearer(token))
    assert pending.status_code == 403
    assert pending.json()["error"]["code"] == "ACCOUNT_PENDING"

    db = SessionLocal()
    try:
        restaurant = db.query(Restaurant).filter(Restaurant.name == "New Kitchen").one()
    finally:
        db.close()
    unwrap(
        client.post(
            f"/api/v1/admin/restaurants/{restaurant.id}/verify",
            headers=bearer(env["owner"]),
            json={"approve": True, "note": "Looks good"},
        )
    )
    assert unwrap(client.get("/api/v1/restaurant/mine", headers=bearer(token)))["name"] == "New Kitchen"


def test_pricing_idempotency_closed_shop_state_machine_and_otp(env):
    client: TestClient = env["client"]
    cust = bearer(env["customer"])
    owner = bearer(env["owner"])
    resto = bearer(env["restaurant_token"])
    delivery = bearer(env["delivery"])
    address_id = _address(client, env["customer"])

    quote_items = [{"item_id": env["item_id"], "quantity": 2, "options": [env["option_id"]]}]
    quote = unwrap(
        client.post(
            "/api/v1/orders/quote",
            headers=cust,
            json={"restaurant_id": env["restaurant_id"], "address_id": address_id, "items": quote_items},
        )
    )
    assert quote["subtotal_cents"] == 64000  # server-side price, never client supplied
    coupon = unwrap(
        client.post(
            "/api/v1/coupons/validate",
            headers=cust,
            json={"code": "WELCOME10", "restaurant_id": env["restaurant_id"], "subtotal_cents": 64000},
        )
    )
    assert coupon["valid"] and coupon["discount_cents"] == 6400

    _add_item(client, env["customer"], env["item_id"], env["option_id"])

    # Closed restaurant rejection.
    unwrap(
        client.post(
            "/api/v1/restaurant/mine/toggle",
            headers=resto,
            json={"field": "is_open", "value": False},
        )
    )
    closed = client.post(
        "/api/v1/orders",
        headers={**cust, "Idempotency-Key": "closed-key"},
        json={"address_id": address_id, "payment_method": "MOCK"},
    )
    assert closed.status_code == 409
    assert closed.json()["error"]["code"] == "RESTAURANT_CLOSED"
    unwrap(
        client.post(
            "/api/v1/restaurant/mine/toggle",
            headers=resto,
            json={"field": "is_open", "value": True},
        )
    )

    create_body = {
        "address_id": address_id,
        "payment_method": "MOCK",
        "coupon_code": "WELCOME10",
    }
    headers = {**cust, "Idempotency-Key": "order-key-1"}
    first = unwrap(client.post("/api/v1/orders", headers=headers, json=create_body), 201)
    duplicate = unwrap(client.post("/api/v1/orders", headers=headers, json=create_body), 200)
    assert first["id"] == duplicate["id"]
    assert first["discount_cents"] == 6400
    assert first["tax_cents"] == 2880
    assert first["total_cents"] == first["subtotal_cents"] - 6400 + 3000 + 1500 + 2880
    assert first["status"] == "PENDING_APPROVAL"
    order_id = first["id"]

    # Chat is sealed until a delivery is actually active.
    chat_locked = client.get(f"/api/v1/orders/{order_id}/chat", headers=cust)
    assert chat_locked.status_code == 409
    assert chat_locked.json()["error"]["code"] == "CHAT_CLOSED"

    unwrap(client.post(f"/api/v1/admin/orders/{order_id}/approve", headers=owner))
    # No restaurant-side approval route exists; the central approval gate is the only path.
    illegal = client.post(f"/api/v1/orders/{order_id}/accept", headers=resto)
    assert illegal.status_code in (404, 405)
    unwrap(client.post(f"/api/v1/orders/{order_id}/prepare", headers=resto))
    unwrap(client.post(f"/api/v1/orders/{order_id}/ready", headers=resto))

    assigned = unwrap(
        client.post(
            f"/api/v1/admin/orders/{order_id}/assign",
            headers=owner,
            json={"partner_id": env["partner_id"]},
        )
    )
    assignment_id = assigned["assignment"]["id"]
    unwrap(client.post(f"/api/v1/delivery/assignments/{assignment_id}/accept", headers=delivery))
    unwrap(
        client.post(f"/api/v1/orders/{order_id}/chat", headers=cust, json={"body": "No onions please"}),
        201,
    )
    assert unwrap(client.get(f"/api/v1/orders/{order_id}/chat", headers=cust))["total"] >= 1

    db = SessionLocal()
    try:
        delivery_row = db.query(Delivery).filter(Delivery.order_id == order_id).one()
        delivery_id, pickup_otp = delivery_row.id, delivery_row.pickup_otp
    finally:
        db.close()
    unwrap(
        client.post(
            f"/api/v1/deliveries/{delivery_id}/pickup",
            headers=delivery,
            json={"pickup_otp": pickup_otp},
        )
    )
    db = SessionLocal()
    try:
        delivery_otp = db.query(Delivery).filter(Delivery.id == delivery_id).one().delivery_otp
    finally:
        db.close()
    wrong = client.post(
        f"/api/v1/deliveries/{delivery_id}/delivered",
        headers=delivery,
        json={"delivery_otp": "000000"},
    )
    assert wrong.status_code == 400
    assert wrong.json()["error"]["code"] == "INVALID_DELIVERY_OTP"
    unwrap(
        client.post(
            f"/api/v1/deliveries/{delivery_id}/delivered",
            headers=delivery,
            json={"delivery_otp": delivery_otp, "proof_note": "Handed to customer"},
        )
    )
    detail = unwrap(client.get(f"/api/v1/orders/{order_id}", headers=cust))
    assert detail["status"] == "DELIVERED"
    assert len(detail["events"]) >= 7
    assert unwrap(client.get("/api/v1/delivery/earnings", headers=delivery))["total_cents"] >= 3000
    review = unwrap(
        client.post(f"/api/v1/orders/{order_id}/review", headers=cust, json={"rating": 5, "comment": "Lovely!"}),
        201,
    )
    assert review["rating"] == 5
    assert unwrap(client.get("/api/v1/notifications", headers=cust))["total"] >= 1


def test_admin_cancel_refund_and_approval_gate(env):
    client: TestClient = env["client"]
    cust = bearer(env["customer"])
    address_id = _address(client, env["customer"])
    _add_item(client, env["customer"], env["item_id"], env["option_id"], quantity=1)
    order = unwrap(
        client.post(
            "/api/v1/orders",
            headers={**cust, "Idempotency-Key": "order-key-2"},
            json={"address_id": address_id, "payment_method": "MOCK"},
        ),
        201,
    )
    # A restaurant must not be able to approve its own order.
    gate = client.post(f"/api/v1/orders/{order['id']}/accept", headers=bearer(env["restaurant_token"]))
    assert gate.status_code in (403, 404, 409)
    approved = unwrap(
        client.post(
            f"/api/v1/admin/orders/{order['id']}/approve",
            headers=bearer(env["owner"]),
            json={},
        )
    )
    assert approved["status"] == "APPROVED"
    cancelled = unwrap(
        client.post(
            f"/api/v1/admin/orders/{order['id']}/cancel",
            headers=bearer(env["owner"]),
            json={"reason": "Customer changed plans"},
        )
    )
    assert cancelled["status"] == "CANCELLED"
    refunds = unwrap(client.get("/api/v1/admin/refunds", headers=bearer(env["owner"])))
    assert any(refund["order_id"] == order["id"] for refund in refunds["items"])


def test_restricted_admin_message_access(env):
    client: TestClient = env["client"]
    db = SessionLocal()
    try:
        order_id = db.query(Order).filter(Order.status == "DELIVERED").first().id
    finally:
        db.close()
    denied = client.get(
        "/api/v1/admin/messages",
        headers=bearer(env["customer"]),
        params={"order_id": order_id, "reason": "curious"},
    )
    assert denied.status_code == 403
    no_reason = client.get(
        "/api/v1/admin/messages", headers=bearer(env["owner"]), params={"order_id": order_id, "reason": "  "}
    )
    assert no_reason.status_code == 400
    allowed = unwrap(
        client.get(
            "/api/v1/admin/messages",
            headers=bearer(env["owner"]),
            params={"order_id": order_id, "reason": "support investigation"},
        )
    )
    assert allowed["audited"] is True
    db = SessionLocal()
    try:
        assert db.query(AuditLog).filter(AuditLog.action == "read_messages").count() >= 1
    finally:
        db.close()


def test_admin_payments_refunds_and_config_plain_values(env):
    client: TestClient = env["client"]
    owner = bearer(env["owner"])
    payments = unwrap(client.get("/api/v1/admin/payments", headers=owner))
    assert payments["total"] >= 1
    refunds = unwrap(client.get("/api/v1/admin/refunds", headers=owner))
    assert refunds["total"] >= 0
    configs = unwrap(client.get("/api/v1/admin/configs", headers=owner))
    assert any(entry["key"] == "support.phone" for entry in configs["items"])
    patched = unwrap(
        client.patch(
            "/api/v1/admin/configs/support.phone",
            headers=owner,
            json={"value": "+91 1800 999 0000"},
        )
    )
    assert patched["value"] == "+91 1800 999 0000"
    assert unwrap(client.get("/api/v1/support/config"))["phone"] == "+91 1800 999 0000"
