"""End-to-end registration, authentication and verification test against a live QA backend.

Usage: python scripts/verification_e2e.py https://balajibiryani-qa.vercel.app

Creates clearly labelled disposable QA records. It never deletes or modifies
existing accounts. Passwords are generated at runtime and are never printed.
"""
from __future__ import annotations

import secrets
import sys
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.seed import CREDENTIALS  # noqa: E402  (QA-only demo owner)

BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://balajibiryani-qa.vercel.app").rstrip("/") + "/api/v1"
results: list[tuple[str, bool, str]] = []
SUFFIX = uuid.uuid4().hex[:8]


def check(name: str, condition: bool, detail: str = "") -> None:
    results.append((name, bool(condition), detail))
    print(("PASS  " if condition else "FAIL  ") + name + ((" — " + detail) if detail else ""))


def data(resp: httpx.Response):
    try:
        payload = resp.json()
    except Exception:
        return None
    return payload.get("data", payload) if isinstance(payload, dict) else None


def items(resp: httpx.Response) -> list[dict]:
    d = data(resp)
    if isinstance(d, dict):
        return list(d.get("items") or [])
    return list(d or []) if isinstance(d, list) else []


def auth(client: httpx.Client, token: str | None) -> httpx.Client:
    if token:
        client.headers["Authorization"] = "Bearer " + token
    return client


def login(client: httpx.Client, username: str, password: str) -> str | None:
    resp = client.post("/auth/login", json={"username": username, "password": password})
    token = (data(resp) or {}).get("access") if resp.status_code == 200 else None
    if token:
        auth(client, token)
    return token


def register(anon: httpx.Client, role: str, username: str, password: str, **extra) -> dict | None:
    body = {"role": role, "username": username, "password": password, "full_name": "QA Test " + SUFFIX}
    body.update(extra)
    resp = anon.post("/auth/register", json=body)
    return data(resp) if resp.status_code in (200, 201) else None


def find_by(rows: list[dict], key: str, value) -> dict | None:
    return next((r for r in rows if r.get(key) == value), None)


