# Balaji Biryani — self-hosted food delivery platform

A complete food delivery system with **three native Android apps** and a **web admin panel**, backed by one FastAPI + PostgreSQL service. It is deployed live on Vercel with Neon Postgres and Vercel Blob; SQLite is used only for local development. No paid APIs, no mandatory subscriptions, and no Google Play account are required to install the signed APKs.

## What is included

| Component | Technology | Status |
|---|---|---|
| Customer Android app | Native Java 17, Android SDK | Implemented |
| Restaurant Android app | Native Java 17, Android SDK | Implemented |
| Delivery partner Android app | Native Java 17, Android SDK | Implemented |
| Web admin panel | Server-rendered Jinja2 + vanilla JS | Implemented |
| Unified backend | Python 3.12 · FastAPI · SQLAlchemy · Neon Postgres (SQLite locally) | Live on Vercel |
| Database migrations & seed | Alembic-compatible models + idempotent seed | Implemented |
| Automated tests | pytest | Implemented |
| Signed APK builds | Gradle 8.9 + AGP 8.7.3 | Implemented |

## Quick start (Windows, development only)

The steps below are for **local development and testing only**. Production already runs independently of this computer on Vercel. The Docker stack in `deploy/` remains available as a provider-neutral self-hosting alternative.

Open **PowerShell** in this folder and run:

```powershell
.\scripts\start.ps1
```

That script will:
1. create/use the Python 3.11 virtual environment,
2. install the free/open-source dependencies,
3. create the SQLite database and seed demo data,
4. start the server at **http://127.0.0.1:8000**.

Then open:

- Web admin panel: <http://127.0.0.1:8000/admin>
- API documentation: <http://127.0.0.1:8000/docs>
- Health check: <http://127.0.0.1:8000/health>

**Seed credentials** (local development and the isolated preview environment only; never use these in production):

| Role | Username | Password |
|---|---|---|
| Owner / Root Super Admin | `owner` | `Owner@12345` |
| Company Admin (CEO) | `ceo` | `Ceo@12345` |
| Restaurant Admin | `restaurant` | `Resto@12345` |
| Delivery Partner | `delivery` | `Delivery@12345` |
| Customer | `customer` | `Customer@12345` |
| Customer | `customer2` | `Customer@12345` |
| Support Admin | `support` | `Support@12345` |

## Android apps

Build installable APKs:

```powershell
.\scripts\build-apks.ps1
```

APKs are copied to `artifacts/apk/`:

- `balajibiryani-customer-release.apk`
- `balajibiryani-restaurant-release.apk`
- `balajibiryani-delivery-release.apk`

Verified public downloads (GitHub Release v1.0.0, HTTPS):

