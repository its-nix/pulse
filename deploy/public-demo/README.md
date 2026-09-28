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

## Branding

The public instance shows no client or partner branding. `docker-compose.yml`
sets these backend settings, which the frontend reads from `GET /api/branding`
at startup (same build as the private instance, so it's a settings change):

| Setting | Public demo | Default (private instance) |
|---|---|---|
| `BRAND_PRODUCT_NAME` | `Pulse` | `בניין חכם` |
| `BRAND_ORG_NAME` | `בנק לדוגמה` | `בנק הפועלים` |
| `BRAND_PARTNER_LOGO` | `false` (no A.Unite logo) | `true` |
| `BRAND_DATA_NOTICE` | `כל הנתונים בהדגמה זו מדומים` (one line above the header and on the login screen) | empty (no line) |

They drive the header, the login screen and the page title. The static
`index.html` title is just `בניין חכם`, so link previews never carry a bank
name. The Nix favicon stays: it is our own mark, not a third party's.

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
   `{"enabled":true}`, and `curl -s https://$DEMO_DOMAIN/api/branding`
   should show `"product_name":"Pulse"`. Open the URL in a private window: it
   should land on the situation view as "גלית — הנהלה", with "Pulse" and
   "בנק לדוגמה" in the header, no A.Unite logo, and the line
   "כל הנתונים בהדגמה זו מדומים" above it.
9. Set up the replay branch (next section).

Updating is manual: `git pull`, rebuild the frontend, then
`docker compose up -d --build backend caddy` (add `replay` once the replay
branch is set up). CI does not deploy this host.

## Replay branch

One branch on the public instance is fed through the real ingestion path
(`POST /api/ingest/v1/readings` with a `replay` token), not by the simulator.
A prospect can open it and see readings arrive the way a pilot gateway's
would. Its name says it is replayed physics data:
**סניף שידור חוזר — נתוני פיזיקה סינתטיים**.

The data is `synth` physics (`synth/synth/replay.py`): one compressor's
vibration and the panel's three phase currents, on a 14-day bearing-wear
storyline (instance `compressor-00050`, seed 50, the same one the backend
end-to-end test replays). Vibration climbs from about 2.2 to about 5 mm/s,
so a trend finding opens partway through and a warning near the end.

**How it stays alive.** The `replay` service in `docker-compose.yml` (under
the `replay` profile) runs `synth.replay --speed realtime --start now-24h`
in a loop, with `restart: always`. Each run first sends the last 24 hours at
once, then one set of readings a minute. After 14 days the run ends and the
loop starts a new storyline. If the container restarts (a reboot or a
deploy), the new run re-sends the last 24 hours. Those readings already
exist, so the server counts them as duplicates and keeps the originals. Any
gap up to 24 hours is filled, and the storyline starts again from healthy.
Nothing else is needed: no cron job, and no change to the reseed job.

**Provenance (ingestion spec §5).** The branch's points have `source=replay`,
so the simulator tick and backfill never write them, and demo reset never
deletes their readings. Autopopulate and the variance seeder skip any branch
with a replay point, so no scenario or synthetic finding is placed there.
The 6-hourly reseed still clears *findings* fleet-wide, including this
branch's. The real engine re-derives them from the readings (rules within a
minute, the trend at the next forecast run). `INGEST_ALLOWED_SOURCES` is
fixed to `replay` here, so a `device` token or point cannot be created on
this host.

**One-time setup**, after step 8 (the backend must be up with migrations
applied). Run from `deploy/public-demo`:

```
cli() { docker compose exec -T backend uv run --no-sync python -m app.ingest.cli "$@"; }

# 1. An empty branch (no simulated equipment). The last line printed is its id.
cli add-branch --name "סניף שידור חוזר — נתוני פיזיקה סינתטיים" --region "מרכז"
B=<that id>

# 2. Its four ingest points. Mapping the phase currents also creates the
#    derived %-load points; 80 A is the panel rating those percentages use.
cli map-point --branch $B --key compressor-1/vibration_rms --parameter vibration_rms --source replay
cli map-point --branch $B --key panel-main/current_l1 --parameter panel_current_l1 --source replay --rated-current-a 80
cli map-point --branch $B --key panel-main/current_l2 --parameter panel_current_l2 --source replay
cli map-point --branch $B --key panel-main/current_l3 --parameter panel_current_l3 --source replay

# 3. A replay token. It is printed once, on the last line.
cli issue --branch $B --name synth-replay --source replay
```

Put the token and the profile in `.env`:

```
COMPOSE_PROFILES=replay
REPLAY_INGEST_TOKEN=pulse_ingest_...
```

Then run `docker compose up -d --build replay`. Check that it is working:

- `docker compose logs replay` shows the catch-up
  (`accepted=5000 … accepted=764`), then one `accepted=4` line a minute.
- `cli list` shows the token's `last_seen` within the last minute.
- The branch appears in the situation view (region מרכז) with fresh
  readings. The gateway-liveness job marks it online within 5 minutes.

To stop it, run `docker compose stop replay`. The branch and its history
stay. To switch it off for good, also revoke the token (`cli revoke --id <id>`)
and remove the two lines from `.env`.
