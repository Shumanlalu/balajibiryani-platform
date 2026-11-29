"""End-to-end HTTP smoke test against a running Balaji Biryani server.

Usage: python scripts/smoke_test.py [base_url]
"""
from __future__ import annotations

import sys
import uuid

import httpx

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/") + "/api/v1"
results: list[tuple[str, bool, str]] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    results.append((name, bool(condition), detail))
    print(("PASS  " if condition else "FAIL  ") + name + ((" — " + detail) if detail else ""))


def data(resp: httpx.Response):
    try:
        payload = resp.json()
    except Exception:
        return None
    return payload.get("data", payload) if isinstance(payload, dict) else payload


def login(client: httpx.Client, username: str, password: str) -> str | None:
    resp = client.post("/auth/login", json={"username": username, "password": password})
    if resp.status_code != 200:
        return None
    token = data(resp).get("access") if data(resp) else None
    if token:
        client.headers["Authorization"] = "Bearer " + token
    return token


def main() -> int:
    with httpx.Client(base_url=BASE, timeout=20.0) as anon, httpx.Client(base_url=BASE, timeout=20.0) as owner, \
         httpx.Client(base_url=BASE, timeout=20.0) as customer, httpx.Client(base_url=BASE, timeout=20.0) as restaurant, \
         httpx.Client(base_url=BASE, timeout=20.0) as partner:

        check("public support config", anon.get("/support/config").status_code == 200)
        check("public restaurant list", anon.get("/restaurants").status_code == 200)
        check("owner login", bool(login(owner, "owner", "Owner@12345")))
        check("customer login", bool(login(customer, "customer", "Customer@12345")))
        check("restaurant login", bool(login(restaurant, "restaurant", "Resto@12345")))

        if not (owner.headers.get("Authorization") and customer.headers.get("Authorization")):
            print("\nCannot continue without logins. Did you run the seed?")
            return 1

        me = owner.get("/auth/me")
        check("owner permissions returned", me.status_code == 200 and bool(data(me)))

        rest_list = anon.get("/restaurants")
        restaurants = data(rest_list) if rest_list.status_code == 200 else None
        restaurants = restaurants.get("items", []) if isinstance(restaurants, dict) else (restaurants or [])
        if not restaurants:
            print("\nNo restaurants in seed; cannot test order flow.")
            return 1
        rid = restaurants[0].get("id")
        menu = anon.get(f"/restaurants/{rid}/menu")
        menu_data = data(menu)
        items = menu_data.get("items", []) if isinstance(menu_data, dict) else (menu_data or [])
        if isinstance(menu_data, dict):
            for category in menu_data.get("categories", []) or []:
                items = list(items) + list(category.get("items", []) or [])
        check("menu available", bool(items))

        addresses = customer.get("/addresses")
        addr_data = data(addresses)
        addrs = addr_data.get("items", []) if isinstance(addr_data, dict) else (addr_data or [])
        aid = addrs[0].get("id") if addrs else None
        if not aid:
            created = customer.post("/addresses", json={"label": "Home", "line1": "12 Test Street", "city": "Test City", "pincode": "110001", "landmark": "Near park"})
            aid = (data(created) or {}).get("id") if created.status_code in (200, 201) else None
        check("delivery address available", bool(aid))

        if items and aid:
            item = items[0]
            iid = item.get("id")
            option_ids: list[int] = []
            for group in item.get("customization_groups", []) or []:
                if group.get("is_required"):
                    needed = max(1, int(group.get("min_select") or 1))
                    option_ids.extend(
                        int(option["id"])
                        for option in (group.get("options") or [])[:needed]
                        if option.get("id") is not None
                    )
            added = customer.post("/cart/items", json={"item_id": iid, "quantity": 1, "options": option_ids})
            check("add to cart", added.status_code in (200, 201), added.text[:120] if added.status_code >= 400 else "")

            quote = customer.post("/orders/quote", json={"restaurant_id": rid, "address_id": aid, "coupon_code": None,
                                                         "items": [{"item_id": iid, "quantity": 1, "options": option_ids}]})
            qd = data(quote)
            check("server quote computes total", quote.status_code == 200 and bool(qd) and (qd.get("total_cents") or 0) > 0)

            key = "smoke-" + uuid.uuid4().hex
            placed = customer.post("/orders", json={"address_id": aid, "payment_method": "COD", "coupon_code": None},
                                   headers={"Idempotency-Key": key})
            order = data(placed)
            check("order created", placed.status_code in (200, 201) and bool(order), str(placed.status_code))
            oid = (order or {}).get("id")
            if oid:
                check("order starts pending approval", order.get("status") == "PENDING_APPROVAL", str(order.get("status")))
                duplicate = customer.post("/orders", json={"address_id": aid, "payment_method": "COD"},
                                          headers={"Idempotency-Key": key})
                dup = data(duplicate)
                check("idempotency prevents duplicate", duplicate.status_code in (200, 201) and (dup or {}).get("id") == oid)

                rejected_jump = restaurant.post(f"/orders/{oid}/accept")
                check("restaurant cannot bypass approval", rejected_jump.status_code in (400, 403, 404, 409), str(rejected_jump.status_code))

                approved = owner.post(f"/admin/orders/{oid}/approve", json={})
                check("admin approves order", approved.status_code == 200, str(approved.status_code))
                after = customer.get(f"/orders/{oid}")
                check("customer sees approved status", data(after) and data(after).get("status") in ("APPROVED", "PREPARING"))

                bad_reject = owner.post(f"/admin/orders/{oid}/reject", json={})
                check("reject after approve blocked", bad_reject.status_code in (400, 409), str(bad_reject.status_code))

                prep = restaurant.post(f"/orders/{oid}/prepare", json={})
                ready = restaurant.post(f"/orders/{oid}/ready", json={})
                check("restaurant kitchen flow", prep.status_code == 200 and ready.status_code == 200)

                partners = data(owner.get("/admin/partners"))
                partner_rows = partners.get("items", []) if isinstance(partners, dict) else (partners or [])
                partner_id = partner_rows[0].get("id") if partner_rows else None
                check("delivery partner available", bool(partner_id))
                if partner_id:
                    assigned = owner.post(f"/admin/orders/{oid}/assign", json={"partner_id": partner_id})
                    assignment = (data(assigned) or {}).get("assignment") if assigned.status_code == 200 else None
                    check("admin assigns delivery", assigned.status_code == 200 and bool(assignment), str(assigned.status_code))
                    if assignment:
                        check("partner login", bool(login(partner, "delivery", "Delivery@12345")))
                        accepted = partner.post(f"/delivery/assignments/{assignment['id']}/accept", json={})
                        check("partner accepts assignment", accepted.status_code == 200, str(accepted.status_code))
                        detail = data(customer.get(f"/orders/{oid}")) or {}
                        delivery_id = (detail.get("delivery") or {}).get("id")
                        check("order exposes delivery record", bool(delivery_id))
                        if delivery_id:
                            picked = partner.post(f"/deliveries/{delivery_id}/pickup", json={})
                            check("partner confirms pickup", picked.status_code == 200, str(picked.status_code))
                            otp = (data(picked) or {}).get("delivery_otp")
                            check("delivery OTP issued", bool(otp))
                            if otp:
                                delivered = partner.post(f"/deliveries/{delivery_id}/delivered", json={"delivery_otp": otp})
                                check("delivery proof accepted", delivered.status_code == 200, str(delivered.status_code))
                                final = data(customer.get(f"/orders/{oid}")) or {}
                                check("order reaches DELIVERED", final.get("status") == "DELIVERED", str(final.get("status")))

    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
