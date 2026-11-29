# Architecture

## Overview

```
Android apps (3) ─┐
                  ├─→ FastAPI REST API (/api/v1) ─→ SQLAlchemy ─→ SQLite
Web admin UI ─────┘          │                         │
                             ├─→ Auth/RBAC             ├─→ local uploads (images, audio, docs)
                             ├─→ Order state machine   └─→ backups/*.db
                             ├─→ Notifications
                             └─→ Audit log
```

The web admin panel is server-rendered (Jinja2) and uses the **same JSON API** as the Android apps. Its cookies are converted to bearer-equivalent authentication by the backend, so authorization logic exists in exactly one place.

## Modules

### Backend (`backend/app/`)
- `main.py` — application factory, CORS, router registration, startup.
- `config.py`, `db.py` — environment configuration and session lifecycle.
- `models.py` — relational schema with historical snapshots.
- `security.py` — bcrypt, JWT access/refresh, TOTP MFA, permission dependencies, lockout.
- `errors.py` — friendly error envelope, global exception handlers, secure logging.
- `schemas.py` — Pydantic request validation.
- `api/auth.py` — registration, login, refresh, recovery, MFA, deletion, onboarding.
- `api/catalog.py` — restaurants, menu, banners, support config.
- `api/customer.py` — addresses, cart, quotes, orders, chat, reviews, tickets, notifications.
- `api/restaurant.py` — restaurant profile, schedule, menu, kitchen queue, staff, reports.
- `api/delivery.py` — availability, assignments, proof of delivery, earnings.
- `api/admin.py` — all privileged operations and generic resource management.
- `admin_ui.py` + `templates/` + `static/` — web admin panel.
- `seed.py` — idempotent demo data.

### Android (`android/`)
- `:core` — shared Java library: `ApiClient`, `SessionStore`, `AppError`, `BaseActivity`, `OnboardingOverlay`, `ImageLoader`, `NotificationPoll`, JSON helpers.
- `:customer`, `:restaurant`, `:delivery` — three independent applications, each with an original but consistent design.

Apps deliberately avoid third-party libraries. They use framework views, `HttpURLConnection` and `org.json`, which keeps APKs small and compatible with low-end devices.

## Request lifecycle (example: customer places an order)

1. App sends `POST /api/v1/orders` with `Idempotency-Key` and bearer token.
2. Backend validates token, permission and rate limits.
3. Backend re-prices the cart from database values (never trusting client prices), validates coupon, restaurant hours/holiday/pause/busy/capacity, and policy snapshot.
4. Order is created as `PENDING_APPROVAL`; payment record, event and notification are written in one transaction.
5. Duplicate idempotency key returns the original order instead of creating a second one.
6. Admin approves → event + notification → restaurant sees the order.
7. Restaurant prepares → assignment → pickup OTP → delivery OTP proof → delivered.
8. Each transition is checked against the state machine and recorded.

## Data ownership rules

- A restaurant account can only read/write rows where `restaurant_id` matches its staff assignment.
- A delivery partner can only read assignments addressed to them.
- Customers can only read their own orders, addresses, notifications and tickets.
- Chat messages are visible only to the two participants while a delivery is active.
- Admin access is permission-scoped; private message access additionally requires a reason and is audited.

## Configuration

Business rules live in the `configs` table and are editable in the web admin panel. Each order stores a `policy_snapshot_json`, so changing a fee or refund policy later never silently changes an earlier order.

## Why SQLite

SQLite is free, embedded, reliable for a single-server deployment, and supports online backups through Python's `sqlite3.Connection.backup()`. It avoids a separate database service and heavy Docker setup. For multi-node scale, the SQLAlchemy layer can be pointed at PostgreSQL with a connection-string change and migrations.
