"""Location and live-tracking integration tests (zero paid services)."""
from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import uuid
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models import Delivery, DeliveryLocation, Order
from app.models import utcnow
from tests.conftest import bearer, unwrap

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _address(client: TestClient, token: str, lat: float, lng: float) -> int:
    return unwrap(
        client.post(
            "/api/v1/addresses",
            headers=bearer(token),
            json={
                "label": "Home",
                "line1": "42 Spice Street",
                "line2": "Flat 3",
                "landmark": "Near tank",
                "city": "Bhubaneswar",
                "pincode": "751001",
                "full_name": "Test Customer",
                "house": "42",
                "street": "Spice Street",
                "area": "Old Town",
                "district": "Khordha",
                "state": "Odisha",
                "contact": "9876501234",
                "latitude": lat,
                "longitude": lng,
                "accuracy_m": 18,
                "location_source": "gps",
                "formatted_address": "42 Spice Street, Old Town, Bhubaneswar",
                "is_default": True,
            },
        ),
        201,
    )["id"]


def _active_delivery(client: TestClient, env, lat: float, lng: float):
    cust = bearer(env["customer"])
    owner = bearer(env["owner"])
    resto = bearer(env["restaurant_token"])
    delivery = bearer(env["delivery"])
    key = f"location-e2e-{uuid.uuid4()}"
    address_id = _address(client, env["customer"], lat, lng)
    unwrap(
        client.post(
            "/api/v1/cart/items",
            headers=cust,
            json={"item_id": env["item_id"], "quantity": 1, "options": [env["option_id"]]},
        ),
        201,
    )
    order = unwrap(
        client.post(
            "/api/v1/orders",
            headers={**cust, "Idempotency-Key": key},
            json={"address_id": address_id, "payment_method": "MOCK"},
        ),
        201,
    )
    unwrap(client.post(f"/api/v1/admin/orders/{order['id']}/approve", headers=owner))
    unwrap(client.post(f"/api/v1/orders/{order['id']}/prepare", headers=resto))
    unwrap(client.post(f"/api/v1/orders/{order['id']}/ready", headers=resto))
    assigned = unwrap(
        client.post(
            f"/api/v1/admin/orders/{order['id']}/assign",
            headers=owner,
            json={"partner_id": env["partner_id"]},
        )
    )
    unwrap(client.post("/api/v1/delivery/availability", headers=delivery, json={"online": True}))
    assignment_id = assigned["assignment"]["id"]
    unwrap(client.post(f"/api/v1/delivery/assignments/{assignment_id}/accept", headers=delivery))
    return order["id"], assignment_id


def test_address_coordinates_are_validated_and_preserved(client: TestClient, env):
    lat, lng = 20.271912, 85.840317
    address_id = _address(client, env["customer"], lat, lng)
    detail = unwrap(client.get("/api/v1/addresses", headers=bearer(env["customer"])))["items"]
    row = next(item for item in detail if item["id"] == address_id)
    assert row["latitude"] == lat
    assert row["longitude"] == lng
    assert row["accuracy_m"] == 18
    assert row["state"] == "Odisha"
    assert row["formatted_address"]

    bad = client.post(
        "/api/v1/addresses",
        headers=bearer(env["customer"]),
        json={"line1": "Bad", "latitude": 200, "longitude": 85},
    )
    assert bad.status_code == 422


def test_restaurant_pickup_point_can_be_confirmed(client: TestClient, env):
    """The kitchen pin is explicit; tracking never invents a pickup address."""
    changed = client.patch(
        "/api/v1/restaurant/mine",
        headers=bearer(env["restaurant_token"]),
        json={"latitude": 12.9716, "longitude": 77.5946, "geo_accuracy_m": 25},
    )
    assert changed.status_code == 200
    mine = unwrap(client.get("/api/v1/restaurant/mine", headers=bearer(env["restaurant_token"])))
    assert mine["latitude"] == 12.9716
    assert mine["longitude"] == 77.5946
    invalid = client.patch(
        "/api/v1/restaurant/mine",
        headers=bearer(env["restaurant_token"]),
        json={"latitude": 200, "longitude": 77.5946},
    )
    assert invalid.status_code == 422


