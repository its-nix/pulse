# Deploy

## First boot
1. `cp .env.example .env` and set a strong `POSTGRES_PASSWORD`.
2. `cd ../frontend && npm ci && npm run build`
3. `docker compose up -d --build`
4. `docker compose exec backend uv run --no-sync alembic upgrade head`
5. `docker compose exec backend uv run --no-sync python -m app.seed`  (prints TOTP provisioning URIs — scan into an authenticator, store safely). Set the demo users' login password by exporting `SEED_PASSWORD` before seeding, e.g. `docker compose exec -e SEED_PASSWORD=your-chosen-password backend uv run --no-sync python -m app.seed` (defaults to `Demo!2026` if unset — set it explicitly on the VPS).

## Reset demo state
Later plans add a snapshot-based reset; for now: `docker compose down -v && ` first-boot steps again.

## VPS notes
- Tailscale must be up first; UFW allows 80/443 **only on tailscale0** and drops all else (hardening: Plan 9).
- Nightly backups: Plan 9.
- Production access is `https://<host>` (self-signed via Caddy's internal CA until Plan 9 provisions a proper cert — browsers will warn once). `ENV=prod` sets the session cookie `Secure`, so plain-http logins only work on `http://localhost` for dev.
