# Security and privacy

## Authentication

- Passwords are hashed with **bcrypt** (cost factor configured in code); plain passwords are never stored.
- Access tokens are short-lived JWTs (15 minutes). Refresh tokens rotate on use and are stored only as hashes.
- Failed logins are counted and the account is locked temporarily after repeated failures.
- Optional TOTP MFA is available for privileged accounts.
- Android apps store tokens in app-private `SharedPreferences`; admin cookies are `HttpOnly`, `SameSite=Lax`.

## Authorization

- Every privileged endpoint checks a backend permission code. Hiding a button in the UI is never the only control.
- Restaurant-scoped endpoints verify that the staff member belongs to that restaurant.
- Delivery endpoints verify assignment ownership.
- Customer endpoints verify ownership of orders, addresses, tickets and notifications.
- `messages.read` is a special permission: it requires an explicit grant, a non-empty reason on every request, and writes an audit record. Admins do not get blanket access to private chat.

## Business-rule integrity

- Prices, discounts, taxes and fees are recalculated server-side from database values.
- Order state transitions are validated by a state machine; illegal transitions return HTTP 409.
- Idempotency keys prevent duplicate orders/retries from creating duplicates.
- Each order keeps snapshots of item prices, address and policy so later config changes do not rewrite history.

## Input and files

- Pydantic schemas validate request shapes; SQLAlchemy ORM prevents SQL injection.
- Jinja2 autoescaping and `textContent`/`esc()` in JavaScript prevent XSS.
- Uploads are validated by extension, MIME type and size. Uploaded documents are not exposed publicly; audio/images are served through controlled endpoints.
- CSRF risk is reduced by `SameSite=Lax` cookies and JSON API design; admin state-changing requests should be same-origin.

## Transport

- Development uses cleartext HTTP for the emulator and localhost only.
- Production requires HTTPS via a reverse proxy. Do not expose the raw server to the internet.

## Privacy

- Only data needed for delivery is collected.
- Addresses and contact details are visible only to the customer, the assigned restaurant/partner where necessary, and authorized operations staff.
- Partner location is shared only for an active, assigned delivery while the delivery screen is foregrounded, with runtime permission and an online connection. The backend validates assignment ownership/state, accuracy, minimum interval and device time; terminal order transitions delete the single current-position row. No history is kept and no background location service exists.
- Customer, restaurant and delivery tracking endpoints are scoped to the order/assignment the caller is entitled to see. The admin live map requires `delivery.live_view` and returns only active current positions; coordinates are never public. Tracking responses carry `Cache-Control: no-store` and ETags for cheap 304 polling.
- Address coordinates are captured only from a confirmed map pin/device fix, validated for range, and shown only to the customer, assigned restaurant/partner where necessary, and authorized operations staff.
- Account deletion is requestable from the customer app and processed by an admin with an audit trail.
- Logs never include passwords, tokens or message bodies. Real exception details are written only to server logs.
- Error popups show friendly, humorous messages with Retry (only when safe) and Help buttons; they never expose stack traces.

## Audit and backups

- Admin mutations, refunds, role changes, verification decisions and message access are recorded in `audit_logs`.
- Backups contain personal data. They are stored as **private** objects (`backups/` folder); ordinary uploads remain public. Restore preserves current `audit_logs` and `backups` rows and creates a pre-restore safety copy for SQLite.
- Data retention is configurable; follow applicable law before deleting records.

## Things you must do in production

- Set `BALAJI_JWT_SECRET` (at least 32 random characters) from a secure environment variable (never commit it).
- Replace the development APK signing keystore.
- Disable development recovery-token display.
- Configure HTTPS and firewall rules.
- Create strong unique passwords for seeded accounts immediately.
