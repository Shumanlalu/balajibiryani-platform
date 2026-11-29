"""Explicit A–L acceptance checks for the zero-paid location/tracking stack.

Usage:
  python scripts/location_acceptance.py [base_url] [sqlite_db_path]

Runs against a seeded local server. It creates only test rows and removes the
single temporary address/location row it owns; it never resets or deletes real
data.
"""
from __future__ import annotations

import sqlite3
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/") + "/api/v1"
ROOT = BASE.rsplit("/api/v1", 1)[0]
DB_PATH = Path(
    sys.argv[2]
    if len(sys.argv) > 2
    else "S:/balajibiryani-platform/backend/data/location_final_check.db"
)
results: list[tuple[str, str, bool, str]] = []


def check(group: str, name: str, condition: bool, detail: str = "") -> None:
    ok = bool(condition)
    results.append((group, name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  [{group}] {name}" + (f" — {detail}" if detail else ""))


def payload(resp: httpx.Response):
    try:
        body = resp.json()
    except Exception:
        return None
    return body.get("data", body) if isinstance(body, dict) else body


def login(client: httpx.Client, username: str, password: str) -> str | None:
    resp = client.post("/auth/login", json={"username": username, "password": password})
    if resp.status_code != 200:
        return None
    token = (payload(resp) or {}).get("access")
    if token:
        client.headers["Authorization"] = "Bearer " + token
    return token


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + token}


def db_one(sql: str, params: tuple = ()):
    con = sqlite3.connect(DB_PATH)
    try:
        return con.execute(sql, params).fetchone()
    finally:
        con.close()


def db_all(sql: str, params: tuple = ()) -> list[tuple]:
    con = sqlite3.connect(DB_PATH)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def db_exec(sql: str, params: tuple = ()) -> None:
    con = sqlite3.connect(DB_PATH)
    try:
        con.execute(sql, params)
        con.commit()
    finally:
        con.close()


def db_count(sql: str, params: tuple = ()) -> int:
    row = db_one(sql, params)
    return int(row[0]) if row else 0


def main() -> int:
    with httpx.Client(base_url=BASE, timeout=30.0) as anon, \
         httpx.Client(base_url=BASE, timeout=30.0) as owner, \
         httpx.Client(base_url=BASE, timeout=30.0) as customer, \
         httpx.Client(base_url=BASE, timeout=30.0) as restaurant, \
         httpx.Client(base_url=BASE, timeout=30.0) as partner, \
         httpx.Client(base_url=ROOT, timeout=30.0) as root:

        owner_token = login(owner, "owner", "Owner@12345")
        customer_token = login(customer, "customer", "Customer@12345")
        restaurant_token = login(restaurant, "restaurant", "Resto@12345")
        partner_token = login(partner, "delivery", "Delivery@12345")
        check("A", "all four roles log in", all([owner_token, customer_token, restaurant_token, partner_token]))
        if not all([owner_token, customer_token, restaurant_token, partner_token]):
            print("Seed accounts unavailable; start a seeded local server first.")
            return 1

        me = owner.get("/auth/me")
        check("A", "owner permissions are returned", me.status_code == 200 and bool(payload(me)))
        fresh = httpx.Client(base_url=BASE, timeout=30.0)
        check("A", "unauthenticated geo is denied", fresh.get("/geo/search", params={"q": "Bhubaneswar"}).status_code == 401)
        check("A", "unauthenticated tracking is denied", fresh.get("/orders/1/tracking").status_code == 401)
        fresh.close()

        # B — customer address CRUD with exact confirmed coordinates.
        lat, lng = 20.271912, 85.840317
        created = customer.post("/addresses", json={
            "label": "Home", "line1": "42 Spice Street", "line2": "Flat 3",
            "landmark": "Near tank", "city": "Bhubaneswar", "pincode": "751001",
            "full_name": "Test Customer", "house": "42", "street": "Spice Street",
            "area": "Old Town", "district": "Khordha", "state": "Odisha",
            "contact": "9876501234", "latitude": lat, "longitude": lng,
            "accuracy_m": 18, "location_source": "gps",
            "formatted_address": "42 Spice Street, Old Town, Bhubaneswar",
            "is_default": True,
        })
        address_id = (payload(created) or {}).get("id") if created.status_code == 201 else None
        check("B", "map-confirmed address created", created.status_code == 201 and bool(address_id), str(created.status_code))
        if not address_id:
            return 1

        rows = payload(customer.get("/addresses"))["items"]
        row = next((r for r in rows if r["id"] == address_id), {})
        check("B", "exact pin coordinates preserved", row.get("latitude") == lat and row.get("longitude") == lng)
        check("B", "approximate/full address fields retained", row.get("accuracy_m") == 18 and row.get("state") == "Odisha" and bool(row.get("formatted_address")))
        bad = customer.post("/addresses", json={"line1": "Bad coords", "latitude": 200, "longitude": 85})
        check("B", "invalid coordinates rejected", bad.status_code == 422, str(bad.status_code))

        patched = customer.patch(f"/addresses/{address_id}", json={"label": "Work", "latitude": 20.2721, "longitude": 85.8412})
        check("B", "address can be edited", patched.status_code == 200)
        manual = customer.post("/addresses", json={"label": "Other", "line1": "Manual only", "city": "Cuttack", "pincode": "753001"})
        manual_id = (payload(manual) or {}).get("id") if manual.status_code == 201 else None
        check("B", "full manual entry works without coordinates", manual.status_code == 201 and bool(manual_id))
        if manual_id:
            defaulted = customer.patch(f"/addresses/{manual_id}", json={"is_default": True})
            detail = payload(defaulted) or {}
            check("B", "default address can be changed", defaulted.status_code == 200 and detail.get("is_default") is True)
            deleted = customer.delete(f"/addresses/{manual_id}")
            remaining = payload(customer.get("/addresses"))["items"]
            check("B", "address can be deleted", deleted.status_code in (200, 204) and all(r["id"] != manual_id for r in remaining))

        # C — OSM/Nominatim/OSRM proxy through the backend only.
        search = customer.get("/geo/search", params={"q": "Bhubaneswar", "latitude": lat, "longitude": lng, "limit": 3})
        search_data = payload(search) if search.status_code == 200 else {}
        check("C", "authenticated OSM search proxied", search.status_code == 200 and isinstance(search_data.get("items"), list), str(search.status_code))
        reverse = customer.get("/geo/reverse", params={"latitude": lat, "longitude": lng, "zoom": 18})
        reverse_data = payload(reverse) if reverse.status_code == 200 else {}
        check("C", "reverse geocode returns honest result", reverse.status_code == 200 and isinstance(reverse_data.get("found"), bool), str(reverse.status_code))
        route = customer.get("/geo/route", params={"from_lat": lat, "from_lng": lng, "to_lat": 20.462, "to_lng": 85.891})
        route_data = payload(route) if route.status_code == 200 else {}
        check("C", "route returns availability, not fake duration", route.status_code == 200 and isinstance(route_data.get("available"), bool)
              and (route_data.get("duration_s") is not None) == bool(route_data.get("available")), str(route.status_code))
        check("C", "geocode range validation", customer.get("/geo/search", params={"q": "x", "latitude": 200}).status_code == 422)

        pickup_patch = restaurant.patch("/restaurant/mine", json={
            "latitude": 12.9716, "longitude": 77.5946, "geo_accuracy_m": 25,
        })
        check("G", "restaurant confirms its pickup pin", pickup_patch.status_code == 200
              and (payload(pickup_patch) or {}).get("latitude") == 12.9716, str(pickup_patch.status_code))
        invalid_pickup = restaurant.patch("/restaurant/mine", json={"latitude": 200, "longitude": 77.5946})
        check("G", "invalid pickup pin rejected cleanly", invalid_pickup.status_code == 422, str(invalid_pickup.status_code))

        # D–I — create an active delivery and exercise every scoped surface.
        menu = payload(anon.get("/restaurants"))
        restaurants = menu.get("items", []) if isinstance(menu, dict) else (menu or [])
        rid = restaurants[0]["id"]
        menu_data = payload(anon.get(f"/restaurants/{rid}/menu")) or {}
        items = list(menu_data.get("items", []) or [])
        for category in menu_data.get("categories", []) or []:
            items.extend(category.get("items", []) or [])
        if not items:
            print("No menu items in seed; cannot run tracking checks.")
            return 1
        item = items[0]
        option_ids = []
        for group in item.get("customization_groups", []) or []:
            if group.get("is_required"):
                option_ids.extend(int(o["id"]) for o in (group.get("options") or [])[:max(1, int(group.get("min_select") or 1))])
        customer.post("/cart/items", json={"item_id": item["id"], "quantity": 1, "options": option_ids})
        placed = customer.post("/orders", headers={"Idempotency-Key": "location-acceptance-" + uuid.uuid4().hex},
                               json={"address_id": address_id, "payment_method": "COD", "coupon_code": None})
        order = payload(placed) or {}
        order_id = order.get("id") if placed.status_code in (200, 201) else None
        check("D", "order placed from confirmed address", bool(order_id), str(placed.status_code))
        if not order_id:
            return 1

        check("D", "admin approval and kitchen flow", owner.post(f"/admin/orders/{order_id}/approve", json={}).status_code == 200
              and restaurant.post(f"/orders/{order_id}/prepare", json={}).status_code == 200
              and restaurant.post(f"/orders/{order_id}/ready", json={}).status_code == 200)
        partners = payload(owner.get("/admin/partners")) or {}
        partner_rows = partners.get("items", [])
        partner_id = partner_rows[0]["id"] if partner_rows else None
        assigned = owner.post(f"/admin/orders/{order_id}/assign", json={"partner_id": partner_id})
        assignment = (payload(assigned) or {}).get("assignment") if assigned.status_code == 200 else None
        check("D", "partner assigned", bool(assignment), str(assigned.status_code))
        if not assignment:
            return 1
        assignment_id = assignment["id"]
        partner.post("/delivery/availability", json={"online": True})
        accepted = partner.post(f"/delivery/assignments/{assignment_id}/accept", json={})
        check("D", "assigned partner accepts", accepted.status_code == 200, str(accepted.status_code))
        if accepted.status_code != 200:
            return 1

        check("D", "wrong role denied customer tracking", restaurant.get(f"/orders/{order_id}/tracking").status_code in (403, 404))
        check("D", "customer cannot use admin tracking", customer.get(f"/admin/live-deliveries").status_code == 403)
        check("E", "wrong partner cannot upload location", customer.post(f"/delivery/assignments/{assignment_id}/location",
              json={"latitude": lat, "longitude": lng}).status_code in (403, 404))

        first = partner.post(f"/delivery/assignments/{assignment_id}/location",
                             json={"latitude": 20.2721, "longitude": 85.8412, "accuracy_m": 22, "source": "gps"})
        check("E", "real foreground GPS ping accepted", first.status_code == 200 and (payload(first) or {}).get("accepted") is True, str(first.status_code))
        poor = partner.post(f"/delivery/assignments/{assignment_id}/location",
                            json={"latitude": 20.2722, "longitude": 85.8413, "accuracy_m": 900})
        check("E", "poor accuracy rejected", poor.status_code == 400 and (payload(poor) or {}).get("error", {}).get("code") == "LOCATION_ACCURACY_POOR")
        fast = partner.post(f"/delivery/assignments/{assignment_id}/location",
                            json={"latitude": 20.2722, "longitude": 85.8413, "accuracy_m": 22})
        check("E", "rapid updates throttled", fast.status_code == 429 and (payload(fast) or {}).get("error", {}).get("code") == "LOCATION_TOO_FAST")

        tracked = customer.get(f"/orders/{order_id}/tracking")
        view = payload(tracked) or {}
        location = view.get("location", {})
        check("D", "customer sees only assigned partner pin", location.get("latitude") == 20.2721
              and location.get("longitude") == 85.8412 and location.get("partner_id") == partner_id)
        check("D", "pickup/drop/route/ETA/status present", bool(view.get("pickup")) and bool(view.get("drop"))
              and isinstance(view.get("route"), dict) and "eta_minutes" in view and bool(view.get("status")))
        check("D", "tracking is private and ETag cached", tracked.headers.get("Cache-Control") == "no-store" and bool(tracked.headers.get("ETag")))
        etag = tracked.headers.get("ETag")
        cached = customer.get(f"/orders/{order_id}/tracking", headers={"If-None-Match": etag})
        check("D", "unchanged poll returns 304", cached.status_code == 304, str(cached.status_code))

        partner_view = payload(partner.get(f"/delivery/assignments/{assignment_id}/tracking")) or {}
        check("F", "partner sees own assignment tracking", partner_view.get("location", {}).get("latitude") == 20.2721)
        resto_view = payload(restaurant.get(f"/restaurant/orders/{order_id}/tracking")) or {}
        check("G", "restaurant sees only its own order rider", resto_view.get("order_id") == order_id
              and resto_view.get("location", {}).get("latitude") == 20.2721)
        check("G", "customer cannot use restaurant tracking", customer.get(f"/restaurant/orders/{order_id}/tracking").status_code in (403, 404))

        live = payload(owner.get("/admin/live-deliveries")) or {}
        live_item = next((i for i in live.get("items", []) if i.get("order_id") == order_id), None)
        check("H", "admin live feed includes active delivery", bool(live_item) and bool(live_item.get("location", {}).get("recorded_at")))
        check("H", "admin feed exposes no history", "history" not in live and all("history" not in i for i in live.get("items", [])))
        page = root.get("/admin/live_map", headers={"Cookie": "balajibiryani_admin_token=" + owner_token})
        check("H", "authorized live map page renders", page.status_code == 200 and "vendor/maplibre-gl.js" in page.text
              and "vendor/maplibre-gl.css" in page.text, str(page.status_code))
        check("H", "vendored MapLibre assets served locally", root.get("/admin-static/vendor/maplibre-gl.js").status_code == 200
              and root.get("/admin-static/vendor/maplibre-gl.css").status_code == 200)
        check("H", "customer cannot open live map page", root.get("/admin/live_map", headers={"Cookie": "balajibiryani_admin_token=" + customer_token}).status_code == 403)

        # Offline rejection must happen while the assignment is still active.
        partner.post("/delivery/availability", json={"online": False})
        offline = partner.post(f"/delivery/assignments/{assignment_id}/location",
                               json={"latitude": 20.2725, "longitude": 85.842, "accuracy_m": 20})
        check("I", "offline partner cannot share location", offline.status_code == 409, str(offline.status_code))
        partner.post("/delivery/availability", json={"online": True})

        before = db_one("SELECT recorded_at FROM delivery_locations WHERE order_id=?", (order_id,))
        if before:
            old_stamp = before[0]
            stale_stamp = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=180)).isoformat(sep=" ")
            db_exec("UPDATE delivery_locations SET recorded_at=? WHERE order_id=?", (stale_stamp, order_id))
            stale = payload(customer.get(f"/orders/{order_id}/tracking")) or {}
            check("I", "stale position detected", stale.get("location", {}).get("is_stale") is True)
            db_exec("UPDATE delivery_locations SET recorded_at=? WHERE order_id=?", (old_stamp, order_id))
            fresh_view = customer.get(f"/orders/{order_id}/tracking")
            check("I", "fresh position recovered", (payload(fresh_view) or {}).get("location", {}).get("is_stale") is False
                  and fresh_view.status_code == 200)

        delivery_id = (payload(customer.get(f"/orders/{order_id}")) or {}).get("delivery", {}).get("id")
        pickup = partner.post(f"/deliveries/{delivery_id}/pickup", json={})
        pickup_data = payload(pickup) or {}
        delivery_otp = pickup_data.get("delivery_otp")
        if not delivery_otp:
            row = db_one("SELECT delivery_otp FROM deliveries WHERE id=?", (delivery_id,))
            delivery_otp = row[0] if row else None
        check("F", "pickup navigation data and OTP issued", pickup.status_code == 200 and bool(delivery_otp), str(pickup.status_code))
        delivered = partner.post(f"/deliveries/{delivery_id}/delivered", json={"delivery_otp": delivery_otp, "proof_note": "A-L acceptance"})
        check("F", "delivery proof accepted", delivered.status_code == 200, str(delivered.status_code))

        final = payload(customer.get(f"/orders/{order_id}/tracking")) or {}
        check("F", "terminal order stops tracking", final.get("status") == "DELIVERED" and final.get("location", {}).get("available") is False)
        check("F", "current position row deleted", db_count("SELECT COUNT(*) FROM delivery_locations WHERE order_id=?", (order_id,)) == 0)
        closed = partner.post(f"/delivery/assignments/{assignment_id}/location", json={"latitude": lat, "longitude": lng})
        check("F", "post-delivery GPS upload refused", closed.status_code == 409, str(closed.status_code))

        # J — privacy surface.
        check("J", "no public order coordinates", anon.get(f"/orders/{order_id}").status_code == 401)
        check("J", "no public live feed", anon.get("/admin/live-deliveries").status_code == 401)
        check("J", "no public geo endpoints", anon.get("/geo/reverse", params={"latitude": lat, "longitude": lng}).status_code == 401)

        # K — additive schema/data preservation.
        tables = {r[0] for r in db_all("SELECT name FROM sqlite_master WHERE type='table'")}
        check("K", "additive tables present without reset", {"delivery_locations", "geocode_cache", "orders", "addresses"}.issubset(tables))
        check("K", "existing data intact", db_count("SELECT COUNT(*) FROM users") > 0
              and db_count("SELECT COUNT(*) FROM restaurants") > 0
              and db_count("SELECT COUNT(*) FROM orders") > 0)

        # L — zero-paid-service source check (APK signature is verified separately).
        forbidden = ("maps.googleapis.com", "com.google.android.gms.maps", "GoogleMaps", "PlacesClient",
                     "maps/api/geocode", "maps/api/directions")
        roots = [Path("android"), Path("backend/app")]
        offenders = []
        for base in roots:
            if not base.exists():
                continue
            for path in base.rglob("*"):
                if path.suffix.lower() not in {".java", ".py", ".html"} or "vendor" in path.parts:
                    continue
                try:
                    text = path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                if any(token in text for token in forbidden):
                    offenders.append(str(path))
        check("L", "no Google paid map API references in source", not offenders, ", ".join(offenders[:3]))
        vendor = Path("backend/app/static/vendor")
        check("L", "MapLibre web assets and license vendored", (vendor / "maplibre-gl.js").exists()
              and (vendor / "maplibre-gl.css").exists() and (vendor / "MAPLIBRE-LICENSE.txt").exists())

    failed = [r for r in results if not r[2]]
    print(f"\n{len(results) - len(failed)}/{len(results)} A–L checks passed.")
    if failed:
        print("Failed: " + ", ".join(f"[{g}] {n}" for g, n, _, _ in failed))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
