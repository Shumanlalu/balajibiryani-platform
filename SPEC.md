# Balaji Biryani Platform — Build Contract (v1)

This file is the authoritative contract shared by the backend, web admin panel and the three Android apps.
Do not invent different field names. If something is not specified, choose the simplest secure option and document it.

## 0. Product name and layout

- Product name: **Balaji Biryani** (original branding; Hindi + English UI where practical).
- Root: `S:\balajibiryani-platform`
- `backend/` — FastAPI + SQLAlchemy 2 + SQLite (Python 3.11 venv at `.venv`).
- `backend/app/templates/`, `backend/app/static/`, `backend/app/admin_ui.py` — web admin panel (owned by integrator).
- `android/` — one Gradle project with modules `:core`, `:customer`, `:restaurant`, `:delivery`.
- `docs/` — architecture, runbook, security, limitations.
- `scripts/` — one-click start/build scripts.

## 1. Conventions

- API prefix: `/api/v1`. JSON only.
- Success envelope: `{"data": <payload>}`. List payload: `{"data": {"items": [...], "total": n, "page": p}}`.
- Error envelope (HTTP status preserved):
  `{"error": {"code": "ORDER_INVALID_STATE", "message": "<friendly funny message>", "retryable": false, "support": {"phone": "...", "email": "..."}}}`
  - `message` must be human-friendly, humorous but appropriate, never a stack trace or DB error.
  - Real technical detail goes only to server logs.
  - `retryable=true` only for safe retries (network/5xx), never for payment/order creation.
- Auth header: `Authorization: Bearer <access_token>`.
- Idempotency: header `Idempotency-Key` on `POST /orders` (and any money-moving POST). Server stores key per user.
- Money: integer **paise** (`*_cents` fields). Never floats for money.
- Timestamps: ISO-8601 UTC strings.
- All business rules, pricing, status transitions and authorization enforced on the backend.
- Android apps use plain Java 17 + Android framework + `org.json` + `HttpURLConnection` (no heavy dependencies).
- Base URL for Android is a `strings.xml` value `api_base_url`; default `http://10.0.2.2:8000/api/v1` (emulator).
- Web admin is server-rendered HTML (Jinja2) + small vanilla JS fetch calls; no npm build step.

## 2. Database tables (SQLAlchemy models)

Use `Decimal`/integer columns as noted. Every table has `id` integer PK unless stated.

