# Runbook

## Start the platform

```powershell
cd S:\balajibiryani-platform
.\scripts\start.ps1
```

Options:
- `.\scripts\start.ps1 -BindHost 0.0.0.0` — listen on the LAN so a physical phone can connect.
- `.\scripts\start.ps1 -Port 8000` — change the port (update `api_base_url` in the apps if you do).

Stop with `Ctrl+C`.

## Re-seed demo data

```powershell
& 'S:\balajibiryani-platform\.venv\Scripts\python.exe' -m app.seed
```

Seeding is idempotent: it will not duplicate existing records.

## Run tests

```powershell
.\scripts\test.ps1
```

## Build Android APKs

```powershell
.\scripts\build-apks.ps1
```

Outputs: `artifacts/apk/*.apk`. Debug builds use a `.debug` application suffix so they can sit beside release builds.

## Install on a device

```powershell
adb install -r artifacts\apk\balajibiryani-customer-release.apk
adb install -r artifacts\apk\balajibiryani-restaurant-release.apk
adb install -r artifacts\apk\balajibiryani-delivery-release.apk
```

Emulator base URL: `http://10.0.2.2:8000/api/v1`.
Physical device: set `api_base_url` in each app's `res/values/strings.xml` to your computer's LAN IP and start the server with `-Host 0.0.0.0`.

## Backups

In the web admin panel: **Backups → Create backup**. Backups are stored in the `backups/` storage folder with private access (Vercel Blob in hosted environments, `backend/data/backups/` locally). Legacy files left under `backend/uploads/backups/` are no longer served by `/uploads` and can still be restored by their recorded path.

Manual backup from PowerShell:

```powershell
Copy-Item backend\data\balajibiryani.db backend\data\balajibiryani-manual-copy.db
```

Better: use the admin API (`POST /api/v1/admin/backups`) which uses SQLite's online backup API and is consistent while the server is running.

### Restore procedure

1. Stop the server.
2. Copy the chosen backup over `backend/data/balajibiryani.db` (keep the original as a safety copy).
3. Start the server and sign in again — tokens remain valid only for their original user records.

Or use **Backups → Restore** in the admin panel. It validates the backup, keeps the current `audit_logs` and `backups` rows, makes a `*-pre-restore-*.db` safety copy for SQLite, and writes a restore audit entry that survives the operation.

Verify backups by restoring into a temporary path and running `.\scripts\test.ps1` against that copy.

## Troubleshooting

**Apps show a friendly "digital chai break" error**
- Check that the server is running.
- Check `api_base_url` in `strings.xml`.
- For a physical device, verify firewall rules allow port 8000 and the server is bound to `0.0.0.0`.
- Look at the server console and `backend/data/balajibiryani.log` for the real technical detail (never shown to users).

**Admin login fails**
- Use `owner` / `Owner@12345` on a fresh seed. Other demo accounts are listed in `README.md`.
- If MFA is enrolled, enter the 6-digit authenticator code.
- After 5 failed attempts the account is temporarily locked; wait 15 minutes or ask another admin to unlock it via the API.

**Order stuck in PENDING_APPROVAL**
- This is expected until an authorized admin approves it in **Admin → Orders**.

**APK install blocked on phone**
- Enable "Install unknown apps" for the file manager/browser used to open the APK. This is a normal Android setting for development builds.

**Port already in use**
- Run with `-Port 8001` and update the apps' base URL.

## Production checklist

1. Replace the development keystore and keep its passwords outside source control.
2. Put the API behind a reverse proxy with HTTPS (e.g. Caddy/Nginx + Let's Encrypt).
3. Set strong `BALAJI_JWT_SECRET` (32+ characters) and admin credentials via environment variables.
4. Disable `auth.dev_recovery_tokens`.
5. Configure SMTP only if you want email notifications.
6. Restrict filesystem permissions on `backend/data/` (database, uploads, backups).
7. Set up scheduled backups and test a restore.
8. Review `docs/SECURITY.md` and `docs/LIMITATIONS.md`.
