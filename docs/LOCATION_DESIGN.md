# Location and live-mapping design (implemented 2026-11-29)

This document records the contract shared by the four interfaces. The backend,
Android apps and admin web UI use the same field names, statuses and rules.

## 1. Technology (zero paid services)

| Concern | Choice | Notes |
|---|---|---|
| Map data | OpenStreetMap | ODbL; attribution is mandatory |
| Rendering (Android) | MapLibre Android SDK (open source) | Wrapped behind `MapController` so another provider can be added |
| Rendering (web admin) | MapLibre GL JS vendored under `/admin-static` | No CDN runtime dependency |
| Android location | android.location.LocationManager (GPS + network) | Foreground only; no background service |
| Geocoding | Nominatim (OSM), via backend proxy | `BALAJI_GEOCODER_URL` may point to a self-hosted instance |
| Routing | OSRM, via backend proxy | `BALAJI_ROUTER_URL` may point to a self-hosted instance |
| Navigation | external `geo:` intent | User chooses any installed navigation app |

Public Nominatim/OSRM demo servers have usage policies. The backend proxy
enforces a global <=1 request/second budget for geocoding, caches responses,
identifies the app in `User-Agent`, and degrades honestly when unavailable.
For production volume, point the two environment variables at self-hosted
instances; **no paid service is activated or assumed**.

## 2. Schema (additive only, no rewrites/deletes)

`addresses` gains: `full_name`, `house`, `street`, `area`, `district`, `state`,
`contact`, `latitude`, `longitude`, `accuracy_m`, `location_source`,
`formatted_address`. Existing `line1`, `line2`, `landmark`, `city`, `pincode`,
`instructions`, `label`, `is_default` are unchanged.

`restaurants` gains `latitude`, `longitude`, `geo_accuracy_m`, `geo_updated_at`.
The confirmed kitchen pin is set by the restaurant through `PATCH
/restaurant/mine` (or at registration); it is never inferred from a city name.
`snapshot_trip_coordinates()` freezes this pickup point and the customer's
confirmed drop point onto the delivery when the partner accepts.

`deliveries` gains `pickup_latitude`, `pickup_longitude`, `drop_latitude`,
`drop_longitude` (snapshot at assignment time), `route_distance_m`,
`route_duration_s`, `route_source`, `route_fetched_at`.

New `delivery_locations`: **one current row per order** (`order_id` unique),
with `partner_id`, `latitude`, `longitude`, `accuracy_m`, `source`,
`recorded_at`, `updated_at`, `sequence`. No location history is retained.

New `geocode_cache`: `kind`, `cache_key` (unique), `payload_json`,
`created_at`, `expires_at`. Cached geocode/route responses only.

`SCHEMA_VERSION` becomes 3. All changes go through `COLUMN_ADDITIONS` and
`Base.metadata.create_all()`, so existing SQLite/Postgres data is preserved.

## 3. Backend endpoints (all under `/api/v1`)

### Address book (customer, approved)
- `GET/POST/PATCH/DELETE /addresses` — extended fields accepted; coordinates
  validated as WGS84 (`-90..90`, `-180..180`).

### Free geo proxy (authenticated, rate-limited)
- `GET /geo/reverse?latitude=&longitude=&zoom=` → nearest OSM result or
  `{found:false}`; never invented text.
- `GET /geo/search?q=&latitude=&longitude=&limit=` → OSM results biased to the
  supplied view centre and sorted by distance to it, but never limited to a
  hardcoded city or state; any India-wide/Odisha result may be selected.
- `GET /geo/route?from_lat=&from_lng=&to_lat=&to_lng=` →
  `{available, distance_m, duration_s, geometry, source}`. On router failure
  `available=false`, `distance_m` is a clearly labelled straight-line value,
  `duration_s=null`, `geometry=null`; clients must not draw a fake route.

### Restaurant pickup point (restaurant admin only)
- `PATCH /restaurant/mine` accepts `latitude`, `longitude` and optional
  `geo_accuracy_m`, with WGS84 range checks; it stores `geo_updated_at` from the
  server clock. The Android restaurant order screen shows this configured pin;
  if it has not been configured, tracking honestly reports no pickup point.

### Live tracking
- `POST /delivery/assignments/{assignment_id}/location` — partner only, online,
  approved, assignment belongs to them and is active. Body: `latitude`,
  `longitude`, `accuracy_m?`, `source?`, `recorded_at?`. Enforces minimum
  interval from `location.update_min_seconds`, max accuracy, fresh client time.
- `GET /orders/{order_id}/tracking` — order owner only (customer router).
- `GET /delivery/assignments/{assignment_id}/tracking` — assigned partner only.
- `GET /restaurant/orders/{order_id}/tracking` — restaurant scope only.
- `GET /admin/live-deliveries` — permission `delivery.live_view` only.

Every tracking response includes: `order_id`, `order_public_id`, `status`,
`pickup`, `drop`, `partner` (id/name only), `location` (coordinates + accuracy +
`recorded_at` + `age_seconds` + `is_stale`), `route` (same shape as geo route),
`server_time`. ETag + `Cache-Control: no-store` support on all GETs.

`is_stale` becomes true after `location.stale_after_seconds` (default 120s) or
when no current row exists. Clients must display "Location unavailable / stale"
instead of presenting an old position as live.

Tracking is stopped centrally in `transition_order()` whenever an order reaches
`DELIVERED`, `CANCELLED`, `REJECTED` or `FAILED_DELIVERY`: the current location
row is deleted and further updates are rejected with 409.

## 4. Android behaviour

- Runtime permission is requested from an in-app explanation dialog before any
  GPS access. Android 12 approximate-only grants are accepted; network-derived
  fixes are labelled approximate on device and backend flags `accuracy_m > 100`.
- Denial, GPS off, weak signal, no internet, geocode miss, route failure and
  backend failure each show an explicit message and leave manual entry/route
  fallback available. No fake coordinates, addresses, routes or movement.
- Customer address editor supports all required fields, Home/Work/Other label,
  current location, OSM search/reverse, a tap-to-adjust marker (MapLibre
  11.11.0 has no built-in draggable marker), edit/delete/default and full manual
  entry. A confirmed pin's exact coordinates are sent unchanged.
- Delivery app starts location uploads only while online **and** on an active
  assignment; improves accuracy guard (default max 200 m), stops on terminal
  status, offline state, permission loss or when the screen is backgrounded.
- Restaurant and customer tracking views poll scoped endpoints; admin web polls
  the live-ops endpoint. Polling is the real-time mechanism supported by the
  current single-function deployment (WebSockets are not viable on Vercel).

## 5. Privacy

Coordinates are only returned by the scoped endpoints above. No public API
returns them. Only the current position is stored; terminal transitions delete
it. `delivery.live_view` is a dedicated permission for the admin map.

## 6. Verification

- `backend/tests/test_location.py` covers address validation, restaurant pickup
  pin configuration, honest geocode/route degradation, scoped RBAC, ETag/304,
  stale detection, terminal deletion and the additive migration.
- `scripts/location_acceptance.py` runs the explicit A–L HTTP acceptance matrix
  against a seeded local server (see its docstring for usage). It creates only
  test rows and deletes only its own temporary address/location rows.
- `scripts/test.ps1`, `scripts/smoke_test.py`, `scripts/admin_check.py` and
  `scripts/verification_e2e.py` remain the full regression suite.
- On-device permission/GPS/map-touch UX still requires a physical Android
  device; no device or emulator is attached in this environment.