1. `users`: public_id(uuid), username(unique), email, phone, password_hash, full_name, avatar_url, locale(default 'en'), is_active, is_approved, onboarding_done, failed_attempts, locked_until, mfa_secret, mfa_enabled, deletion_requested_at, deleted_at, last_login_at, created_at, updated_at.
2. `roles`: name(unique), description, is_system. `permissions`: code(unique), description. `role_permissions`(role_id, permission_id). `user_roles`(user_id, role_id, restaurant_id nullable).
3. `refresh_tokens`: user_id, token_hash(unique), expires_at, revoked, created_at.
4. `addresses`: user_id, label, line1, line2, landmark, city, pincode, instructions, is_default, created_at.
5. `restaurants`: owner_user_id, name, slug(unique), description, phone, email, address_line, city, pincode, logo_url, banner_url, approval_status(PENDING/APPROVED/REJECTED), is_open, is_paused, busy_mode, prep_time_min, capacity, avg_rating, config_json, verified_at, created_at, updated_at.
6. `restaurant_hours`: restaurant_id, day_of_week(0-6), open_time, close_time, is_closed.
7. `restaurant_holidays`: restaurant_id, date, reason.
8. `staff`: restaurant_id, user_id, role_code, is_active.
9. `categories`: restaurant_id, name, description, image_url, is_active, schedule_json, sort_order.
10. `items`: restaurant_id, category_id, name, description, price_cents, image_url, is_available, is_vegetarian, track_stock, stock_qty, prep_time_min, sort_order.
11. `customization_groups`: item_id, name, min_select, max_select, is_required, sort_order.
12. `customization_options`: group_id, name, price_cents, is_available, sort_order.
13. `carts`: user_id, restaurant_id, idempotency_key, created_at, updated_at.
14. `cart_items`: cart_id, item_id, quantity, options_json (list of option ids), note.
15. `coupons`: code(unique), type(PERCENT/FIXED), value, min_order_cents, max_discount_cents, usage_limit, used_count, valid_from, valid_to, applicable_restaurant_id(nullable), is_active.
16. `orders`: public_id(unique, e.g. `BB-<date>-<random>`), user_id, restaurant_id, address_id, address_snapshot_json, status, payment_status, payment_method, subtotal_cents, discount_cents, delivery_fee_cents, service_fee_cents, tax_cents, total_cents, coupon_code, policy_snapshot_json, idempotency_key(unique), scheduled_for, cancel_reason, created_at, updated_at, approved_at, rejected_at.
17. `order_items`: order_id, item_id, name_snapshot, image_url, unit_price_cents, options_json (list of {name, price_cents}), quantity.
18. `order_events`: order_id, from_status, to_status, actor_id, actor_role, note, created_at.
19. `payments`: order_id, provider(MANUAL/COD/MOCK), reference, status(PENDING/PAID/FAILED/REFUNDED), amount_cents, verified_by, raw_json, created_at.
20. `refunds`: order_id, payment_id, amount_cents, status(PENDING/APPROVED/COMPLETED/REJECTED), reason, reference, created_by, created_at.
21. `deliveries`: order_id(unique), partner_id, status, pickup_otp, delivery_otp, proof_json, failed_attempts, note, accepted_at, picked_at, delivered_at, created_at.
22. `delivery_assignments`: order_id, partner_id, assigned_by, status(OFFERED/ACCEPTED/REJECTED/REASSIGNED), created_at.
23. `notifications`: user_id, title, body, type, data_json, is_read, created_at.
24. `support_tickets`: ticket_no(unique), user_id, order_id(nullable), category, subject, description, status(OPEN/IN_PROGRESS/RESOLVED/CLOSED), priority, created_at, updated_at.
25. `ticket_messages`: ticket_id, sender_id, message, is_staff, created_at.
26. `chat_messages`: order_id, sender_id, body, created_at (only while delivery status is ASSIGNED/PICKED_UP).
27. `reviews`: order_id(unique), user_id, restaurant_id, rating(1-5), comment, is_visible, created_at.
28. `issue_reports`: order_id, user_id, issue_type(MISSING/WRONG/DAMAGED/DELAY/OTHER), item_name, description, status(OPEN/RESOLVED), resolution, created_at.
29. `banners`: title, subtitle, image_url, target_url, is_active, sort_order.
30. `audit_logs`: actor_id, actor_username, action, entity, entity_id, details_json, ip, created_at.
31. `configs`: key(PK string), value_json, description, updated_by, updated_at.
32. `audio_assets`: event_code(unique), name, file_path, mime, size_bytes, is_enabled, volume(0-100), updated_at.
33. `payouts`: entity_type(RESTAURANT/DELIVERY), entity_id, period_start, period_end, amount_cents, status(PENDING/PAID), reference, created_at.
34. `verifications`: user_id, entity_type(RESTAURANT/DELIVERY), document_type, document_path, status(PENDING/APPROVED/REJECTED), note, reviewed_by, reviewed_at, submitted_at.
35. `backups`: file_path, size_bytes, created_by, created_at, status.

Use ON DELETE rules that preserve historical order snapshots; soft-delete users where possible.

Seed data (`python -m app.seed`): owner account `owner` / `Owner@12345`, demo company admin, demo restaurant + restaurant admin, demo delivery partner, 2 customers, menu items, banners, configs, permissions/roles. Print credentials. Seed must be idempotent.

## 3. Permissions (codes)