def test_geo_proxy_degrades_honestly_without_paid_apis(client: TestClient, env, monkeypatch):
    from app import services

    monkeypatch.setattr(services, "_geo_get_json", lambda *_args, **_kwargs: None)
    token = bearer(env["customer"])

    from fastapi.testclient import TestClient
    from app.main import app

    # A fresh client has no admin cookies; the shared session-scoped client may.
    with TestClient(app) as anonymous:
        unauthenticated = anonymous.get(
            "/api/v1/geo/reverse", params={"latitude": 20.9517, "longitude": 85.0985}
        )
    assert unauthenticated.status_code == 401
    reverse = unwrap(
        client.get(
            "/api/v1/geo/reverse",
            headers=token,
            params={"latitude": 20.9517, "longitude": 85.0985},
        )
    )
    assert reverse["found"] is False
    assert reverse["source"] in {"unavailable", "invalid"}

    search = unwrap(
        client.get(
            "/api/v1/geo/search",
            headers=token,
            params={"q": f"Unique Test Lane {uuid.uuid4().hex[:8]}", "limit": 5},
        )
    )
    assert search["items"] == []

    route = unwrap(
        client.get(
            "/api/v1/geo/route",
            headers=token,
            params={
                "from_lat": 20.271,
                "from_lng": 85.84,
                "to_lat": 20.462,
                "to_lng": 85.891,
            },
        )
    )
    assert route["available"] is False
    assert route["source"] == "straight_line_fallback"
    assert route["duration_s"] is None
    assert route["distance_m"] > 0


def test_scoped_live_tracking_etag_stale_and_terminal_stop(env):
    client: TestClient = env["client"]
    cust = bearer(env["customer"])
    delivery = bearer(env["delivery"])
    owner = bearer(env["owner"])
    order_id, assignment_id = _active_delivery(client, env, 20.271912, 85.840317)

    # Another role must not see this customer's tracking view.
    denied = client.get(f"/api/v1/orders/{order_id}/tracking", headers=bearer(env["restaurant_token"]))
    assert denied.status_code in (403, 404)

    # A partner cannot post location for an assignment that is not theirs.
    wrong = client.post(
        f"/api/v1/delivery/assignments/{assignment_id}/location",
        headers=cust,
        json={"latitude": 20.27, "longitude": 85.84},
    )
    assert wrong.status_code in (403, 404)

    first = unwrap(
        client.post(
            f"/api/v1/delivery/assignments/{assignment_id}/location",
            headers=delivery,
            json={"latitude": 20.2721, "longitude": 85.8412, "accuracy_m": 22, "source": "gps"},
        )
    )
    assert first["accepted"] is True

    too_poor = client.post(
        f"/api/v1/delivery/assignments/{assignment_id}/location",
        headers=delivery,
        json={"latitude": 20.2722, "longitude": 85.8413, "accuracy_m": 900},
    )
    assert too_poor.status_code == 400
    assert too_poor.json()["error"]["code"] == "LOCATION_ACCURACY_POOR"

    too_fast = client.post(
        f"/api/v1/delivery/assignments/{assignment_id}/location",
        headers=delivery,
        json={"latitude": 20.2722, "longitude": 85.8413, "accuracy_m": 22},
    )
    assert too_fast.status_code == 429
    assert too_fast.json()["error"]["code"] == "LOCATION_TOO_FAST"

    response = client.get(f"/api/v1/orders/{order_id}/tracking", headers=cust)
    payload = unwrap(response)
    assert payload["order_id"] == order_id
    assert payload["location"]["available"] is True
    assert payload["location"]["latitude"] == 20.2721
    assert payload["location"]["partner_id"] == env["partner_id"]
    assert payload["location"]["is_stale"] is False
    etag = response.headers["ETag"]
    assert response.headers["Cache-Control"] == "no-store"
    cached = client.get(
        f"/api/v1/orders/{order_id}/tracking",
        headers={**cust, "If-None-Match": etag},
    )
    assert cached.status_code == 304

    restaurant_view = unwrap(
        client.get(f"/api/v1/restaurant/orders/{order_id}/tracking", headers=bearer(env["restaurant_token"]))
    )
    assert restaurant_view["order_id"] == order_id
    partner_view = unwrap(
        client.get(f"/api/v1/delivery/assignments/{assignment_id}/tracking", headers=delivery)
    )
    assert partner_view["location"]["latitude"] == 20.2721

    live = unwrap(client.get("/api/v1/admin/live-deliveries", headers=owner))
    assert any(item["order_id"] == order_id for item in live["items"])
    live_denied = client.get("/api/v1/admin/live-deliveries", headers=cust)
    assert live_denied.status_code == 403

    db = SessionLocal()
    try:
        row = db.query(DeliveryLocation).filter(DeliveryLocation.order_id == order_id).one()
        row.recorded_at = utcnow() - timedelta(seconds=180)
        db.commit()
        db.refresh(row)
        old_recorded_at = row.recorded_at
    finally:
        db.close()
    stale = unwrap(client.get(f"/api/v1/orders/{order_id}/tracking", headers=cust))
    assert stale["location"]["is_stale"] is True

    db = SessionLocal()
    try:
        row = db.query(DeliveryLocation).filter(DeliveryLocation.order_id == order_id).one()
        row.recorded_at = old_recorded_at
        db.commit()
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
        # Delivery OTP is generated at pickup, not at assignment acceptance.
        delivery_otp = db.query(Delivery).filter(Delivery.id == delivery_id).one().delivery_otp
    finally:
        db.close()
    unwrap(
        client.post(
            f"/api/v1/deliveries/{delivery_id}/delivered",
            headers=delivery,
            json={"delivery_otp": delivery_otp, "proof_note": "Location test handoff"},
        )
    )
    final = unwrap(client.get(f"/api/v1/orders/{order_id}/tracking", headers=cust))
    assert final["status"] == "DELIVERED"
    assert final["location"]["available"] is False
    assert final["location"]["latitude"] is None
    db = SessionLocal()
    try:
        assert db.query(DeliveryLocation).filter(DeliveryLocation.order_id == order_id).count() == 0
    finally:
        db.close()
    closed = client.post(
        f"/api/v1/delivery/assignments/{assignment_id}/location",
        headers=delivery,
        json={"latitude": 20.2722, "longitude": 85.8413},
    )
    assert closed.status_code == 409


