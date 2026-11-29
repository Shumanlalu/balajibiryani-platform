# Cloud deployment and migration guide

## Current status (important)

This document describes a **ready-to-deploy configuration**. No cloud account, cloud CLI, or credentials were available in the build environment, so **no remote deployment was performed** and **no public URLs were created**. Nothing in this repository pretends otherwise.

To deploy, you need one of:

- A VPS (for example Hostinger VPS) with Docker and a domain you control, or
- A cloud account with permission to create a container host and DNS records.

Your local Windows machine is used only for development, building APKs, and deployment management. After deployment it can be switched off.

## What is actually available

| Component | Availability | Notes |
|---|---|---|
| Super Admin website | Served by the backend at `/admin` | Same API, secure cookies |
| Backend API + database | Docker container + SQLite volume | Single-server design |
| Customer web app | **Not implemented** | Customer interface is the Android app |
| Restaurant web interface | **Not implemented** | Restaurant interface is the Android app |
| Delivery web interface | **Not implemented** | Delivery interface is the Android app |
| File/image storage | Local volume inside the container | Backed up with the database volume |
| Push notifications | In-app polling only | No FCM/APNs dependency |

## One-command deployment (any Docker VPS)

1. Copy this project to the server (for example `/srv/balajibiryani`).
2. Create the environment file:

   ```bash
   cd /srv/balajibiryani/deploy
   cp .env.example .env
   nano .env
   ```

   Set `DOMAIN` to your real domain, set a strong `BALAJI_JWT_SECRET`, and keep `SEED_DEMO=0` for production.

3. Point your domain's DNS `A` record at the VPS IP. Wait for DNS to propagate.
4. Start the stack:

   ```bash
   docker compose up -d --build
   docker compose ps
   docker compose logs -f api
   ```

5. Verify:

   ```bash
   curl https://your-domain/health
   ```

   Then open `https://your-domain/admin`.

Caddy automatically obtains and renews HTTPS certificates via Let's Encrypt. Ports 80 and 443 must be open in the VPS firewall.

## Hostinger VPS migration (step by step)

1. Create a Hostinger VPS with Ubuntu 22.04+ and Docker installed.
2. Point the domain to the VPS IP in Hostinger's DNS panel.
3. Upload the project (excluding `.venv`, `artifacts`, `android/*/build`, `android/.gradle`):

   ```powershell
   scp -r S:\balajibiryani-platform\backend S:\balajibiryani-platform\deploy user@SERVER:/srv/balajibiryani/
   ```

4. On the server, follow the one-command deployment steps above.
5. Create real admin/owner accounts through the API or temporarily set `SEED_DEMO=1` on a **test** deployment only, then change every password.
6. For a separate test environment, use a second domain (for example `test.your-domain`) and a separate Docker project name:

   ```bash
   docker compose -p balaji-test up -d --build
   ```

   This keeps test data in a separate volume from production.

## Non-Docker alternative (systemd)

If your host does not allow Docker:

```ini
[Unit]
Description=Balaji Biryani API
After=network.target

[Service]
User=balaji
WorkingDirectory=/srv/balajibiryani/backend
EnvironmentFile=/srv/balajibiryani/deploy/.env
ExecStart=/srv/balajibiryani/.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
Restart=always

[Install]
WantedBy=multi-user.target
```

Put a reverse proxy with HTTPS (Caddy or Nginx + Let's Encrypt) in front of it. Do not expose port 8000 directly to the internet.

## Environment variables

All settings are environment variables; see `deploy/.env.example`. Important ones:

- `BALAJI_ENV=prod` — refuses to start with the development JWT secret.
- `BALAJI_JWT_SECRET` — long random value, never committed.
- `BALAJI_DATABASE_URL` — defaults to a SQLite file on the persistent volume.
- `BALAJI_UPLOAD_DIR` — persistent uploads directory.
- `BALAJI_CORS_ORIGINS` — your HTTPS domain(s).
- `SEED_DEMO=0` — no demo accounts in production.

## Backups and restore

Consistent online backup through the admin API:

```bash
curl -X POST https://your-domain/api/v1/admin/backups \
  -H "Authorization: Bearer <admin-token>"
```

Or use the **Backups** page in the web admin panel. Backups are written under the persistent `/data` volume.

Volume-level backup:

```bash
docker compose -p balajibiryani run --rm -v backup:/backup alpine \
  sh -c "cp -a /data/. /backup/"
docker compose -p balajibiryani run --rm -v backup:/backup -v $PWD:/host alpine \
  sh -c "tar czf /host/balaji-backup.tgz -C /backup ."
```

Restore by stopping the stack, replacing the volume contents, and starting again. Test restores on the **test** deployment before relying on them.

## Moving to another provider later

The stack uses standard Docker Compose, SQLite files, and environment variables. There is no provider-specific SDK or API. To migrate:

1. Create a full backup and download it.
2. Copy the project and `deploy/.env` to the new host.
3. Start the stack with the same `DOMAIN` value.
4. Restore the backup into the `app_data` volume.
5. Update DNS to the new IP and verify `/health` and `/admin`.

## Android apps and the cloud backend

Release APKs do **not** contain localhost or emulator addresses. On first launch, tap **Server URL** on the sign-in screen and enter the deployed HTTPS address, for example:

```
https://your-domain
```

The app appends `/api/v1` automatically. The URL is saved on the device, so testers only need to enter it once. Debug builds allow HTTP for local development; release builds allow HTTPS only.

## Verification checklist to run after deployment

- `curl https://your-domain/health` returns HTTP 200.
- `https://your-domain/docs` shows the API documentation.
- `https://your-domain/admin` loads the styled login page.
- Sign in as owner, open Orders and verify dashboard data.
- Install each APK, set the same server URL, and register/sign in.
- Place a customer order, approve it as admin, prepare it as restaurant, assign and deliver it as partner.
- Power off the local computer and repeat the checks from another network.