`*`, `users.view`, `users.manage`, `restaurants.view`, `restaurants.manage`, `partners.view`, `partners.manage`, `orders.view`, `orders.approve`, `orders.assign`, `orders.cancel`, `refunds.manage`, `payments.view`, `coupons.manage`, `banners.manage`, `notifications.manage`, `support.manage`, `complaints.manage`, `config.manage`, `roles.manage`, `audit.view`, `analytics.view`, `backups.manage`, `maintenance.manage`, `audio.manage`, `messages.read` (special: requires explicit grant + reason logged), `restaurant.staff.manage`, `payouts.view`.

Roles: `OWNER` (all, but `messages.read` still requires explicit reason logging), `CEO` (configurable subset), `SUPPORT`, `FINANCE`, `OPERATIONS`, `RESTAURANT_ADMIN`, `RESTAURANT_STAFF`, `DELIVERY_OPERATIONS`, `CUSTOMER`, `DELIVERY_PARTNER`.

Backend must check permission for every admin endpoint, scoped by restaurant_id where relevant.

## 4. Order state machine

```
PENDING_APPROVAL -> APPROVED | REJECTED | CANCELLED
APPROVED         -> PREPARING | CANCELLED
PREPARING        -> READY_FOR_PICKUP | CANCELLED
READY_FOR_PICKUP -> ASSIGNED | CANCELLED
ASSIGNED         -> PICKED_UP | FAILED_DELIVERY | CANCELLED
PICKED_UP        -> DELIVERED | FAILED_DELIVERY
FAILED_DELIVERY  -> ASSIGNED | CANCELLED
```
Terminal: DELIVERED, REJECTED, CANCELLED. Any illegal transition -> 409 `ORDER_INVALID_STATE`.
Every transition writes `order_events` and creates notifications to relevant users.

## 5. API endpoints

### Auth / account (`/api/v1/auth`, `/api/v1/users`)
- `POST /auth/register` body `{role, username, password, email?, phone?, full_name?, restaurant_name?, ...}` -> 201 `{user, access, refresh}`; role in customer|restaurant|delivery. New accounts are `is_approved=false` for restaurant/delivery and can only see onboarding status.
- `POST /auth/login` `{username, password, mfa_code?}` -> `{user, access, refresh, mfa_required}`. Brute-force lock after 5 failures/15 min.
- `POST /auth/refresh` `{refresh}` -> `{access, refresh}` (rotation).
- `POST /auth/logout` -> 204.
- `GET /auth/me` -> user + roles + permissions.
- `POST /auth/password/forgot` `{username_or_email}` -> `{recovery_token?}` (only when config `auth.dev_recovery_tokens=true`); otherwise queued email if SMTP configured.
- `POST /auth/password/reset` `{recovery_token, new_password}`.
- `POST /auth/mfa/enroll` -> `{secret, otpauth_uri}`; `POST /auth/mfa/verify` `{code}`; `POST /auth/mfa/disable` `{code}`.
- `POST /auth/delete-request` `{reason}`; `POST /auth/onboarding/complete`.
- `GET /users/me`, `PATCH /users/me`, `POST /users/me/change-password` `{old_password, new_password}`, `GET /users/me/preferences`, `PATCH /users/me/preferences`.

### Public catalogue
- `GET /restaurants?query=&category=&page=1&limit=20`
- `GET /restaurants/{id}`, `GET /restaurants/{id}/menu`
- `GET /categories?restaurant_id=`
- `GET /banners`
- `GET /support/config` -> phone/email/contact url + funny error strings.

