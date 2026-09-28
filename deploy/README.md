# Deploy

## First boot
Backfill writes multi-resolution history directly into `readings`, floored to
past-aligned timestamps (hour/day boundaries). If the live tick scheduler is
already running while backfill is seeding, two things can go wrong: a tick
can land between backfill's emptiness-guard check and its first write
(backfill silently no-ops on a non-empty table), or a tick's timestamp can
collide with backfill's minute tier (benign since the tick's insert is
`ON CONFLICT DO NOTHING`, but still avoidable). So the simulator stays off
until the fleet and history are fully seeded:

1. `cp .env.example .env` and set a strong `POSTGRES_PASSWORD`. Also set
   `SIMULATOR_ENABLED=false` for this first boot — see the comment in
   `.env.example`.
2. `cd ../frontend && npm ci && npm run build`
3. `docker compose up -d --build`
4. `docker compose exec backend uv run --no-sync alembic upgrade head`
5. `docker compose exec backend uv run --no-sync python -m app.seed`  (prints TOTP provisioning URIs — scan into an authenticator, store safely). Set the demo users' login password by exporting `SEED_PASSWORD` before seeding, e.g. `docker compose exec -e SEED_PASSWORD=your-chosen-password backend uv run --no-sync python -m app.seed` (defaults to `Demo!2026` if unset — set it explicitly on the VPS).
6. `docker compose exec backend uv run --no-sync python -m app.simulator.build`  (persists the deterministic 200-branch fleet — idempotent, safe to re-run).
7. `docker compose exec backend uv run --no-sync python -m app.simulator.backfill`  (seeds multi-resolution history into `readings`, then refreshes the `readings_hourly`/`readings_daily` continuous aggregates over the full backfilled window — required so retention doesn't delete history the refresh policies' rolling windows never reach). **Note:** a full backfill is ~25M rows and takes several minutes — run it once. For a smoke test or local dev, shrink the windows via env overrides, e.g. `docker compose exec -e BACKFILL_DAILY_DAYS=7 -e BACKFILL_HOURLY_DAYS=2 -e BACKFILL_MINUTE_HOURS=1 backend uv run --no-sync python -m app.simulator.backfill`. The backfill is idempotent (a no-op once `readings` is non-empty), so windows can't be widened by re-running — start over with `docker compose down -v` if you need a bigger history.
8. (Optional) `docker compose exec backend uv run --no-sync python -m app.engine.seed_thresholds`  (inserts the PRD §9.2 default alert thresholds). Not required for a working demo: the backend's startup lifespan auto-seeds `threshold_configs` the first time it finds the table empty (safe to run unconditionally on every boot — never overwrites a tuned value once rows exist), so a fresh deploy has working thresholds as soon as the backend container comes up in step 3/4, no manual action needed. The command stays available for pre-seeding thresholds before the backend's first boot, or for re-verifying/re-running the seed on demand — idempotent either way; only inserts rows for parameters that don't already have a default.
9. Set `SIMULATOR_ENABLED=true` in `.env`, then `docker compose up -d backend` to restart it with the live tick scheduler enabled. The backend now runs a live tick every `TICK_SECONDS` (default 60s), writing one new reading per monitoring point on each tick.

**Time-warp demo cadence note (Plan 7 headline fix):** the trend forecaster's own job runs on `FORECAST_MINUTES` (backend default 2, see `.env.example` and `app/core/config.py`'s comment for the reasoning). This is intentionally short: a live ×2016 warp scenario's whole ramp lands in ~10 REAL minutes, and the forecaster only fits it organically (opens a "predicted N days out" trend finding) if the job fires a few times inside that window. The scheduled job (`_run_forecast_job` in `app/main.py`) is more than just `run_forecast` — it also chains alert sync, notify, dispatch, and LLM narration, and narration has a documented worst case of up to ~80s if the LLM provider is slow. That's not "negligible against a 2-minute cadence" on its own; what makes the short cadence safe is that the job is registered with `max_instances=1` and `coalesce=True`, so a slow run delays/coalesces the next tick instead of piling up or corrupting state — and the demo's default offline `TemplateNarrator` (no `OPENCODE_API_KEY`) means the live-warp demo path doesn't hit the slow-narration cost in practice anyway. Safe to leave at the default for any demo deployment.

