# Public demo instance

VISION Phase 0 item 3: a public link to send after a sales meeting. It runs
on synthetic data, has one-click sign-in, and has no link to anything real.
It is separate from the internal tailnet instance (`../`) and from the
future pilot instance.

## What `PUBLIC_DEMO=true` does (backend `app/api/public_demo.py`)

- **Visitors land signed in.** With no session, the frontend calls
  `POST /api/public-demo/login` and is signed in as `PUBLIC_DEMO_USERNAME`
  (default `galit.exec`). If a visitor logs out, the login page shows a
  "כניסה להדגמה" button. The account must be an **EXECUTIVE**: that role
  sees the whole fleet and has no write route in the API, so a visitor
  cannot trigger scenarios, acknowledge alerts, edit thresholds or touch
  work orders. If the setting points at any other role, the backend refuses
  with 503.
- **Account admin and identity flows are off.** For everyone, including a
  signed-in manager, these paths return 404: `/api/allowlist`, `/api/audit`,
  `/api/auth/signup/*`, `/api/auth/password-reset/*` and `/api/auth/google/*`.
- **The demo state re-seeds itself.** Every `PUBLIC_DEMO_RESEED_HOURS`
  (default 6), a job runs reset → autopopulate → variance, so the fleet
  always shows fresh storylines and never drifts to all-healthy.
- **Password + TOTP login still works.** Lior can sign in as the seeded
  national manager (`arik`) and drive scenarios live from the demo panel.
  Visitors never need it.

Without the flag, none of this is active and the tailnet deploy is unchanged.

## Where to host it (recommended: a separate small host + Caddy automatic TLS)

| Option | For | Against |
|---|---|---|
| **Separate small VPS, Caddy auto-TLS on a real subdomain** (recommended) | Nothing is shared with the internal or pilot box: no host, no tailnet, no CI deploy key. A clean branded URL. Caddy handles the certificate with no extra step. | About $5/month. Needs one DNS record. |
| Same VPS, second compose project | No new host. The `pulse-demo` project name already keeps volumes and network separate. | Host port 80 is held by an unrelated nginx, so Caddy can't bind it without reworking that. A public app then shares a host with what becomes the pilot box, which works against "separate from the pilot instance". |
| Tailscale Funnel (a second tailnet node as a sidecar) | No DNS and no open ports. | A `*.ts.net` URL. The public container sits inside the same tailnet as the internal box, which is exactly the "link to something real" the roadmap rules out. |

`docker-compose.yml` here assumes the recommended option, with ports 80 and
443 free on the host.

## Go live (on the demo host)

1. Point a DNS **A record** for the chosen subdomain at the host's public IP.
2. Install Docker, Node 22 and git, then clone the repo.
3. `cd deploy/public-demo && cp .env.example .env`, then set `DEMO_DOMAIN`,
   `POSTGRES_PASSWORD` and `SEED_PASSWORD`, and keep `SIMULATOR_ENABLED=false`.
4. `(cd ../../frontend && npm ci && npm run build)`
5. `docker compose up -d --build`
6. Seed. This is the same sequence as `../README.md` "First boot":
   ```
   docker compose exec backend uv run --no-sync alembic upgrade head
   docker compose exec -e SEED_PASSWORD="$(grep ^SEED_PASSWORD .env | cut -d= -f2-)" backend uv run --no-sync python -m app.seed
   docker compose exec backend uv run --no-sync python -m app.simulator.build
   docker compose exec backend uv run --no-sync python -m app.simulator.backfill
   ```
   A full backfill is about 25M rows. On a small host, shrink it with
   `-e BACKFILL_DAILY_DAYS=90 -e BACKFILL_HOURLY_DAYS=14 -e BACKFILL_MINUTE_HOURS=6`.
7. Set `SIMULATOR_ENABLED=true` in `.env`, then run
   `docker compose up -d backend`. Startup auto-populates the scenarios.
8. Check: `curl -s https://$DEMO_DOMAIN/api/public-demo` should return
   `{"enabled":true}`. Open the URL in a private window: it should land on
   the situation view as "גלית — הנהלה".

Updating is manual: `git pull`, rebuild the frontend, then
`docker compose up -d --build backend caddy`. CI does not deploy this host.