### Customer (`/api/v1`)
- `GET/POST /addresses`, `PATCH/DELETE /addresses/{id}`
- `GET /cart`, `POST /cart/items` `{item_id, quantity, options:[option_id], note?}`, `PATCH /cart/items/{id}`, `DELETE /cart/items/{id}`
- `POST /coupons/validate` `{code, restaurant_id, subtotal_cents}` -> `{valid, discount_cents, reason}`
- `POST /orders/quote` `{restaurant_id, address_id, coupon_code?, items:[{item_id,quantity,options}]}` -> full price breakdown computed server-side
- `POST /orders` `{address_id, payment_method: COD|MANUAL|MOCK, coupon_code?, scheduled_for?, note?}` with `Idempotency-Key`; server re-prices cart, checks restaurant open/busy/capacity, creates order in PENDING_APPROVAL + payment row + events; duplicate key returns the original order (200).
- `GET /orders/mine?status=&page=`, `GET /orders/{id}`, `GET /orders/{id}/events`
- `POST /orders/{id}/cancel` `{reason}` (only allowed states/policy)
- `POST /orders/{id}/review` `{rating, comment}` (DELIVERED only)
- `POST /orders/{id}/report` `{issue_type, item_name?, description}`
- `GET/POST /orders/{id}/chat`, `GET /orders/{id}/chat/since?after=id` (active delivery only, participant only)
- `GET /orders/{id}/tracking` — customer's own order only; current partner position, pickup/drop, route/distance/ETA, stale state; ETag/304 polling, `no-store`.
- `GET /geo/search?q=&latitude=&longitude=&limit=`, `GET /geo/reverse?latitude=&longitude=&zoom=`, `GET /geo/route?from_lat=&from_lng=&to_lat=&to_lng=` — authenticated backend proxy to OSM Nominatim/OSRM with caching, one-request-per-second throttling and self-host overrides. No client-side paid API calls.
- `GET /notifications?unread_only=&page=`, `POST /notifications/read` `{ids?:[]}`
- `GET/POST /support/tickets`, `GET /support/tickets/{id}`, `POST /support/tickets/{id}/messages`

### Restaurant (`/api/v1/restaurant`)
- `POST /restaurant/register` `{restaurant_name, ...documents}` (multipart or JSON with uploaded paths)
- `GET /restaurant/mine`, `PATCH /restaurant/mine` (accepts `latitude`, `longitude`, `geo_accuracy_m` for the confirmed pickup pin)
- `PUT /restaurant/mine/hours` `{hours:[...]}`, `PUT /restaurant/mine/holidays` `{holidays:[...]}`
- `POST /restaurant/mine/toggle` `{field: is_open|is_paused|busy_mode, value: bool}`
- `GET /restaurant/mine/orders?status=`, `POST /orders/{id}/accept`, `/prepare`, `/ready` (same `/orders` router, permission-scoped)
- `GET /restaurant/orders/{id}/tracking` — scoped to the signed-in restaurant's own order; same current-position/ETA payload as customer tracking.
- CRUD `GET/POST/PATCH/DELETE /restaurant/mine/categories`, `/restaurant/mine/items`, `GET /restaurant/mine/items/{id}`, `PATCH /restaurant/mine/items/{id}/customizations` `{customization_groups:[{name,min_select,max_select,is_required,options:[{name,price_cents,is_available}]}]}`, `POST /restaurant/mine/items/{id}/availability`
- Orders in `PENDING_APPROVAL` are hidden from restaurant list and detail endpoints until an admin approves them.
- `GET /restaurant/mine/reports`, `GET /restaurant/mine/payouts`, `GET /restaurant/mine/staff`, `POST /restaurant/mine/staff`
- `GET /restaurant/mine/verifications`, `POST /restaurant/mine/verifications`

### Delivery (`/api/v1/delivery`)
- `POST /delivery/register` `{...documents}`
- `GET /delivery/me`, `PATCH /delivery/me`, `POST /delivery/availability` `{online: bool}`
- `GET /delivery/assignments?status=`, `POST /delivery/assignments/{id}/accept`, `/reject` `{reason?}`
- `POST /deliveries/{id}/pickup`, `POST /deliveries/{id}/delivered` `{delivery_otp, proof_note?}`, `POST /deliveries/{id}/fail` `{reason}`
- `POST /delivery/assignments/{id}/location` `{latitude, longitude, accuracy_m?, source: gps|network|manual}` — foreground partner ping, validated against assignment ownership, online/approved state, active status, accuracy and time.
- `GET /delivery/assignments/{id}/tracking` — scoped view of the partner's own active delivery.
- `GET /delivery/history`, `GET /delivery/earnings`, `POST /delivery/issues` `{order_id, description}`

