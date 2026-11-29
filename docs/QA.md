# QA plan and verification record

## Automated backend tests

Run: `.\scripts\test.ps1`

Coverage areas:
1. Registration, login, logout, refresh rotation, lockout after failures.
2. Password recovery via configured token, password reset.
3. RBAC: CEO without a permission is denied; restaurant admin cannot read another restaurant's orders.
4. MFA enrollment and verification (if enabled in test config).
5. Restaurant closed / paused / busy / holiday rejection at order creation.
6. Server-side price calculation, coupon validation, policy snapshot.
7. Idempotent order creation (same key returns same order).
8. Order state machine: legal transitions succeed, illegal transitions return 409.
9. Admin approval/rejection with reason; notifications generated.
10. Delivery assignment, accept, pickup OTP, delivery OTP, failed attempt.
11. Chat allowed only during active delivery and only for participants.
12. Restricted admin message access requires permission + reason and writes audit.
13. Support ticket lifecycle and notifications.
14. Backup creation and restore path.

## Manual API smoke test

Quick sequence (use the seeded accounts listed in `README.md`: `owner`, `customer`, `restaurant`, `delivery`).

1. `POST /api/v1/auth/login` as `customer1` → save access token.
2. `GET /api/v1/restaurants` → pick a restaurant, `GET /api/v1/restaurants/{id}/menu`.
3. `POST /api/v1/cart/items`, then `POST /api/v1/orders/quote`, then `POST /api/v1/orders` with an `Idempotency-Key`.
4. Confirm order status is `PENDING_APPROVAL`.
5. Sign in as `owner`, call `GET /api/v1/admin/orders`, then `POST /api/v1/admin/orders/{id}/approve`.
6. Sign in as `restaurant1`, confirm the order is visible; accept → prepare → ready.
7. Sign in as `owner`, assign the order to `partner1`.
8. Sign in as `partner1`, accept → pickup → delivered with OTP.
9. Confirm customer sees `DELIVERED` and can submit a review.

## Android verification

- `.\scripts\build-apks.ps1` produces six APKs (debug + release for each app).
- Release APKs are signed with the development keystore.
- `adb install -r` on an emulator/device; no Google Play account needed.
- Manual on-device checks: first-login guide appears once, friendly error popups include Retry (where safe) and Help, cart survives network errors, chat is only available during active delivery.

## Web admin verification

- Login as owner, visit every sidebar section.
- Approve a pending order and verify the restaurant app can see it.
- Change a config value and confirm historical order snapshots are unchanged.
- Upload a short audio file and preview it.
- Create a backup and confirm it appears in the list.

## Results record

Fill after running:

