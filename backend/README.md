# Balaji Biryani backend

FastAPI + SQLAlchemy 2 backend for the Balaji Biryani food-delivery platform. Python 3.11.

## Setup

From `S:\balajibiryani-platform`:

```powershell
& 'S:\balajibiryani-platform\.venv\Scripts\python.exe' -m pip install -r 'S:\balajibiryani-platform\backend\requirements.txt'
cd S:\balajibiryani-platform\backend
& 'S:\balajibiryani-platform\.venv\Scripts\python.exe' -m app.seed
& 'S:\balajibiryani-platform\.venv\Scripts\python.exe' -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The seed command prints demo credentials (owner, company admin, support, restaurant, delivery partner, two customers). It is idempotent and can be rerun safely.

Swagger docs: `http://127.0.0.1:8000/docs`. Health: `/health` and `/api/v1/health`.

## Configuration

Settings come from environment variables or `.env` (project root or `backend/`). Important ones:

| Variable | Default | Purpose |
| --- | --- | --- |
| `BALAJI_DATABASE_URL` | `sqlite:///./data/balajibiryani.db` | SQLAlchemy URL; override for isolated DBs/tests |
| `BALAJI_JWT_SECRET` | clearly marked **dev-only** fallback | Access/refresh signing; must be set in production |
| `BALAJI_ENV` | `dev` | `prod`/`production` refuses the dev secret and disables dev recovery tokens by default |
| `BALAJI_ACCESS_MINUTES` / `BALAJI_REFRESH_DAYS` | `15` / `30` | Token lifetimes |
| `BALAJI_UPLOAD_DIR` | `backend/uploads` | Uploaded documents/audio/backups |
| `BALAJI_MAX_UPLOAD_BYTES` | `5242880` | Per-upload size cap |
| `BALAJI_CORS_ORIGINS` | localhost + `10.0.2.2` | Comma-separated allowed origins |
| `BALAJI_SMTP_*` | empty | Optional SMTP settings (no email provider required) |
| `BALAJI_DEV_RECOVERY_TOKENS` | true in dev | Controls password recovery token exposure |

Never put production secrets in source. Startup fails fast when `BALAJI_ENV=prod` and the dev JWT secret is unchanged.

Business policies (fees, support contact, funny error strings, cancellation refund percentages, maintenance, payment methods) live in the `configs` table and are editable through `PATCH /api/v1/admin/configs/{key}`.

## API conventions

- Prefix `/api/v1`; success envelope `{"data": ...}`; list envelope `{"data": {"items": [...], "total": n, "page": p}}`.
- Errors: `{"error": {"code", "message", "retryable", "support": {"phone", "email"}}}`; real tracebacks are logged server-side only.
- Auth: `Authorization: Bearer <access>`. The web admin UI may instead send the same JWT in an HttpOnly cookie `balajibiryani_admin_token` (also accepts `balajibiryani_token`); refresh accepts `balajibiryani_admin_refresh` when no JSON body is supplied. Validation and permissions are identical.
- Money is integer paise (`*_cents`). Order creation requires `Idempotency-Key`.
- All admin endpoints check permissions server-side; restaurant data is scoped by `user_roles.restaurant_id`/`staff`.

## Tests

```powershell
cd backend
& 'S:\balajibiryani-platform\.venv\Scripts\python.exe' -m pytest -q
```

Tests use an isolated temporary SQLite database (set via `BALAJI_DATABASE_URL` in `tests/conftest.py`) and do not touch the development DB.

## Implementation notes / deviations

- `users.preferences_json` and `users.delivery_online` are extra columns used by the preferences and delivery-availability endpoints; `orders.note` stores the optional note from order creation. `init_db()` adds them to older databases.
- Historical snapshots: order items, address and policy JSON are stored on the order; FKs use `ON DELETE SET NULL` so deletes never rewrite history. User deletion is soft (`deleted_at`).
- Restaurant hours/holidays are evaluated in UTC for v1 (configurable per restaurant is not part of the contract).
- Payouts and COD/manual/mock payments are local records only; no card storage or payment provider is used.
- The rate limiter is in-process; production should also rate-limit at the reverse proxy. HTTPS is required in production (terminate TLS at the proxy).
- Backups/restore support SQLite only.
- `messages.read` must be explicitly granted (wildcard `*` alone does not satisfy it) and every access requires a non-empty `reason` that is written to the audit log.
- The web admin UI router from `app/admin_ui.py` is included unchanged; static uploads are mounted at `/uploads`.