def main() -> int:
    owner_user, owner_pass, _ = CREDENTIALS[0]
    generated_password = "Qa!" + secrets.token_urlsafe(12)

    with httpx.Client(base_url=BASE, timeout=30.0) as anon, httpx.Client(base_url=BASE, timeout=30.0) as owner:
        check("owner login", bool(login(owner, owner_user, owner_pass)))
        if not owner.headers.get("Authorization"):
            print("Cannot continue without owner access.")
            return 1

        # ------------------------------------------------------------------
        # Test A — authentication and logout/re-login/refresh
        # ------------------------------------------------------------------
        auth_user = "qa_auth_" + SUFFIX
        reg = register(anon, "customer", auth_user, generated_password, email=f"{auth_user}@example.test")
        check("A: test account registered", bool(reg and reg.get("access")))
        first = login(anon, auth_user, generated_password)
        check("A: first login", bool(first))
        me1 = anon.get("/auth/me")
        uid1 = (data(me1) or {}).get("id")
        check("A: auth/me after login", me1.status_code == 200 and bool(uid1))

        logout = anon.post("/auth/logout")
        check("A: logout succeeds", logout.status_code in (200, 204), str(logout.status_code))
        anon.headers.pop("Authorization", None)

        second = login(anon, auth_user, generated_password)
        check("A: login again after logout", bool(second))
        me2 = anon.get("/auth/me")
        uid2 = (data(me2) or {}).get("id")
        check("A: account unchanged after logout", me2.status_code == 200 and uid1 == uid2)

        # Closing/reopening the app is simulated with a fresh HTTP client reusing the saved token.
        with httpx.Client(base_url=BASE, timeout=30.0) as reopened:
            auth(reopened, second)
            check("A: reopened app keeps session", reopened.get("/auth/me").status_code == 200)
        anon.headers["Authorization"] = "Bearer " + (second or "")

        refresh = anon.post("/auth/refresh", json={})
        fresh = (data(refresh) or {}).get("access") if refresh.status_code == 200 else None
        check("A: refresh rotates session", bool(fresh))
        if fresh:
            with httpx.Client(base_url=BASE, timeout=30.0) as refreshed:
                auth(refreshed, fresh)
                check("A: refreshed token works", refreshed.get("/auth/me").status_code == 200)

        repeated = all(bool(login(httpx.Client(base_url=BASE, timeout=30.0), auth_user, generated_password)) for _ in range(3))
        check("A: repeated logins are not rate-limited as failure", repeated)

        # ------------------------------------------------------------------
        # Test B — restaurant registration and approval
        # ------------------------------------------------------------------
        rest_name = "QA Kitchen " + SUFFIX
        rest_user = "qa_rest_" + SUFFIX
        rest_reg = register(anon, "restaurant", rest_user, generated_password, restaurant_name=rest_name,
                            phone="9000000001", email=f"{rest_user}@example.test")
        check("B: restaurant registered", bool(rest_reg and rest_reg.get("user", {}).get("is_approved") is False))
        pending_rests = items(owner.get("/admin/restaurants?approval_status=PENDING&limit=100"))
        row = find_by(pending_rests, "name", rest_name)
        check("B: appears in pending restaurants", bool(row), str(row and row.get("approval_status")))
        if row:
            check("B: pending status stored", row.get("approval_status") == "PENDING", str(row.get("approval_status")))
            public_before = items(anon.get("/restaurants?limit=100"))
            check("B: hidden from customers before approval", not find_by(public_before, "name", rest_name))

            approved = owner.post(f"/admin/restaurants/{row['id']}/verify", json={"approve": True, "note": "QA approved"})
            check("B: admin approves restaurant", approved.status_code == 200, str(approved.status_code))
            after = items(owner.get("/admin/restaurants?approval_status=APPROVED&limit=100"))
            approved_row = find_by(after, "id", row["id"])
            check("B: database status is APPROVED", bool(approved_row), str(approved_row and approved_row.get("approval_status")))
            public_after = items(anon.get("/restaurants?limit=100"))
            check("B: visible to customers after approval", bool(find_by(public_after, "name", rest_name)))

        reject_name = "QA Rejected Kitchen " + SUFFIX
        reject_user = "qa_reject_" + SUFFIX
        reject_reg = register(anon, "restaurant", reject_user, generated_password, restaurant_name=reject_name,
                              phone="9000000002", email=f"{reject_user}@example.test")
        check("B: second restaurant registered for rejection", bool(reject_reg))
        pending_again = items(owner.get("/admin/restaurants?approval_status=PENDING&limit=100"))
        reject_row = find_by(pending_again, "name", reject_name)
        if reject_row:
            reason = "QA rejection reason " + SUFFIX
            rejected = owner.post(f"/admin/restaurants/{reject_row['id']}/verify", json={"approve": False, "note": reason})
            check("B: admin rejects restaurant", rejected.status_code == 200, str(rejected.status_code))
            rejected_rows = items(owner.get("/admin/restaurants?approval_status=REJECTED&limit=100"))
            check("B: database status is REJECTED", bool(find_by(rejected_rows, "id", reject_row["id"])))
            verifications = items(owner.get("/admin/verifications?limit=100"))
            preserve = [v for v in verifications if v.get("user_id") == reject_reg["user"].get("id") and reason in (v.get("note") or "")]
            check("B: rejection reason preserved", bool(preserve))

        # ------------------------------------------------------------------
        # Test C — delivery partner registration and approval
        # ------------------------------------------------------------------
        del_user = "qa_del_" + SUFFIX
        del_reg = register(anon, "delivery", del_user, generated_password, phone="9000000003",
                           email=f"{del_user}@example.test")
        check("C: delivery partner registered", bool(del_reg and del_reg.get("user", {}).get("is_approved") is False))
        del_token = (del_reg or {}).get("access")
        with httpx.Client(base_url=BASE, timeout=30.0) as partner:
            auth(partner, del_token)
            gated = partner.get("/delivery/me")
            check("C: unapproved partner blocked", gated.status_code == 403 and (data(gated) or {}).get("code", (data(gated) or {}).get("error", {}).get("code")) == "ACCOUNT_PENDING")

        partners = items(owner.get("/admin/partners?limit=100"))
        partner_row = find_by(partners, "username", del_user)
        check("C: appears in pending delivery partners", bool(partner_row) and partner_row.get("is_approved") is False)
        if partner_row:
            verify = owner.post(f"/admin/partners/{partner_row['id']}/verify", json={"approve": True, "note": "QA approved"})
            check("C: admin approves partner", verify.status_code == 200, str(verify.status_code))
            owner.patch(f"/admin/users/{partner_row['id']}", json={"delivery_online": True})
            users = items(owner.get("/admin/users?limit=100"))
            updated = find_by(users, "id", partner_row["id"])
            check("C: partner activated in database", bool(updated and updated.get("is_approved") and updated.get("delivery_online")))
            with httpx.Client(base_url=BASE, timeout=30.0) as partner:
                auth(partner, del_token)
                check("C: approved partner can access delivery API", partner.get("/delivery/me").status_code == 200)

        # ------------------------------------------------------------------
        # Test D — document submission and review
        # ------------------------------------------------------------------
        with httpx.Client(base_url=BASE, timeout=30.0) as partner:
            auth(partner, del_token)
            doc_path = "qa-doc-" + SUFFIX
            submitted = partner.post("/delivery/register", json={
                "vehicle_type": "bike",
                "document_type": "AADHAAR",
                "documents": [doc_path],
            })
            check("D: delivery documents submitted", submitted.status_code in (200, 201), str(submitted.status_code))

        docs = items(owner.get("/admin/verifications?status=PENDING&limit=100"))
        uid = (del_reg or {}).get("user", {}).get("id")
        doc_row = next((d for d in docs if d.get("user_id") == uid and d.get("entity_type") == "DELIVERY"), None)
        check("D: document appears in pending documents", bool(doc_row), str(doc_row and doc_row.get("document_type")))
        if doc_row:
            # Verification decisions must go through the dedicated workflow
            # endpoint; generic CRUD no longer changes workflow fields.
            reviewed = owner.post(
                f"/admin/partners/{uid}/verify",
                json={"approve": True, "note": "QA document approved"},
            )
            check("D: document status updated", reviewed.status_code == 200, str(reviewed.status_code))
            all_docs = items(owner.get("/admin/verifications?limit=100"))
            after_doc = find_by(all_docs, "id", doc_row["id"])
            check("D: updated document stored in database", bool(after_doc and after_doc.get("status") == "APPROVED"))

    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n{passed}/{len(results)} checks passed.")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