def test_additive_migration_preserves_legacy_rows():
    """A pre-location SQLite file must migrate without rewriting existing data."""
    import tempfile

    legacy = Path(tempfile.mkdtemp(prefix="balajibiryani-legacy-")) / "legacy.db"
    con = sqlite3.connect(legacy)
    con.executescript(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY, username VARCHAR(100) NOT NULL,
            password_hash VARCHAR(255) NOT NULL, full_name VARCHAR(200),
            is_approved BOOLEAN DEFAULT 0 NOT NULL, phone VARCHAR(40),
            created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL
        );
        CREATE TABLE configs (
            key VARCHAR(150) PRIMARY KEY, value_json TEXT NOT NULL,
            description TEXT, updated_by INTEGER, updated_at DATETIME NOT NULL
        );
        CREATE TABLE addresses (
            id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, label VARCHAR(100),
            line1 VARCHAR(300) NOT NULL, line2 VARCHAR(300), landmark VARCHAR(200),
            city VARCHAR(120), pincode VARCHAR(20), instructions TEXT,
            is_default BOOLEAN NOT NULL, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL
        );
        CREATE TABLE deliveries (
            id INTEGER PRIMARY KEY, order_id INTEGER UNIQUE NOT NULL, partner_id INTEGER,
            status VARCHAR(30) NOT NULL, pickup_otp VARCHAR(12), delivery_otp VARCHAR(12),
            proof_json TEXT NOT NULL, failed_attempts INTEGER NOT NULL, note TEXT,
            accepted_at DATETIME, picked_at DATETIME, delivered_at DATETIME, created_at DATETIME NOT NULL
        );
        INSERT INTO users (id, username, password_hash, full_name, is_approved, created_at, updated_at)
            VALUES (1, 'legacy', 'hash', 'Legacy User', 1, '2025-01-01 00:00:00', '2025-01-01 00:00:00');
        INSERT INTO addresses (id, user_id, label, line1, city, pincode, is_default, created_at, updated_at)
            VALUES (7, 1, 'Home', 'Legacy Address 7', 'Cuttack', '753001', 1,
                    '2025-01-01 00:00:00', '2025-01-01 00:00:00');
        """
    )
    con.commit()
    con.close()

    env = dict(os.environ)
    env["BALAJI_DATABASE_URL"] = f"sqlite:///{legacy.as_posix()}"
    env["BALAJI_ENV"] = "test"
    script = """
from app.db import init_db
import os, sqlite3
init_db()
con = sqlite3.connect(os.environ['BALAJI_DATABASE_URL'].replace('sqlite:///', ''))
columns = {row[1] for row in con.execute('PRAGMA table_info(addresses)')}
required = {'latitude', 'longitude', 'accuracy_m', 'location_source', 'formatted_address',
            'full_name', 'house', 'street', 'area', 'district', 'state', 'contact'}
assert required <= columns, required - columns
tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
assert {'delivery_locations', 'geocode_cache'} <= tables
assert con.execute('SELECT line1 FROM addresses WHERE id=7').fetchone()[0] == 'Legacy Address 7'
assert con.execute("SELECT value_json FROM configs WHERE key='schema.version'").fetchone()[0] == '3'
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
