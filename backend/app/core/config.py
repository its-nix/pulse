"""Application settings, loaded from environment / .env."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://pdm:pdm@localhost:5432/pdm"
    session_ttl_minutes: int = 480
    env: str = "dev"
    sim_seed: int = 20260709
    simulator_enabled: bool = True
    # Startup demo auto-populate (`app.demo.autopopulate.autopopulate_demo`):
    # a fresh fleet is healthy at rest, so every dashboard/feed renders empty
    # until a presenter manually triggers storylines. When True (the default),
    # a real deploy boot spreads ~10-15 demo scenarios across distinct
    # branches — including deliberate cross-branch trend clusters so the
    # AI-insights screen has cards — so the dashboards show live content by
    # default. Gated in `app.main.lifespan` behind `should_start_scheduler()`
    # as well, so it only fires on a real (non-test) boot; set False to boot
    # into a genuinely empty fleet. Idempotent: a restart on an
    # already-populated DB is a no-op (see the function's guard).
    demo_autopopulate: bool = True
    # Fleet health-variance seeder (`app.demo.variance.seed_fleet_variance`):
    # the auto-populate storylines open findings on only ~11 branches, leaving
    # the other ~189 at a flat, fake-looking 100%. When True (the default), a
    # real deploy boot seeds open findings of varying severity across a
    # deterministic slice of the OTHER branches (~60% green / 25% orange /
    # 15% red) so the traffic-light grid and region breakdown show realistic
    # spread. Gated in `app.main.lifespan` behind `should_start_scheduler()`
    # (so tests/CI never seed) as well as this flag. Additive & idempotent:
    # only branches with no open finding are seeded, so it composes with the
    # auto-populate set and a restart is a no-op; can also be run standalone
    # against a live DB via `python -m app.demo.variance`. Set False to boot
    # into a fleet whose variance comes only from the curated scenarios.
    demo_variance: bool = True
    tick_seconds: int = 60
    live_tick_seconds: float = 2.0
    # Plan 7 headline fix (`.superpowers/sdd/plan-7-final-review.md`): at a
    # ×2016 warp preset, a scenario's whole ramp lands in ~10 REAL minutes.
    # The old default of 10 meant the forecast job fired at most once
    # mid-ramp and could miss the window entirely. 2 minutes samples a
    # compressed ramp several times while it's happening.
    #
    # Cadence safety (headline-fix review, Important finding I1): the
    # scheduler doesn't call `run_forecast` alone -- `_run_forecast_job`
    # (app/main.py) chains it with `sync_alerts`, `notify_new_alerts`,
    # `dispatch_pending`, and `narrate_new_alerts` in the same job, and
    # `narrate_new_alerts`'s per-call worst case is bounded by the
    # env-driven `OPENCODE_TIMEOUT_S` (default 60s, see below; measured
    # live-VPS worst case ~40s) when the LLM provider is slow. A bare
    # duty-cycle argument ("this chain is always fast") does not hold at a
    # 2-minute cadence. What actually makes 2 minutes safe is that this job
    # (like every scheduler job here) is registered with `max_instances=1`
    # and `coalesce=True` (see the `scheduler.add_job(_run_forecast_job,
    # ...)` call in app/main.py's lifespan): a slow run just delays/coalesces
    # the next tick instead of piling up concurrent runs or corrupting state.
    # The demo path also defaults to the offline TemplateNarrator (no
    # OPENCODE_API_KEY set), so the live-warp demo this cadence targets
    # doesn't hit narration's slow-provider cost at all in practice.
    forecast_minutes: int = 2

    # Notification maintenance job (Plan 5 Task 6, PRD §6.2): releases
    # quiet-hours-queued deliveries and escalates unacknowledged critical
    # alerts. Its own cadence, independent of tick/forecast — 5 minutes is
    # frequent enough that a quiet-hours release (a fixed clock boundary,
    # 06:30 Israel) and a 2h escalation deadline both land within a few
    # minutes of when they're due.
    notify_maintenance_minutes: int = 5

    # LLM narration (Plan 5 Task 5, spec §4.5): OpenAI-compatible chat
    # completions via OpenCode. Empty api key -> narration falls back to
    # TemplateNarrator silently (demo must not require the key).
    opencode_api_key: str = ""
    opencode_base_url: str = "https://opencode.ai/zen/v1"
    opencode_model: str = "opencode/big-pickle"
    # Live VPS deploy finding (2026-07-10): the resolved production narration
    # model (qwen3.7-plus, an "opencode go" reasoning model) took ~33-40s per
    # call (measured 33.5/37.9/39.4s), but the old hardcoded 10s httpx timeout
    # meant EVERY live call hit httpx.ReadTimeout and silently fell back to
    # TemplateNarrator -- the "live LLM narration" feature was effectively off
    # in production despite tests passing. 60s gives comfortable headroom over
    # the measured ~40s worst case; override via OPENCODE_TIMEOUT_S if a
    # different provider/model needs more (or less).
    opencode_timeout_s: float = 60.0

    # Notification transports (Plan 5 Task 7, Global Constraints "Notification
    # WS"): re-auth cadence for /api/ws/notifications (P4 mandate — this
    # channel does NOT inherit the telemetry WS's handshake-only auth
    # sanction). Web Push via VAPID; empty keys -> push disabled silently
    # (app.notify.transport.send_web_push no-ops with a log line; rows stay
    # pending — demo must not require VAPID setup). Generate a pair with
    # `python -m app.notify.gen_vapid`.
    ws_reauth_seconds: int = 60
    vapid_private_key: str = ""
    vapid_public_key: str = ""
    vapid_claims_email: str = ""
    # Hourly summary push for pending 'warning' rows (app.notify.transport
    # .push_warning_batch); own cadence, independent of tick/forecast.
    push_warning_batch_minutes: int = 60

    # Daily ScoreSnapshot job (Plan 6 Task 2, deferred since P3): a
    # cron-triggered job, not interval-based like the jobs above — a
    # snapshot is inherently a once-per-Israel-calendar-day artifact.
    # 23:55 so it captures each day's health score right before Israel-day
    # rollover (close to end-of-day state) rather than a fresh/near-empty
    # start-of-day one; the job itself is idempotent (skips branches that
    # already have today's row) so a restart/retry the same day is harmless.
    score_snapshot_hour: int = 23
    score_snapshot_minute: int = 55

    # Notification digests (Plan 6 Task 5, PRD §6.1 table 7): warning alerts'
    # email channel is a DAILY per-user summary instead of an immediate send;
    # info alerts' email channel is a WEEKLY summary. Both cron-triggered
    # (Asia/Jerusalem, like `score_snapshot_*`) rather than interval-based —
    # a digest is inherently a once-per-calendar-period artifact. Both jobs
    # are idempotent (a rerun finds no more `digest_pending` rows and sends
    # nothing), so a scheduler restart/coalesced retry the same period is
    # harmless. 07:00 for both: early enough to be read at the start of the
    # business day, after the day's/week's quiet-hours release window (ends
    # 06:30) has already folded in any overnight-queued warnings.
    daily_digest_hour: int = 7
    daily_digest_minute: int = 0
    weekly_digest_hour: int = 7
    weekly_digest_minute: int = 0
    weekly_digest_day_of_week: str = "sun"

    # Daily insight-card regeneration (Plan 8 Task 1, PRD §7): its own
    # dedicated cron job rather than folded into the maintenance job — see
    # `app.main._run_insights_job` docstring for the placement rationale.
    # Cron-triggered (Asia/Jerusalem) like `score_snapshot_*`/the digests: an
    # insight card set is a once-per-Israel-calendar-day artifact, not a
    # fixed-cadence poll. 23:58 — 3 minutes after `score_snapshot_*` (23:55)
    # so the day's final health-affecting state (closed work orders, newly
    # opened/closed findings) has already settled, still before Israel-day
    # rollover. `regenerate` is itself idempotent (replaces only the
    # non-linked, non-dismissed card set — see `app.insights.generate`), so
    # a scheduler restart/coalesced retry the same day is harmless.
    insights_regenerate_hour: int = 23
    insights_regenerate_minute: int = 58

    # Expired session purge (Plan 9 Task 2d, spec §7.3): daily reclaim of
    # `auth_sessions` rows past `expires_at`. Revocation/expiry are already
    # enforced at read time (`app.services.auth.get_session_user`); this is
    # pure housekeeping. Cron-triggered (Asia/Jerusalem) like
    # `score_snapshot_*`/the digests/insights — a purge is a
    # once-per-calendar-day artifact, not a fixed-cadence poll. 03:15,
    # off-peak and clear of the other daily jobs clustered around
    # 23:55-23:58 and the 07:00 digests.
    session_purge_hour: int = 3
    session_purge_minute: int = 15

    # Google OAuth allowlist demo seed (Plan 11 Task 1, spec Track B): the
    # owner adds real allowlist entries via the national-manager-only admin
    # screen (Task 4) — this is only a convenience for provisioning a demo's
    # initial entries without that screen. CSV of `email:role[:region]`
    # (region required for regional_manager/technician, forbidden for
    # national_manager/executive — same rule Task 4's admin API validates).
    # Empty string (default) -> `app.seed.seed_approved_emails` is a no-op;
    # never required for the demo to boot (same optional-feature pattern as
    # VAPID/OpenCode above).
    oauth_seed_emails: str = ""

    # Google OIDC provider (Plan 11 Task 2, spec Track B): auth-code + PKCE
    # sign-in against Google's discovery doc + JWKS (app.auth.google
    # .GoogleOIDCProvider). Empty client id -> the provider is disabled
    # (GoogleOIDCProvider.enabled() False, app.auth.google.get_oidc_provider
    # returns a disabled sentinel) — same optional-feature pattern as
    # VAPID/OpenCode above: the demo never requires a real Google OAuth
    # client, and Task 3's endpoints/Task 5's button stay hidden/404 until
    # these are set. `google_oauth_redirect_uri` must be an exact HTTPS
    # origin match of the client registered in Google Cloud Console (Plan
    # 11 Global Constraints: HTTPS-only redirect).
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    google_oauth_redirect_uri: str = ""

    # SMTP mailer (Plan 12 Task 1, spec: self-service allowlisted
    # registration): stdlib `smtplib`/`email.message` seam
    # (`app.mail.mailer`), NOT a new dependency — sends the emailed
    # verification code that proves ownership of an allowlisted address.
    # Empty `smtp_host` (default) -> `app.mail.mailer.get_mailer()` returns
    # `DisabledMailer` and `signup_enabled()` is False, which gates
    # `GET /api/auth/signup/enabled` and hides the sign-up button/endpoints
    # — same optional-feature pattern as `google_oauth_client_id`/
    # `opencode_api_key`/`vapid_private_key` above: the demo never requires
    # a real SMTP account, and the whole self-service flow stays off until
    # these are set. `smtp_starttls` defaults True (the common case for
    # port 587 submission); `smtp_username`/`smtp_password` empty means the
    # relay accepts unauthenticated submission (`.login()` is skipped) —
    # some internal relays are configured that way.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True

    # Public demo mode (VISION Phase 0 item 3; `app.api.public_demo`): a
    # public, synthetic-data instance a prospect opens from a link. OFF by
    # default, so the existing tailnet deploy is unchanged. When True:
    #   * `POST /api/public-demo/login` signs any visitor in as
    #     `public_demo_username`, which must be a read-only EXECUTIVE account
    #     (refused otherwise — see that module);
    #   * account admin (allowlist, audit) and every self-service / third-party
    #     identity flow (signup, password reset, Google OAuth) answer 404;
    #   * the demo state is re-seeded every `public_demo_reseed_hours`
    #     (`app.demo.reset.reseed_demo`), so the fleet never drifts to a
    #     flat, all-healthy picture.
    public_demo: bool = False
    public_demo_username: str = "galit.exec"
    public_demo_reseed_hours: int = 6

    # UI branding (`GET /api/branding`, `app.api.branding`). The defaults are
    # today's branding, so an instance that sets nothing looks exactly as
    # before. The public demo overrides them in deploy/public-demo (neutral
    # product and bank name, no partner logo, one "all data is simulated"
    # line). `brand_data_notice` empty means no notice is shown.
    brand_product_name: str = "בניין חכם"
    brand_org_name: str = "בנק הפועלים"
    brand_partner_logo: bool = True
    brand_data_notice: str = ""

    # Vendor-neutral ingestion (`POST /api/ingest/v1/readings`, ingestion
    # design spec 2026-09-28). `ingest_allowed_sources` is the per-instance
    # provenance guard (§5): a CSV subset of `replay,device`. The public demo
    # keeps the default `replay`, so a `device` token cannot even be issued
    # there (`app.ingest.cli issue` refuses) and a stray one is refused at
    # request time — "the public demo is synthetic-only" enforced in code. The
    # pilot instance sets `device` (plus `replay` on staging).
    ingest_allowed_sources: str = "replay"
    # §4.5: older readings are rejected `too_old`. 48 h stays inside both the
    # 3-day compression horizon and `readings_hourly`'s 3-day refresh window.
    ingest_max_age_hours: float = 48.0
    # §4.6: `ts > server_now + this` is rejected `too_far_future`.
    ingest_max_future_s: int = 300
    # §4.6: `|sent_at - server_now|` above this is logged as a warning.
    ingest_skew_warn_s: int = 30
    # §4.5: rule window for ingest-fed (`replay`/`device`) points — a 60 s
    # gateway batch plus network time can miss the simulator's 90 s window.
    ingest_rule_window_s: int = 180
    # §4.4: per-token rate limit (slowapi syntax). A gateway flushes every
    # 60 s; a post-outage backlog is a handful of 5,000-reading chunks.
    ingest_rate_limit: str = "120/minute"
    # §5 liveness: every `gateway_liveness_minutes`, branches with ingest
    # points get `gateway_online` derived from their tokens' `last_seen_at`,
    # offline after `gateway_offline_minutes` of silence.
    gateway_liveness_minutes: int = 5
    gateway_offline_minutes: int = 10


settings = Settings()
