# Deploy

## First boot
1. `cp .env.example .env` and set a strong `POSTGRES_PASSWORD`.
2. `cd ../frontend && npm ci && npm run build`
3. `docker compose up -d --build`
4. `docker compose exec backend uv run --no-sync alembic upgrade head`
5. `docker compose exec backend uv run --no-sync python -m app.seed`  (prints TOTP provisioning URIs — scan into an authenticator, store safely)

## Reset demo state
Later plans add a snapshot-based reset; for now: `docker compose down -v && ` first-boot steps again.

## VPS notes
- Tailscale must be up first; UFW allows 80/443 **only on tailscale0** and drops all else (hardening: Plan 9).
- Nightly backups: Plan 9.