- [Customer APK](https://github.com/Shumanlalu/balajibiryani-platform/releases/download/v1.0.0/balajibiryani-customer-release.apk)
- [Restaurant APK](https://github.com/Shumanlalu/balajibiryani-platform/releases/download/v1.0.0/balajibiryani-restaurant-release.apk)
- [Delivery Partner APK](https://github.com/Shumanlalu/balajibiryani-platform/releases/download/v1.0.0/balajibiryani-delivery-release.apk)

Install on a phone with `adb install -r <apk>` or by opening the file on the device (enable "Install unknown apps" for your file manager).

**Connecting apps to the server**

Release APKs contain **no localhost, emulator, or LAN default address**. On first launch, tap **Server URL** on the sign-in screen and enter `https://balajibiryani-platform.vercel.app`. The app appends `/api/v1` automatically and saves the address on the device, so testers enter it only once. Release builds allow HTTPS only; debug builds may use HTTP for local development.

A missing server URL produces a friendly in-app message instead of a connection error to a non-existent address.

## Live deployment status

| Service | Public URL | Notes |
|---|---|---|
| Super Admin website | <https://balajibiryani-platform.vercel.app/admin> | Owner credentials are stored as Vercel environment variables, not in source |
| Backend API | <https://balajibiryani-platform.vercel.app/api/v1> | Health: <https://balajibiryani-platform.vercel.app/health> |
| API documentation | <https://balajibiryani-platform.vercel.app/docs> | Swagger UI |
| Isolated QA environment | <https://balajibiryani-qa.vercel.app> | Stable QA alias with the verification approval buttons; shares the QA database with the older preview URL below |
| Older QA app server URL | <https://balajibiryani-platform-j9fkcci1y-shuman2.vercel.app> | Still live for installed apps; same QA database and demo data |
| Customer APK | [Download](https://github.com/Shumanlalu/balajibiryani-platform/releases/download/v1.0.0/balajibiryani-customer-release.apk) | Signed release build |
| Restaurant APK | [Download](https://github.com/Shumanlalu/balajibiryani-platform/releases/download/v1.0.0/balajibiryani-restaurant-release.apk) | Signed release build |
| Delivery APK | [Download](https://github.com/Shumanlalu/balajibiryani-platform/releases/download/v1.0.0/balajibiryani-delivery-release.apk) | Signed release build |

Production is connected to GitHub `main`; every push deploys automatically. Demo accounts are absent from production. The Docker Compose + Caddy package in `deploy/` remains a provider-neutral alternative for self-hosting.

## Central order workflow

All orders begin in `PENDING_APPROVAL`. Only an authorized admin can approve or reject. The restaurant never sees an order before approval. Invalid status jumps are rejected by the backend. See `SPEC.md` section 4 for the full state machine.

## Money, payments and refunds

- All amounts are stored in **paise** (integer) with immutable snapshots on each order.
- Supported methods in v1: **COD** and **MANUAL** verification (configuration-driven).
- No card data is stored. No payment provider is required or integrated by default.
- Frontend confirmation is never treated as authoritative; payment status is changed only by the backend/admin.
- Refunds are tracked with records and follow the configured policy snapshot at order time.

## Free-by-design choices

- SQLite (embedded), Python/FastAPI, Java/Android SDK, server-rendered admin UI — all free/open source.
- In-app notifications are DB-backed and polled while the app is active. No FCM/push account is required.
- Optional SMTP email uses your own configured provider; no email service is bundled.
- Maps and geocoding use open-source MapLibre/OpenStreetMap and the free OSRM/Nominatim proxies in the backend; no Google Maps/Places/Geocoding/Directions paid API is used.
- Live tracking uses foreground-only Android location and scoped polling with ETags; navigation can also hand off to any installed maps app through `geo:`.
- Audio files are self-hosted and optional.

## Costs you may choose to incur later (NOT required now)

- Hosting/domain/HTTPS certificate for public access (a VPS + Let's Encrypt is low-cost). Development tunnels must never be used as production infrastructure.
- A payment gateway if you want automatic online payments (fees apply; optional).
- A push notification provider if you want background push beyond the free in-app polling (optional).
- A paid support desk if you replace the built-in ticket system (optional).
- Google Play Developer account only if you want Play Store distribution (one-time fee); development APKs are free.

Nothing above is required for local development, and nothing is purchased automatically.

## Documentation

- `SPEC.md` — authoritative API/data contract.
- `docs/ARCHITECTURE.md` — modules, request flow, data ownership.
- `docs/RUNBOOK.md` — start/stop, backups, restore, APK install, troubleshooting.
- `docs/SECURITY.md` — authentication, RBAC, privacy, what is enforced where.
- `docs/LIMITATIONS.md` — honest list of v1 limitations and PENDING features.
- `docs/DEPLOYMENT.md` — cloud deployment, backups, and Hostinger/VPS migration guide.
- `docs/QA.md` — test plan, results, and honest deployment-status record.
- `scripts/admin_check.py` — repeatable web-admin login/page/asset/cookie verification.

## Important notes

- The release APKs are signed with a dedicated production keystore generated for v1.0.0. The keystore, password, and alias are backed up as Vercel Secrets; the local `android/local.properties` file is git-ignored and must never be committed.
- Do not expose port 8000 directly to the internet. Use the Caddy HTTPS reverse proxy in `deploy/` and restrict the VPS firewall to ports 80/443.
- The Owner account still cannot read private customer–delivery chat without an explicit `messages.read` grant, a stated reason, and an audit log entry.

This is a real working system with deliberate v1 scope boundaries documented in `docs/LIMITATIONS.md` — read that file before deploying.
