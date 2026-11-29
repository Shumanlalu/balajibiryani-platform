# QA plan and verification record

## Live environments

| Environment | URL | Data |
|---|---|---|
| Production | <https://balajibiryani-platform.vercel.app> | Clean production database; no demo accounts |
| Production admin | <https://balajibiryani-platform.vercel.app/admin> | Owner from Vercel environment variables |
| Isolated QA (admin) | <https://balajibiryani-qa.vercel.app> | Stable alias with the live Approve/Decline verification buttons; same QA database |
| Isolated QA (apps) | <https://balajibiryani-platform-j9fkcci1y-shuman2.vercel.app> | Older preview URL still live for installed Android apps; same QA database |

Demo credentials are confined to local development and the isolated QA environment. Production uses the owner account provisioned from Vercel environment variables.

## Automated backend tests

Run locally with `.\scripts\test.ps1`.

Latest result: **43 passed** on 2026-11-29 after the admin save, menu management, stock, contact-disclosure and polling fixes.

Coverage includes registration/login/refresh/lockout, password recovery, RBAC, MFA, restaurant availability rules, server-side pricing, coupons, idempotent order creation, the order state machine, approval/rejection, delivery assignment and OTP proof, chat restrictions, support tickets, backups, admin restaurant editing/slug validation, menu image upload, category toggling, tracked stock reservation/restoration, item prep-time ETA, order-scoped contact disclosure, conditional live-map polling, admin date filters and partial menu PATCH semantics.

## Remote HTTP smoke test

Run with:

```powershell
.\.venv\Scripts\python.exe scripts\smoke_test.py https://balajibiryani-platform-j9fkcci1y-shuman2.vercel.app
```

Latest result: **27/27 checks passed** against the live isolated QA deployment after the fixes.

Verified sequence: public config and restaurant list, owner/customer/restaurant logins, menu, cart, server quote, order creation in `PENDING_APPROVAL`, idempotency, restaurant cannot bypass approval, admin approval, customer sees approved status, reject-after-approve blocked, kitchen prepare/ready, delivery partner list, admin assignment, partner login/accept, delivery record exposure, pickup OTP, delivered proof, and final `DELIVERED` status.

## Web admin verification

Run locally against production with owner credentials supplied from Vercel environment variables. A reusable development/QA script is also available:

```powershell
.\.venv\Scripts\python.exe scripts\admin_check.py https://balajibiryani-qa.vercel.app
```

Latest results:

- Isolated QA: **6/6 checks passed** — login page, HttpOnly cookie login, dashboard, 28 navigation pages, static assets, and seven cookie-only API calls.
- Production: login page, owner cookie login, dashboard, 28 navigation pages, static assets, and seven cookie-only API calls all **PASS** using the real owner credentials from Vercel.

The **Verification Queue** page renders Approve/Decline buttons for pending restaurants and delivery partners. The same inline actions also appear on the Restaurants and Delivery Partners pages. Both actions call the existing permission-checked verification endpoints; Decline asks for an optional review note. Queue load failures now render a visible error state instead of an empty list.

Run the full A–D workflow test with:

```powershell
.\.venv\Scripts\python.exe scripts\verification_e2e.py https://balajibiryani-qa.vercel.app
```

Latest result: **32/32 checks passed** — authentication/logout/re-login/refresh, restaurant approval and customer visibility, rejection-reason persistence, delivery partner activation, document submission and review. The test creates clearly labelled disposable QA records and never deletes or edits existing accounts.

## APK verification

`.\scripts\build-apks.ps1` rebuilt all six APKs after the logout/server-URL persistence fix.

| Check | Result |
|---|---|
| Six APKs produced | PASS |
| Production signing key | Dedicated v1.0.0 key; certificate SHA-256 `d17a9f5ba59fcb191310aa89262c7d47de74dfbb93b67423c8c483f80face4be` |
| `apksigner verify` | PASS — v1 and v2 schemes for all three release APKs |
| Package metadata | PASS — `com.balajibiryani.customer`, `.restaurant`, `.delivery`, version 1.0.0 |
| Default server URL | PASS — compiled `api_base_url` is empty |
| Localhost/emulator URLs | PASS — none found in any APK |
| Cleartext traffic | PASS — `usesCleartextTraffic=false` in all release manifests |
| HTTPS download links | PASS — all three GitHub Release assets downloaded and SHA-256 matched |
| Physical device install | Not verifiable here; no Android device attached to the build machine |

Release page: <https://github.com/Shumanlalu/balajibiryani-platform/releases/tag/v1.0.0>

## Production safety checks

- `/health`, `/api/v1/health`, `/docs`, and `/admin/login`: HTTP 200.
- Owner API login: PASS.
- Owner cookie admin login: PASS.
- Demo accounts in production: **absent**.
- Production restaurant count at verification: 0 (clean marketplace; no demo catalogue).
- Admin health endpoint: HTTP 200.
- Deployment protection: disabled so public URLs are reachable.
- Auto deployment from GitHub `main`: connected.

## Results record

| Area | Result | Notes |
|---|---|---|
| Brand rename | PASS | No old brand tokens remain in app/admin sources |
| One-click local start | PASS | Local server health 200, seed applied |
| Backend pytest | PASS | 16 passed |
| Auth + registration + verification E2E | PASS | 32/32 checks on isolated live QA deployment |
| Remote order lifecycle | PASS | 27/27 checks on isolated live QA deployment |
| Admin UI routes | PASS | 28/28 pages on QA and production |
| Cookie API fallback | PASS | 7/7 endpoints on QA and production |
| APK build/signature | PASS | Six signed APKs; release keys verified |
| APK cloud URL safety | PASS | Empty default server URL; HTTPS-only release manifests |
| GitHub Release downloads | PASS | Real HTTPS links, checksums matched |
| Cloud backend | PASS | Vercel + Neon + Blob live and connected |
| Cross-app HTTP testing | PASS | Full lifecycle exercised against the live backend |
| On-device install/manual UX | Pending | Requires a physical device or emulator with network access |

## Notes

- The production owner password is not stored in this repository or this document. It is a Vercel environment variable and can be viewed in the Vercel dashboard by the project owner.
- The isolated QA environment is for disposable orders and demo accounts. Do not use it as the production server URL for real customers.
- Android release builds require the tester to enter `https://balajibiryani-platform.vercel.app` once via the in-app **Server URL** control.
