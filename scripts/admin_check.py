"""Verify the web admin login, all nav pages, static assets and cookie-only API access.

Usage: python scripts/admin_check.py [base_url]
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import httpx

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
ROOT = Path(__file__).resolve().parents[1]
UI_SOURCE = ROOT / "backend" / "app" / "admin_ui.py"
results: list[tuple[str, bool, str]] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    results.append((name, bool(condition), detail))
    print(("PASS  " if condition else "FAIL  ") + name + ((" — " + detail) if detail else ""))


def main() -> int:
    slugs = []
    source = UI_SOURCE.read_text(encoding="utf-8")
    # Only the NAV block contains page slugs; SECTIONS also has form-field
    # tuples that look identical to this pattern.
    nav_block = source.split("NAV = [", 1)[1].split("]", 1)[0]
    for slug in re.findall(r'^\s+\("([a-z_]+)",\s+"', nav_block, re.M):
        if slug not in slugs:
            slugs.append(slug)

    with httpx.Client(base_url=BASE, timeout=20.0, follow_redirects=False) as client:
        login_page = client.get("/admin/login")
        check("login page loads", login_page.status_code == 200 and "Balaji Biryani" in login_page.text)

        response = client.post(
            "/admin/login",
            data={
                "username": os.getenv("BALAJI_OWNER_USERNAME", "owner"),
                "password": os.getenv("BALAJI_OWNER_PASSWORD", "Owner@12345"),
            },
        )
        check(
            "owner cookie login",
            response.status_code == 303
            and "balajibiryani_admin_token" in client.cookies
            and "balajibiryani_admin_refresh" in client.cookies,
            f"HTTP {response.status_code}",
        )
        if "balajibiryani_admin_token" not in client.cookies:
            print("\nCannot continue without the admin session cookie.")
            return 1

        dashboard = client.get("/admin")
        check("admin dashboard", dashboard.status_code == 200, f"HTTP {dashboard.status_code}")

        failed_pages = []
        for slug in slugs:
            page = client.get(f"/admin/{slug}")
            if page.status_code != 200:
                failed_pages.append(f"{slug}:{page.status_code}")
        check(f"all {len(slugs)} admin nav pages", not failed_pages, ", ".join(failed_pages))

        assets = sorted(set(re.findall(r'(?:href|src)="(/admin-static/[^"]+)"', dashboard.text)))
        failed_assets = [f"{a}:{client.get(a).status_code}" for a in assets if client.get(a).status_code != 200]
        check(f"{len(assets)} static assets", bool(assets) and not failed_assets, ", ".join(failed_assets))

        api_paths = [
            "/api/v1/auth/me",
            "/api/v1/admin/dashboard",
            "/api/v1/admin/live-deliveries",
            "/api/v1/admin/orders",
            "/api/v1/admin/users",
            "/api/v1/admin/configs",
            "/api/v1/admin/audit",
            "/api/v1/admin/health",
        ]
        failed_api = [f"{p}:{client.get(p).status_code}" for p in api_paths if client.get(p).status_code != 200]
        check(f"{len(api_paths)} cookie-only API calls", not failed_api, ", ".join(failed_api))

    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n{passed}/{len(results)} checks passed.")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