| Area | Command / steps | Result | Notes |
|---|---|---|---|
| Brand rename | source/package/DB/keystore/APK scan | PASS | zero old brand tokens remain in sources; new wordmark verified in admin HTML/CSS and 3 splash screens |
| One-click start | `.\scripts\start.ps1 -Port 8001` | PASS | server health 200, seed applied |
| Backend pytest | `.\scripts\test.ps1` | PASS — 10 passed | 3 harmless deprecation warnings |
| HTTP smoke test | `python scripts\smoke_test.py` | PASS — 27/27 checks | full live lifecycle: cart → quote → pending → approval → kitchen → assignment → pickup OTP → delivery OTP → DELIVERED |
| Admin UI routes | login + 28 pages via httpx | PASS | all 200 after cookie login; static CSS/JS 200 |
| Cookie API fallback | cookie-only admin API calls | PASS | 7/7 endpoints 200 |
| APK build | `.\scripts\build-apks.ps1` | PASS — 6 signed APKs | debug + release for all three apps, 0.06–0.1 MB each |
| APK signature | `apksigner verify` | PASS | v1 + v2 signing verified |
| App contract checks | targeted HTTP calls | PASS | restaurant cannot see pending orders, item customization save/read, password change |
| Device install | `adb install` | _pending manual_ | no device attached in build environment |
| Admin verification script | `python scripts/admin_check.py` | PASS — 6/6 checks | login page, HttpOnly cookie login, 28/28 nav pages, 2/2 static assets, 7/7 cookie-only API calls |
| Cloud-ready APK rebuild | clean + `.\scripts\build-apks.ps1` | PASS — 6 APKs | rebuilt after runtime server-URL changes; release packages/labels verified with `aapt dump badging` |
| APK cloud URL safety | `aapt dump --values resources` + ZIP byte scan | PASS | compiled `api_base_url` is empty; no `http://localhost`, `http://10.0.2.2`, or emulator URL in any APK; release manifest `usesCleartextTraffic=false` |
| APK signature after rebuild | `apksigner verify --verbose` | PASS | v1 + v2 signing verified for all six APKs |
| Deployment configuration | `deploy/` + `docs/DEPLOYMENT.md` review | PREPARED, NOT RUN | Docker/Caddy/env/backup docs exist; `docker` is not installed here, so compose startup was not runtime-tested |
| Cloud deployment | cloud CLI/account check | BLOCKED | no `vercel`, `netlify`, `aws`, `gcloud`, `doctl`, `az`, `docker`, or `gh`; no deployment env vars; no SSH keys or cloud config dirs |
| Public HTTPS URLs / APK downloads | deployment creation | NOT DONE | cannot be created or verified without hosting/domain credentials; no fake links are claimed |
| Remote cross-app testing | real remote backend | NOT DONE | depends on the blocked deployment above |

## Final delivery checklist status

| Requirement | Status | Exact remaining step / reason |
|---|---|---|
| Public customer website URL, if applicable | NOT APPLICABLE | No customer web interface is implemented; customer interface is the Android app |
| Public restaurant web interface, if available | NOT APPLICABLE | No restaurant web interface is implemented; restaurant interface is the Android app |
| Public delivery partner web interface, if available | NOT APPLICABLE | No delivery web interface is implemented; partner interface is the Android app |
| Public Super Admin URL | BLOCKED | Deploy `deploy/docker-compose.yml` to a VPS/cloud host with a domain; then verify `https://<domain>/admin` |
| Backend API URL | BLOCKED | Same deployment; verify `https://<domain>/health` and `/docs` |
| Remote database connection | PREPARED, NOT DEPLOYED | SQLite file is on the persistent `app_data` volume in the Compose stack; deploy the stack to activate it |
| Customer APK download link | BLOCKED — file built | APK exists at `artifacts/apk/balajibiryani-customer-release.apk`; a real download URL requires hosting/file storage |
| Restaurant APK download link | BLOCKED — file built | APK exists at `artifacts/apk/balajibiryani-restaurant-release.apk`; a real download URL requires hosting/file storage |
| Delivery Partner APK download link | BLOCKED — file built | APK exists at `artifacts/apk/balajibiryani-delivery-release.apk`; a real download URL requires hosting/file storage |
| Verified backend connectivity | LOCAL PASS / REMOTE NOT DONE | 27/27 local smoke checks pass; remote verification awaits deployment |
| Verified cross-application testing | NOT DONE | Requires the deployed HTTPS backend and multiple devices/networks |
| Computer-independent cloud deployment | NOT DONE | Requires user-provided hosting access; the local computer must not be used as production |
| Future Hostinger migration instructions | DONE | See `docs/DEPLOYMENT.md` for VPS setup, env vars, backups, restore, and provider migration |

## What is needed from the project owner to finish deployment

Provide one of the following, then deployment and remote verification can continue:

1. Hostinger VPS (or equivalent) SSH host, username, and SSH key/password, plus a domain or subdomain whose DNS can be pointed at that server; or
2. Credentials for a cloud account that can create a container host and public DNS/HTTPS endpoint.

No deployment has been claimed or faked. The local Windows machine remains a development/build machine only.