### Admin (`/api/v1/admin`)
- `GET /admin/dashboard`, `GET /admin/analytics?from=&to=`, `GET /admin/health`
- Generic CRUD: `/admin/{resource}` for resources `users, restaurants, partners, orders, coupons, banners, notifications, support_tickets, issue_reports, payouts, verifications, staff, audio_assets, configs, roles, permissions, backups`; support `GET list`, `GET {id}`, `PATCH {id}`, `DELETE {id}` where safe.
- `POST /admin/orders/{id}/approve`, `/reject` `{reason}`, `/assign` `{partner_id}`, `/reassign` `{partner_id, reason}`, `/cancel`, `/refund` `{amount_cents?, reason}`
- `POST /admin/restaurants/{id}/verify`, `POST /admin/partners/{id}/verify` `{approve: bool, note?}`
- `POST /admin/roles`, `PATCH /admin/roles/{id}`, `POST /admin/roles/{id}/permissions` `{permission_codes:[]}`
- `POST /admin/users/{id}/roles` `{role_codes:[], restaurant_id?}`
- `GET /admin/audit?actor=&entity=&from=&to=`
- `GET /admin/messages?order_id=&reason=` — requires `messages.read` AND non-empty `reason`; writes audit log. No blanket access.
- `GET /admin/live-deliveries` — requires `delivery.live_view`; active current positions only, with order IDs/status/last updates for the operations map. No private history.
- `POST /admin/maintenance` `{enabled, message}`; `POST /admin/backups` (sqlite online backup); `POST /admin/backups/{id}/restore`
- `POST /admin/audio` multipart upload `{event_code, name, is_enabled, volume}`; `GET /admin/audio`, `PATCH /admin/audio/{id}`, `DELETE /admin/audio/{id}`, `GET /audio/{event_code}` public stream.
- `GET /admin/configs`, `PATCH /admin/configs/{key}` `{value}` — policies, fees, support contact, payment methods, notification templates, funny error messages.

## 6. Config keys (defaults)

`support.phone`, `support.email`, `support.contact_url`, `fees.delivery_cents`, `fees.service_cents`, `fees.tax_percent`, `orders.approval_required` (default true), `orders.auto_approve_below_cents` (default 0 = off), `cancellation.refund_before_prepare_percent` (100), `cancellation.refund_after_prepare_percent` (50), `delivery.auto_assign` (false), `delivery.accept_timeout_seconds` (120), `location.update_min_seconds` (10), `location.stale_after_seconds` (120), `location.max_accuracy_m` (200), `auth.dev_recovery_tokens` (true in dev, false in prod), `auth.min_password_length` (8), `maintenance.enabled` (false), `maintenance.message`, `payment.methods` (`["COD","MANUAL"]`), `notifications.enabled` (true), `errors.funny` (map of code->message), `privacy.retention_days` (365). OSM providers are environment overrides, not paid config: `BALAJI_GEOCODER_URL`, `BALAJI_ROUTER_URL`, `BALAJI_GEO_USER_AGENT`, `BALAJI_GEO_TIMEOUT_SECONDS`.

## 7. Web admin panel (server-rendered)

Login page, dashboard, and navigation for: users, restaurants, delivery partners, orders (approval queue with Approve/Reject/Assign/Reassign), refunds/payments, coupons, banners, notifications, support tickets, complaints, cancellation/refund policy, delivery fees, verification queue, roles & permissions, analytics, audit logs, system health, backups, support contact, email settings, audio management, platform settings, maintenance mode, privacy/legal content. Use one shared layout with sidebar, top bar, cards, tables, badges, toast messages. All writes call the JSON API with the admin's session token (cookie or embedded token). Must enforce that UI hides unauthorized actions, but backend remains the authority.

