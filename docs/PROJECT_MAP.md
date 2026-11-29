# Project architecture map

This map describes the **existing** platform as inspected on 2026-11-29. It is a source-code and runtime map, not a new design document.

## 1. Four interfaces, one backend

```
Customer Android ─┐
Restaurant Android ├─→ runtime Server URL → /api/v1 → FastAPI app → SQLAlchemy → one Neon Postgres DB
Delivery Android ─┘                                      │
Super Admin web ─── same-origin /api/v1 ─────────────────┘
                                                         ├─ Auth/RBAC
                                                         ├─ Business rules in `configs`
                                                         ├─ Files in Vercel Blob / local uploads
                                                         ├─ Notifications + audit log
                                                         └─ Backup/restore endpoints
```

- Vercel rewrites every path to `api/index.py`, which imports `backend/app/main.py`.
- The public admin website and all API routes are served by the same FastAPI application.
- Android release APKs contain no compiled backend URL. Each app stores the operator-entered Server URL in its own `SharedPreferences`; logout now preserves it.
- Production: `https://balajibiryani-platform.vercel.app`; QA alias: `https://balajibiryani-qa.vercel.app`. They use separate databases.
- `/health` reports environment, DB source/driver/name, DB reachability, schema version, storage mode and JWT mode without secrets; `/health/ready` returns 503 when the DB is unreachable.

## 2. Backend modules (`backend/app/`)

| Module | Responsibility |
|---|---|
| `main.py` | App factory, CORS, router registration, health, startup bootstrap |
| `config.py` | Env configuration; `BALAJI_DATABASE_URL` → `DATABASE_URL` → local SQLite |
| `db.py` | Engine/session factory, SQLite pragmas, compatibility migration helper, `init_db()` |
| `models.py` | Single relational schema (users, roles, restaurants, orders, deliveries, payments, verifications, etc.) |
| `schemas.py` | Pydantic request validation and normalization |
| `security.py` | bcrypt, JWT access/refresh, TOTP MFA, lockout, permission dependencies |
| `errors.py` | Friendly error envelope; no stack traces to clients |
| `services.py` | Pricing, order state machine, notifications, verification helpers, serialization |
| `uploads.py` | Validated image/document/audio storage; backups always private and outside the public upload mount |
| `api/auth.py` | Registration, login/logout/refresh, recovery, MFA, onboarding, deletion |
| `api/catalog.py` | Public restaurants/menu/banners/support config, legal text and audio streaming with path containment |
| `api/customer.py` | Addresses, cart, quotes, orders, chat, reviews, complaints, notifications |
| `api/restaurant.py` | Restaurant onboarding, profile, hours, menu, kitchen, staff, reports |
| `api/delivery.py` | Partner onboarding, availability, assignments, proof, earnings |
| `api/admin.py` | All privileged operations, dashboards, generic CRUD, verification, backups |
| `admin_ui.py`, `templates/`, `static/` | Server-rendered admin website using the same JSON API |

## 3. Android modules (`android/`)

| Module | Responsibility |
|---|---|
| `:core` | Shared Java networking/session/UI library: `ApiClient`, `SessionStore`, `BaseActivity`, `Ui`, `OnboardingOverlay`, `ImageLoader`, `NotificationPoll`, support screens |
| `:customer` | Discovery, cart, checkout, orders, profile, notifications, chat, support |
| `:restaurant` | Onboarding, hours, menu, kitchen queue, staff, reports, support |
| `:delivery` | Onboarding, documents, availability, assignments, proof, earnings, safety, support |

Apps use framework views, `HttpURLConnection`, and `org.json`; no heavy third-party SDKs. Release builds enforce HTTPS.

## 4. Data ownership and shared source of truth

Core tables in `backend/app/models.py`:

- Identity/access: `users`, `roles`, `permissions`, `role_permissions`, `user_roles`, `refresh_tokens`, `audit_logs`
- Marketplace: `restaurants`, `categories`, `items`, `customization_groups`, `customization_options`, `banners`
- Customer: `addresses`, `carts`/cart state, `coupons`, `reviews`, `support_tickets`, `issue_reports`, `notifications`
- Orders: `orders`, `order_items`, `order_events`, `payments`, `refunds`
- Fulfilment: `deliveries`, `delivery_assignments`, `payouts`
- Compliance: `verifications`, `configs`, `backups`, `audio_assets`

