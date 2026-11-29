# Deployment guide

## Current live deployment

The platform is deployed and verified. The Windows computer is a development/build machine only; production runs 24/7 on Vercel.

| Component | Live URL / resource | Details |
|---|---|---|
| Super Admin | <https://balajibiryani-platform.vercel.app/admin> | Same FastAPI app, secure HttpOnly cookies |
| Backend API | <https://balajibiryani-platform.vercel.app/api/v1> | Health: `/health`; Swagger: `/docs` |
| GitHub source | <https://github.com/Shumanlalu/balajibiryani-platform> | Public repository, production branch `main` |
| Vercel project | `balajibiryani-platform` | Git-connected; every push to `main` deploys automatically |
| Database | Neon `balajibiryani-db` | Connected as `DATABASE_URL` |
| Uploads/backups | Vercel Blob `balajibiryani-uploads` | Connected as `BLOB_STORE_ID` |
| Isolated QA project environment | <https://balajibiryani-platform-j9fkcci1y-shuman2.vercel.app> | Preview deployment with its own Neon DB and Blob store |

Production demo data is disabled (`SEED_DEMO` is not set to `1` in production). The isolated preview environment has `BALAJI_ENV=test` and `SEED_DEMO=1`; it is the only place seeded demo accounts exist.

## Production environment variables

All secrets are configured in the Vercel dashboard; none are committed or printed in logs.

| Variable | Purpose |
|---|---|
| `BALAJI_ENV=production` | Enables production safety checks |
| `BALAJI_JWT_SECRET` | Secret; long random signing key |
| `BALAJI_OWNER_USERNAME` | First-time owner bootstrap username |
| `BALAJI_OWNER_PASSWORD` | First-time owner bootstrap password; viewable in the Vercel dashboard as Config |
| `BALAJI_OWNER_NAME` | Owner display name |
| `BALAJI_BLOB_ACCESS=public` | Public Blob read access for images/audio only; backups are forced private |
| `BALAJI_CORS_ORIGINS` | Exact HTTPS origin for the production site |
| `DATABASE_URL` | Neon pooled Postgres connection |
| `BLOB_STORE_ID` | Vercel Blob store identifier |

The owner account is created once at startup from the environment variables by `backend/app/bootstrap.py`. No public registration path can create an owner, and demo seeding never runs in production. Rotating `BALAJI_OWNER_PASSWORD` in the environment updates the existing owner's hash on the next deployment; the change is tracked by a non-secret fingerprint setting.

## QA environment

The preview environment uses a separate Neon database (`balajibiryani-test-db`) and Blob store (`balajibiryani-test-uploads`) connected only to Preview. It is permanently seeded with demo accounts and is intended for disposable test orders.

Preview-only variables include `BALAJI_DATABASE_URL` pointed at the test Neon database, `BALAJI_ENV=test`, `SEED_DEMO=1`, a separate JWT secret, and a separate Blob store. Production and QA data cannot mix.

## Automatic deployment

1. Commit and push to `main`.
2. GitHub stores the source of truth.
3. Vercel builds the Python function from `api/index.py` using root `requirements.txt`.
4. The production alias is updated automatically to <https://balajibiryani-platform.vercel.app>.

Manual deployment is still available with `npx vercel@latest --prod --yes` from a linked development machine.

## Android apps

The signed release APKs are published on the GitHub Release page:

- <https://github.com/Shumanlalu/balajibiryani-platform/releases/tag/v1.0.0>

Install any APK, tap **Server URL** in the app, and enter the production URL. Release builds accept HTTPS only. The compiled default server URL is empty; there are no localhost or emulator addresses in the binaries.

The v1.0.0 production signing keystore is backed up in Vercel Secrets as `BALAJI_ANDROID_KEYSTORE_B64`, `BALAJI_ANDROID_KEYSTORE_PASSWORD`, and `BALAJI_ANDROID_KEY_ALIAS`. `android/local.properties` and `android/*.jks` are git-ignored.

## Backups and restore

Backups are created through the Super Admin **Backups** page or:

```http
POST /api/v1/admin/backups
Authorization: Bearer <owner-token>
```

On Vercel, backup files are written to Vercel Blob. Restore is available through the corresponding admin endpoint and should be tested in the QA environment before any production use.

Because production uses Postgres, a logical backup is used rather than copying a SQLite file. The same admin backup workflow applies to the self-hosted SQLite option.

## Provider-neutral self-hosting alternative

A Docker Compose + Caddy configuration is included in `deploy/` for users who prefer a VPS. It is not the active deployment.

1. Copy the project to `/srv/balajibiryani` on a VPS with Docker.
2. Copy `deploy/.env.example` to `deploy/.env`, set a strong `BALAJI_JWT_SECRET`, your domain, and keep `SEED_DEMO=0`.
3. Point DNS at the VPS and open ports 80/443.
4. Run `docker compose up -d --build` in `deploy/`.
5. Verify `https://<domain>/health` and `https://<domain>/admin`.

Use a second project name and separate volume for a self-hosted test stack, for example `docker compose -p balaji-test up -d --build`.

## Verification checklist (already completed for the live deployment)

- `/health`, `/api/v1/health`, `/docs`, and `/admin/login` return HTTP 200.
- Owner API login and cookie-only admin login succeed.
- All 28 admin navigation pages, static assets, and seven cookie-only admin API calls pass.
- Full order lifecycle passes on the isolated QA deployment: cart → quote → pending approval → kitchen → assignment → pickup OTP → delivered.
- Production contains no demo accounts.
- All three release APKs are signed and their HTTPS download links were downloaded and checksum-verified.