## 8. Android apps (shared core module)

`core` provides: `ApiClient` (HttpURLConnection, JSON, bearer token, refresh on 401, timeouts, TLS), `SessionStore` (SharedPreferences), `AppError` (friendly message, retryable, support), `BaseActivity` (progress, funny error dialog with **Retry** + **Help** buttons side by side, support contact from `/support/config`, network recovery), `OnboardingOverlay` (short 4–6 step guided highlights, once per account, replay from Help/Settings), `Json` helpers, `NotificationPoll` (in-app polling, local notification), `ImageLoader` (memory/disk cache, no external deps).

Customer screens: Splash/Login/Register/Recovery, Home (banners, search, restaurants, categories), RestaurantDetail (menu + item customization + add to cart), Cart (transparent breakdown, coupon, address, payment method, place order with idempotency key), Orders (status, scoped live tracking map with partner marker/route/ETA/stale state, events, chat during active delivery, reorder, review, report issue), AddressMap (device location, OSM search/reverse, tap-to-move pin, full manual entry, exact confirmed coordinates), Support (tickets), Profile (addresses, security, delete request, replay guide, language). No wallet, no Google sign-in (show `PENDING` label only).

Restaurant screens: Login/Register (verification upload), Dashboard (approval state, open/paused/busy toggles, incoming orders), OrderDetail (status buttons plus scoped rider/pickup/drop/route/ETA/stale tracking map), Menu management (categories/items/availability), Hours & holidays, Reports/payouts, Staff, Support, guide.

Delivery screens: Login/Register (documents), Dashboard (online toggle, offers), AssignmentDetail (accept/reject, OSM pickup/drop markers and route, `geo:` handoff, foreground-only GPS sharing with runtime permission/denial fallback, pickup OTP, delivery OTP proof, failure), History/Earnings, Support, safety info, guide.

Design: original warm orange/cream palette, clean cards, readable text, responsive layouts, Hindi/English strings where practical, low-end device friendly. Permissions are minimal: `INTERNET` plus `ACCESS_COARSE_LOCATION`/`ACCESS_FINE_LOCATION` requested at runtime only for map-assisted addresses and active-delivery sharing. Approximate-only grants are accepted and labelled; denial always leaves manual address/navigation paths usable. Camera/storage are requested only if uploads are added. Handle slow networks, empty/loading/error states. Keep APK small.

## 9. Security & privacy

- bcrypt password hashing; JWT (PyJWT) access 15 min + rotating refresh 30 days stored hashed; rate limiting and lockout.
- Role/permission checks backend-side on every protected endpoint; restaurant-scoped data isolation.
- SQLAlchemy ORM (no string SQL), input validation via Pydantic, upload validation (extension + MIME + size), no secrets in source (`.env` for prod).
- HTTPS required in production (document reverse proxy). Dev cleartext only for emulator/localhost.
- Audit logs for admin actions, especially message access and refunds.
- Private chat visible only to order participants; admin access requires `messages.read` + reason + audit entry.
- Deliveries share a real current position only while assigned, online, accurate enough and the delivery screen is foregrounded. The backend validates ownership/state, throttles updates, marks stale positions, and deletes the single current row on terminal transitions. No history, background service or public coordinate endpoint exists. Admin live map requires `delivery.live_view`.
- Account deletion workflow, privacy policy/terms pages in admin-configurable content.
- Funny error messages configurable; raw errors never returned to clients.

## 10. Testing

- pytest: auth, RBAC denial, order state machine, idempotency, pricing, coupon, restaurant closed rejection, admin approval, assignment, delivery OTP, restricted message access.
- Integration script: start server, seed, exercise flows via HTTP, build APKs, report results.