Ownership rules are enforced in backend dependencies, not only in UI:

- Customers read only their own orders/addresses/notifications/tickets.
- Restaurant staff are scoped by `restaurant_id`.
- Delivery partners see only assignments addressed to them.
- Admin endpoints check permissions; restaurant-scoped users are confined to their own restaurant in admin CRUD too.
- Role escalation is backend-enforced: non-owners cannot grant `*`, create/assign OWNER/CEO, or edit/delete protected roles.
- Generic admin PATCH cannot rewrite workflow fields (`orders.status`, payment/refund state, verification decisions).
- Private chat access requires an explicit permission, a reason and an audit entry.
- Verification approvals update entity status, account activation, verification rows, and audit.

## 5. Critical workflows

### Authentication
Register → bcrypt hash → user/role rows → JWT access + refresh → Android session (Server URL preserved) → refresh rotation → logout revokes only presented refresh token.

### Verification
Registration → `PENDING` user/entity + `verifications` row → admin queue reads real DB rows → approve/reject → entity status, account activation, verification status, reviewer/timestamp and reason persisted → applicant notified.

### Central order approval
Customer order → server-side repricing and policy snapshot → `PENDING_APPROVAL` + idempotency → admin approves/rejects with reason → restaurant sees only approved orders → delivery assignment → pickup OTP → delivered proof.

## 6. Tests and operations

- `scripts/test.ps1` → backend pytest suite on isolated SQLite DB (27 tests, including hardening regressions).
- `scripts/smoke_test.py` → full HTTP order lifecycle against a live base URL.
- `scripts/admin_check.py` → admin login, 28 nav pages, static assets, cookie-only APIs. Supports env-provided owner credentials.
- `scripts/verification_e2e.py` → Tests A–D for auth, restaurant, delivery, documents.
- `scripts/build-apks.ps1` → six APKs; `scripts/publish-release.ps1` → signed release assets and checksum verification.
- Backups: local SQLite snapshot via `sqlite3.Connection.backup()`; live Postgres logical backups via `POST /api/v1/admin/backups`.
- Docs: `DEPLOYMENT.md`, `RUNBOOK.md`, `SECURITY.md`, `QA.md`, `LIMITATIONS.md`.

## 7. Hardening pass (2026-11-29)

- **Security/RBAC:** private backup storage with checksum validation, history-preserving restore and SQLite pre-restore safety copy; legacy public backup downloads blocked; wildcard/OWNER/protected-role guards; restaurant scope applied to admin CRUD; workflow fields removed from generic PATCH; payments require `payments.manage`; audio path containment; `/admin/users/{id}/process-deletion` anonymizes deletion-requested accounts.
- **Reliability:** idempotent SQLite/Postgres compatibility migrations with `schema.version`; owner password rotation by non-secret fingerprint; production CORS strips localhost; JWT secret minimum length; dev recovery tokens off on Vercel previews; `/health/ready`.
- **Finance:** cumulative refund cap and `PARTIALLY_REFUNDED` state; dashboards net refunds and use billable-order averages; admin dashboard widgets degrade independently; nav hidden by permission.
- **Pending onboarding:** `/api/v1/restaurant/mine/status` and `/api/v1/delivery/mine/status` expose real verification state and review notes before approval; Android dashboards use them instead of hitting approval-gated endpoints.
- **Android integration:** cart envelope `restaurant_id`, option IDs for quotes, `cart_item_id` for edits, category filter metadata, support ticket messages from detail response, hours `0=Sunday`, kitchen toggle retry via reload, delivery assignment status advances through pickup/delivered/fail.

## 8. Deliberate exclusions

Google Sign-in, wallet, card payments, FCM/APNs, background GPS, paid SMS, native maps SDK, and multi-node horizontal scaling remain out of scope as documented in `docs/LIMITATIONS.md`.