## Thresholds
`PATCH /api/thresholds/{parameter}` (national-manager only) edits the
**default** row for a parameter — this is a **fleet-wide** change: every
piece of equipment that doesn't already have its own override
(`equipment_id IS NULL` fallback) picks up the new warning/critical value on
its very next tick, everywhere in the fleet at once. For a demo or a
one-off tuning need, prefer the scoped path instead:
`PUT /api/thresholds/{parameter}/equipment/{equipment_id}` — that only ever
affects the named equipment and leaves the fleet-wide default untouched.
The blast-radius warning is also on the PATCH route's own docstring
(`backend/app/api/thresholds.py`), so it surfaces in `/docs` (OpenAPI) too.

## Google sign-in (optional — Plan 11)

Google OAuth sign-in is an **opt-in** feature. Leave the three
`GOOGLE_OAUTH_*` vars in `.env` empty and the app behaves exactly as before:
the "התחבר עם Google" button is hidden and the OAuth endpoints refuse the
flow (local password+TOTP login is unaffected). To enable it:

**One-time Google Cloud Console setup (done by the owner):**
1. In [Google Cloud Console](https://console.cloud.google.com/) create (or
   reuse) a project, then **APIs & Services → Credentials → Create
   credentials → OAuth client ID**, application type **Web application**.
2. Under **Authorized redirect URIs** add the exact tailnet HTTPS callback —
   it must match `GOOGLE_OAUTH_REDIRECT_URI` character-for-character:
   `https://<your-tailnet-host>/api/auth/google/callback` (for this VPS:
   `https://nix.tailee691f.ts.net/api/auth/google/callback`). Google requires
   HTTPS; the tailnet origin is served over HTTPS by Caddy/`tailscale serve`,
   so this works even though the app is not public.
3. Configure the **OAuth consent screen** (External or Internal as
   appropriate); no sensitive/restricted scopes are needed — the flow uses
   only `openid email profile`.
4. Copy the generated **client ID** and **client secret** into `deploy/.env`:
   ```
   GOOGLE_OAUTH_CLIENT_ID=<client-id>.apps.googleusercontent.com
   GOOGLE_OAUTH_CLIENT_SECRET=<client-secret>
   GOOGLE_OAUTH_REDIRECT_URI=https://nix.tailee691f.ts.net/api/auth/google/callback
   ```
5. Recreate the backend so it picks up the new env:
   `docker compose up -d --force-recreate --no-deps backend`.

**Authorize the emails that may sign in.** Google authenticates identity; the
**approved-email allowlist authorizes** it — a verified Google email not on
the active allowlist is rejected. A national manager adds/removes approved
emails (each with a role, and a region for regional managers and technicians) in-app at
**`/admin/allowlist`** ("ניהול הרשאות" in the header, national-only). For a
first bootstrap before any Google user exists, sign in with a seeded local
national-manager account and add the emails there. Role and region come
**only** from the allowlist entry, never from the Google profile, and are
re-synced from it on every login (revoking then re-adding an email at a lower
role downgrades that user on their next sign-in).

## Self-service sign-up (optional — Plan 12)

Lets an allowlisted person onboard themselves with a **local** account (their
own password + their own TOTP) so the admin never provisions credentials or
manages 2FA tokens — the admin curates only the allowlist. It's opt-in: leave
`SMTP_HOST` blank and the flow is disabled (the "הרשמה" button is hidden, the
`/api/auth/signup/*` endpoints refuse); local + Google login are unaffected.

To enable it you only need **SMTP send** (the app never receives mail):
1. Pick an SMTP relay — a Gmail/Google-Workspace account (create an **app
   password**, host `smtp.gmail.com`, port `587`) or **the bank's own SMTP
   server**. Set in `deploy/.env`:
   ```
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USERNAME=<smtp user>
   SMTP_PASSWORD=<app password / relay secret>
   SMTP_FROM=no-reply@your-domain
   SMTP_STARTTLS=true
   ```
   For good deliverability, the `SMTP_FROM` domain should publish SPF/DKIM.
2. Recreate the backend: `docker compose up -d --force-recreate --no-deps backend`.

An invited person then: enters their email → receives a code → sets a password
and scans/enters the TOTP secret into an authenticator → done. Role and region
come only from their allowlist entry. An email that self-registers locally and
one that signs in with Google resolve to a **single** account (no duplicates).
**Note:** enabling this feature's *code* only requires the redeploy's DB
migration (`alembic upgrade head` — adds the signup tables); the SMTP env is
what turns the flow on.

## Ops dashboard (Grafana)

