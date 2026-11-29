# Balaji Biryani Android apps

One Gradle project with four modules:

| Module | What it is | Application id (release / debug) |
| --- | --- | --- |
| `core` | Shared Android library (API client, session, UI, guide, notifications, image cache) | library, no APK |
| `customer` | Customer ordering app | `com.balajibiryani.customer` / `com.balajibiryani.customer.debug` |
| `restaurant` | Restaurant kitchen console | `com.balajibiryani.restaurant` / `com.balajibiryani.restaurant.debug` |
| `delivery` | Delivery partner app | `com.balajibiryani.delivery` / `com.balajibiryani.delivery.debug` |

App logic is plain Java 17 + Android framework + `org.json` + `HttpURLConnection`. The only added dependency is the open-source MapLibre Android SDK (BSD) for map rendering with OpenStreetMap raster tiles; there are no paid SDKs, Google Play services, custom TrustManagers or background services. `android.useAndroidX=true` is set only because MapLibre pulls AndroidX transitively.

## Build

Gradle 8.9 binary used during development:

```powershell
$GRADLE = 'C:\Users\shuma\.gradle\wrapper\dists\gradle-8.9-bin\90cnw93cvbtalezasaz0blq0a\gradle-8.9\bin\gradle.bat'
& $GRADLE -p 'S:\balajibiryani-platform\android' assembleDebug --console=plain --no-daemon
& $GRADLE -p 'S:\balajibiryani-platform\android' assembleRelease --console=plain --no-daemon
```

Single module, e.g. `& $GRADLE -p 'S:\balajibiryani-platform\android' :customer:assembleDebug --console=plain --no-daemon`.

`local.properties` contains the SDK path and the development-only release signing keystore (`balajibiryani-release.jks`). Replace the keystore and passwords before any real distribution.

## Base URL configuration

Each app defines `api_base_url` in `src/main/res/values/strings.xml`:

- Android emulator: `http://10.0.2.2:8000/api/v1` (default)
- Physical device on the same Wi-Fi: `http://<your-computer-LAN-IP>:8000/api/v1`; start the backend with host `0.0.0.0`.
- Production: an `https://.../api/v1` URL behind a reverse proxy.

The apps allow cleartext HTTP (`usesCleartextTraffic="true"`) so the emulator default works. Remove that flag for production HTTPS builds. `ApiClient` appends `/api/v1` if the configured value is only a host, so all API paths in code are relative (`/auth/login`, `/orders`, ...).

All business rules, prices, status transitions and authorisation come from the backend. The apps keep only tokens, display preferences and the support-config cache in `SharedPreferences`.

## APK locations

After a successful build:

```text
customer\build\outputs\apk\debug\customer-debug.apk
restaurant\build\outputs\apk\debug\restaurant-debug.apk
delivery\build\outputs\apk\debug\delivery-debug.apk

customer\build\outputs\apk\release\customer-release.apk
restaurant\build\outputs\apk\release\restaurant-release.apk
delivery\build\outputs\apk\release\delivery-release.apk
```

## What is implemented

- `core`: bearer auth with one 401 refresh, JSON success/error envelopes, idempotency header support, timeouts, TLS defaults, friendly error dialog with Retry (only for safe operations) + Help using `/support/config`, 4-step onboarding guide shown once per account with replay, in-app notification polling, small memory/disk image cache, reusable list/form/detail screens, loading/empty/error states.
- `customer`: login/register/recovery/MFA, banners/categories/search/restaurants, item customisation and cart editing, server-side quote with transparent price breakdown, coupon validation, map-assisted address CRUD (current location, OSM search/reverse, tap-to-move pin, full manual entry), COD/MANUAL payment, idempotent order placement, orders/events with a scoped live tracking map, partner marker/route/distance/ETA/stale state, delivery chat, reorder, review, issue report, cancel, support tickets with replies, profile/preferences/delete request, Hindi/English labels, notifications, guide replay. Google Sign-in is a `PENDING` label only. No wallet.
- `restaurant`: login/register, verification document metadata, approval-gated dashboard, open/paused/busy toggles, incoming orders, accept/prepare/ready, a scoped delivery tracking map with rider marker, pickup/drop points, route/distance/ETA and stale state, categories/items CRUD including availability and customisation options, hours/holidays, reports/payouts/staff/verifications, support, guide. The kitchen's confirmed pickup pin is saved through `PATCH /restaurant/mine`; all operational calls use the backend's scoped routes.
- `delivery`: login/register, verification document metadata, approval-gated dashboard, online/offline toggle, offered/accepted assignments, accept/reject, pickup/drop navigation on an OSM map plus `geo:` handoff, foreground-only GPS sharing while active, pickup confirmation, delivery OTP proof, failed-attempt flow, history/earnings/issues, support, safety info, guide.

## Known gaps / limitations

These are deliberate or depend on backend endpoints that are not in `SPEC.md`:

1. **Verification uploads** send document type/path metadata as JSON (`document_path` is a URL or an already-uploaded path). No camera/storage permission or multipart uploader is included. The SPEC explicitly allows "JSON with uploaded paths".
2. **Customization groups/options** are saved with `PATCH /restaurant/mine/items/{id}` using `customization_groups` because the SPEC does not define separate customisation endpoints. If the backend ignores that field, options will not persist; the UI does not pretend otherwise.
3. **Change password** posts `{old_password,new_password}` to `PATCH /users/me`. This endpoint is not in the SPEC; if the backend does not support it, a friendly error is shown and support remains available.
4. **Delivery detail** has no documented `GET /delivery/assignments/{id}` endpoint. The app uses the assignment JSON from the list plus a best-effort `/orders/{id}` read, and derives the delivery id from the assignment/accept response. If the id is missing, delivery actions show a friendly message instead of guessing.
5. **Reorder** adds current catalogue items by id and quantity; original option snapshots are not reused because they are names/prices rather than current option ids.
6. **Location** is shared only by the delivery app, only while an accepted assignment screen is foregrounded, permission is granted, the device is online and the fix is accurate enough (default backend limit 200 m). Approximate-only permission is accepted but labelled as approximate; denial falls back to manual navigation and confirmation. There is no background location service, no location history and no fake movement. Customer/restaurant/admin surfaces read scoped current-position snapshots only.
7. **System notifications** on Android 13+ need the user to grant notification permission. To keep the requested `INTERNET`-only permission set, the app does not declare `POST_NOTIFICATIONS`; when system notifications are unavailable it falls back to an in-app toast while an activity is open.
8. The interactive guide highlights the main controls on each app's dashboard/home screen, not every control on every screen.
9. No physical device/emulator is attached here, so on-device permission, GPS fix and map-touch UX were not verified. Automated backend/API tests and signed APK builds are run locally; `geo:` handoff depends on an installed maps app.
