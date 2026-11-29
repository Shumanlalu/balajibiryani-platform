# Honest limitations and PENDING features (v1)

This file exists so nothing is overstated. Everything below is a deliberate scope decision or a dependency on infrastructure you must choose.

## PENDING / not implemented in v1

- **Google Sign-in** — explicitly marked PENDING in the customer app, as requested. Username/password + secure recovery works.
- **Wallet** — deliberately not implemented, as requested.
- **Automatic online card payments** — no payment gateway is integrated. COD and manual verification are supported. Adding a real gateway requires choosing a provider (usually paid) and is intentionally left as a configuration/integration decision.
- **Push notifications (FCM/APNs)** — not included because it can require a Google/Apple account and external services. Apps poll in-app notifications while active. Background push can be added later if you accept the external dependency.
- **Background GPS tracking** — not included. The delivery app sends a real device position only while its assignment screen is foregrounded, permission is granted, the network is online and the delivery is active. Terminal transitions delete the current row; no location history is retained.
- **Automated SMS OTP** — not included (would require a paid SMS provider). Delivery proof uses an in-app OTP shown to the customer and entered by the partner. Account recovery uses configured tokens/email, not paid SMS.
- **Automated email delivery** — the panel has SMTP settings, but you must configure your own provider. No paid email service is bundled or required.
- **Menu image upload from Android** — the restaurant app now uploads real camera/gallery photos through `POST /api/v1/restaurant/mine/uploads/images` and stores the returned server path in `image_url`. Images are compressed before upload. On Vercel, persistent storage requires configuring Blob; local-disk uploads are ephemeral there. Audio upload is available in the web panel.
- **Delivery assignment detail endpoint** — the delivery app reads its assignment list and then fetches `GET /orders/{id}` (authorized for the assigned partner) instead of a dedicated `/delivery/assignments/{id}` route.
- **Chat for admins** — deliberately restricted. Even the Owner needs an explicit permission grant, a stated reason, and every access is audited.
- **Paid/native Google maps SDKs** — not used. Android and the admin panel render OSM tiles with open-source MapLibre; geocoding/routing go through the backend's Nominatim/OSRM proxy. An external `geo:` intent remains available as a navigation fallback. MapLibre's BSD licensing and vendored web assets are documented in `docs/LOCATION_DESIGN.md`.
- **Multi-node horizontal scaling** — SQLite is single-server by design. For cluster deployment, migrate to PostgreSQL via SQLAlchemy and add migrations.

## Deliberate simplification

- **Scheduling of menu items** — the schema supports a schedule JSON field, but the restaurant app exposes the essential controls (hours, holidays, pause, busy mode, availability, stock). Per-item day-part scheduling is API-ready, not UI-complete.
- **Order contact disclosure** — customer/restaurant/rider phone numbers are not embedded in tracking or live-map payloads. Authorised participants open an audited, order-scoped contact endpoint and dial with `ACTION_DIAL`; there is no call permission, relay number or automatic call recording. Configure real `support.phone` before production use.
- **Advanced BI dashboards** — analytics covers operational metrics with lightweight CSS charts. No external analytics SDK.
- **Automated dispute adjudication** — reports and tickets are collected and managed by staff; decisions are human.
- **COD reconciliation automation** — records and statuses exist; settlement is reviewed by finance admins in the panel.
- **MFA for every account** — available for privileged roles; optional for ordinary users.

## Known infrastructure costs (optional)

Only if you choose them: hosting/VPS, domain, paid payment gateway, push provider, Google Play account, SMS provider, paid support desk. None are required to run the platform locally or to build APKs.

## Testing scope

- Automated pytest coverage targets critical backend flows.
- APKs are verified by successful signed builds and static inspection; no physical device is attached in this environment, so on-device smoke testing is a recommended manual step.
- Browser testing is done against the locally served admin panel; no external browser service is used.

## Security caveat

The bundled development keystore and seeded passwords are for local development only. See `docs/SECURITY.md` before any public deployment.