An **internal, team-only** dashboard for ingestion/job health — reads
TimescaleDB directly via Grafana's built-in Postgres data source (pre-wired
by `deploy/grafana/provisioning/`, `timescaledb` toggle on). It does **not**
touch or replace the client-facing React PWA. Reverse-proxied under
`/grafana/` by Caddy (`handle_path`, which strips the prefix before
proxying — Grafana itself runs as if mounted at root, so
`GF_SERVER_SERVE_FROM_SUB_PATH` stays unset).

1. Set `GRAFANA_ADMIN_PASSWORD` in `.env` (required, no default). On the VPS
   also set `GRAFANA_ROOT_URL` to the real tailnet URL (see `.env.example`)
   so login redirects and generated links resolve correctly.
2. `docker compose up -d grafana` (or just `docker compose up -d`, it's in
   the default set now) — no migration, no app changes.
3. Sign in at `https://<host>/grafana/` with `admin` / `GRAFANA_ADMIN_PASSWORD`.
   The TimescaleDB data source is already there; build panels interactively
   against the live schema — no starter dashboards are shipped, since
   hand-authoring them blind (without the real table shapes in front of you)
   would just be guessing.

**Exposure note:** if `tailscale funnel` is on (see "VPS notes" below),
`/grafana/` is internet-reachable too, gated only by Grafana's own login, the
same posture as the product app. No anonymous access is enabled. As of
2026-09-28 Funnel appears to be **off** (see below).

Full rationale (constrained vs. unconstrained pick, migration cost, why not a
custom dashboard): the `grafana-vs-custom-ops-dashboard` kb note on the
`kb-bootstrap` branch (not yet merged to `main` as of this PR).

## Public demo instance

A separate, public, synthetic-data instance (`PUBLIC_DEMO=true`) with its
own compose project, runbook and hosting recommendation:
[`public-demo/README.md`](public-demo/README.md). This file's stack leaves
`PUBLIC_DEMO` unset, so it is unaffected.

## Reset demo state
Later plans add a snapshot-based reset; for now: `docker compose down -v && ` first-boot steps again.

The demo panel's scoped reset (`POST /api/demo/reset`, Plan 7) can, in a
rare tick-vs-reset race (the live simulator tick and the reset's windowed
delete/restore landing in the same instant), leave one stray elevated
reading or open finding behind — it self-heals on the next tick/hysteresis
cycle within the normal cadence, it does not persist. If a reset is
immediately followed by a screenshot or a scripted assertion, expect that
one lingering item is possible; a re-check a tick later (or simply
re-running the reset) clears it.

## VPS notes
- **Firewall (as of 2026-08-19): UFW is inactive.** SSH (22) and the host's
  unrelated public nginx (80) are reachable from the open internet — the
  "UFW allows 80/443 only on tailscale0" hardening this section used to
  describe (Plan 9) was never actually applied on the live box, only
  documented as a plan. Treat that as an open follow-up, not done state.
- Nightly backups: Plan 9.
- Production access is `https://nix.tailee691f.ts.net`, served via
  `tailscale serve` (Caddy stays bound to `127.0.0.1:8080` — never
  `0.0.0.0`; see the `docker-compose.yml` comment). It carries a real
  Let's Encrypt-backed cert for the `*.ts.net` name, not self-signed.
  **Funnel state (checked 2026-09-28): appears OFF.** Public DNS
  (Cloudflare DoH) returns NXDOMAIN for `nix.tailee691f.ts.net`, and a
  Funnel-enabled `*.ts.net` name resolves publicly. This was checked from
  outside only; `tailscale funnel status` on the VPS is authoritative. An
  earlier version of this file said Funnel was enabled:
  **Public internet access is additionally enabled via `tailscale funnel`**
  (same URL, same cert) — `tailscale funnel status` on the VPS shows
  current state; `tailscale funnel reset` / `--https=443 off` disables it.
  `ENV=prod` sets the session cookie `Secure`, so plain-http logins only
  work on `http://localhost` for dev.

## CI/CD
Pushes to `main` that pass the `backend`/`frontend`/`audit`/`docker` CI jobs
trigger the `deploy` job in `.github/workflows/ci.yml`: it ships a
`git archive` snapshot of the pushed commit to the VPS (code-only — `.env`,
the compose override, and `pgdata` are untouched, same as the manual command
this mirrors), rebuilds the frontend and the `backend`/`caddy` images, runs
`alembic upgrade head`, then curls `/healthz` to confirm the deploy landed.
Requires repo secrets `VPS_SSH_KEY` (a dedicated deploy-only key, not any
admin's personal key), `VPS_SSH_KNOWN_HOSTS`, and `VPS_HOST`. A DB
re-provision (new fleet/backfill) is never automated — that still follows
the "First boot" runbook above by hand.
