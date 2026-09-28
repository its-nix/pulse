"""FastAPI application entrypoint."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI, Request, Response
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.alerts import router as alerts_router
from app.api.allowlist import router as allowlist_router
from app.api.audit import router as audit_router
from app.api.auth import router as auth_router
from app.api.branch_detail import router as branch_detail_router
from app.api.branches import router as branches_router
from app.api.branding import router as branding_router
from app.api.demo import router as demo_router
from app.api.energy import router as energy_router
from app.api.ingest import router as ingest_router
from app.api.insights import router as insights_router
from app.api.live import router as live_router
from app.api.notify_ws import router as notify_ws_router
from app.api.oauth import router as oauth_router
from app.api.overview import router as overview_router
from app.api.password_reset import router as password_reset_router
from app.api.public_demo import PublicDemoGuard
from app.api.public_demo import router as public_demo_router
from app.api.push import router as push_router
from app.api.signup import router as signup_router
from app.api.situation import router as situation_router
from app.api.thresholds import router as thresholds_router
from app.api.workplan import router as workplan_router
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.ratelimit import limiter
from app.demo import service as demo_service
from app.demo.autopopulate import autopopulate_demo
from app.demo.reset import reseed_demo
from app.demo.variance import seed_fleet_variance
from app.engine.alerts import sync_alerts
from app.engine.forecast import run_forecast
from app.engine.rules import close_stale_info_findings, evaluate_tick
from app.engine.seed_thresholds import seed_if_empty
from app.ingest.liveness import refresh_gateway_liveness
from app.insights.generate import regenerate as regenerate_insights
from app.llm.narrate import narrate_new_alerts
from app.notify.engine import (
    escalate_overdue,
    notify_new_alerts,
    release_quiet_hours,
    render_daily_digest,
    render_weekly_digest,
)
from app.notify.transport import dispatch_pending, push_warning_batch
from app.scoring.snapshot import write_daily_snapshots
from app.services.auth import purge_expired_sessions
from app.simulator.overlay import load_active_runs
from app.simulator.tick import run_tick

IL_TZ = ZoneInfo("Asia/Jerusalem")

# uvicorn configures its own `uvicorn`/`uvicorn.error`/`uvicorn.access`
# loggers but never touches the root logger, so without this the app's
# `logger.info(...)` calls below (tick/rule/alert/notify summaries — the
# only visibility into the scheduler jobs) are silently dropped by the root
# logger's default WARNING level and lack-of-handler. `force=True` so a
# second import (tests reloading the module) doesn't leave duplicate
# handlers attached.
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True
)

logger = logging.getLogger(__name__)


def should_start_scheduler() -> bool:
    """Scheduler runs outside tests.

    Ingestion spec §5 scheduler split: `simulator_enabled` no longer gates the
    whole scheduler. With the simulator off (the pilot instance, fed by real
    gateways through ingest) rules, forecast, notifications, snapshots and the
    gateway-liveness job keep running; only the simulator's own writes and
    demo machinery stop (`_run_tick_job`, `_register_jobs`, `lifespan`).
    """
    return os.environ.get("ENV", settings.env) != "test"


async def _narrate_safely(db: AsyncSession) -> int:
    """Wraps `narrate_new_alerts` so a slow/failing LLM call can never fail the
    tick/forecast job (Plan 5 Task 5). Self-healing: any alert this call
    misses (exception mid-batch, provider hang) still matches
    `explanation IS NULL` and is picked up on the next tick/forecast cycle —
    see `app.llm.narrate` module docstring.
    """
    try:
        return await narrate_new_alerts(db)
    except Exception:
        logger.exception("alert narration failed")
        return 0


async def _notify_safely(db: AsyncSession, *, now: datetime) -> int:
    """Wraps `notify_new_alerts` so a bug here can never fail the tick/forecast
    job (Plan 5 Task 6), mirroring `_narrate_safely`. Self-healing for the
    same reason: `notify_new_alerts` re-derives "needs notification" from
    `NotificationDelivery` row state each call (see its docstring), so a
    missed pass is picked up on the next tick/forecast cycle.
    """
    try:
        outcome = await notify_new_alerts(db, now=now)
        return outcome.alerts_notified
    except Exception:
        logger.exception("alert notification failed")
        return 0


async def _dispatch_safely(db: AsyncSession, *, now: datetime) -> int:
    """Wraps `dispatch_pending` (Plan 5 Task 7) so a transport bug (a bad push
    payload, a WS bus hiccup) can never fail the tick/forecast/maintenance
    job, mirroring `_notify_safely`/`_narrate_safely`. Self-healing for the
    same reason: `dispatch_pending` re-queries `status='pending'` rows each
    call, so a missed pass is picked up on the next cycle.
    """
    try:
        outcome = await dispatch_pending(db, now=now)
        return outcome.in_app_delivered + outcome.push_sent
    except Exception:
        logger.exception("notification dispatch failed")
        return 0


async def _scenario_recovery_safely(db: AsyncSession, *, now: datetime) -> tuple[int, int]:
    """Wraps the two P6 mandate (d) post-tick hooks (Plan 7 Task 2) so a bug
    here can never fail the tick job, mirroring `_narrate_safely`/etc.
    Self-healing for the same reason: both hooks re-derive their target rows
    from committed state each call (an ACTIVE run + a work-order-closed
    alert; a RECOVERING run's own decayed delta), so a missed pass is picked
    up on the next tick.
    """
    try:
        recovered = await demo_service.auto_recover_from_work_orders(db, now=now)
        completed = await demo_service.complete_recovered_runs(db, now=now)
        return recovered, completed
    except Exception:
        logger.exception("scenario auto-recovery failed")
        return 0, 0


async def _run_tick_job() -> None:
    """Scheduler callback: one fleet tick + rule evaluation + alert sync, same session/loop.

    The rule evaluator runs as a post-tick hook right after `run_tick`
    completes, sharing the session and the tick's `now` so it evaluates
    exactly the readings this tick just wrote. `sync_alerts` runs right after
    that, in the same session/loop, so alerts materialize on the same tick
    their findings did (UAT §11.2: threshold crossing -> toast within 10s).
    `notify_new_alerts` (Plan 5 Task 6) runs right after that, so a newly
    materialized alert gets its NotificationDelivery rows on the same tick;
    `dispatch_pending` (Plan 5 Task 7) runs right after that so those rows
    deliver (WS publish / critical push) on the same tick too; narration runs
    last since it only decorates an already-notifiable, already-delivered
    alert. Gated the same way the tick itself is: all five only run when
    `should_start_scheduler()` registered this job in the first place. Never
    raises.

    Plan 7 Task 2 additions:
      - PRE-tick: `load_active_runs` (one query) loads every ACTIVE/RECOVERING
        `ScenarioRun`, split into `runs_by_equipment` (passed straight into
        `run_tick` so it can overlay elevated values onto this tick's
        readings) and `outage_branch_ids`. If any outage branches exist,
        `ensure_outage_offline` flips their `gateway_online` flag to False
        *before* `run_tick` runs — `run_tick`'s own `gateway_online=True`
        filter is what actually excludes the branch's points from this
        tick's generation, so the flag write has to land first (see
        `app.simulator.tick`'s module docstring for the full reasoning).
      - POST-tick, after `sync_alerts` (not before): the P6 mandate (d)
        auto-recovery pair (`_scenario_recovery_safely` — see its own
        docstring for why post-`sync_alerts` specifically).

    Ingestion spec §5 scheduler split: with `simulator_enabled=False` the
    simulator half (scenario load, outage flag, `run_tick`, scenario
    recovery) is skipped and the job is just the rules chain over whatever
    ingest wrote this minute.
    """
    try:
        now = datetime.now(UTC).replace(second=0, microsecond=0)
        async with SessionLocal() as db:
            rows = recovered = completed = 0
            if settings.simulator_enabled:
                runs_by_equipment, outage_branch_ids = await load_active_runs(db)
                if outage_branch_ids:
                    await demo_service.ensure_outage_offline(db, outage_branch_ids, now=now)
                rows = await run_tick(
                    db, seed=settings.sim_seed, now=now, runs_by_equipment=runs_by_equipment
                )
            outcome = await evaluate_tick(db, now=now)
            alert_outcome = await sync_alerts(db, now=now)
            notified = await _notify_safely(db, now=now)
            dispatched = await _dispatch_safely(db, now=now)
            narrated = await _narrate_safely(db)
            if settings.simulator_enabled:
                recovered, completed = await _scenario_recovery_safely(db, now=now)
        logger.info(
            "tick complete: %d rows written; rules opened=%d upgraded=%d closed=%d; "
            "alerts opened=%d deduped=%d closed=%d; notified=%d; dispatched=%d; narrated=%d; "
            "scenario auto-recovered=%d completed=%d",
            rows,
            outcome.opened,
            outcome.upgraded,
            outcome.closed,
            alert_outcome.opened,
            alert_outcome.deduped,
            alert_outcome.closed,
            notified,
            dispatched,
            narrated,
            recovered,
            completed,
        )
    except Exception:
        logger.exception("fleet tick failed")


async def _run_forecast_job() -> None:
    """Scheduler callback: trend forecast over `readings_hourly`, then alert sync.

    Runs on its own cadence (`settings.forecast_minutes`), independent of
    the tick job's cadence — the forecaster reads historical aggregates, not
    "this minute's" readings, so it doesn't need to share the tick's `now`
    or session. `sync_alerts` runs right after, in the same session/loop, so
    a newly-opened trend finding alerts immediately rather than waiting for
    the next tick (recorded mandate). `notify_new_alerts` and
    `dispatch_pending` run right after that (Plan 5 Task 6/7), same
    reasoning as `_run_tick_job`. Gated the same way as the tick job. Never
    raises.
    """
    try:
        now = datetime.now(UTC).replace(second=0, microsecond=0)
        async with SessionLocal() as db:
            outcome = await run_forecast(db, now=now)
            alert_outcome = await sync_alerts(db, now=now)
            notified = await _notify_safely(db, now=now)
            dispatched = await _dispatch_safely(db, now=now)
            narrated = await _narrate_safely(db)
        logger.info(
            "forecast complete: opened=%d refreshed=%d closed=%d; "
            "alerts opened=%d deduped=%d closed=%d; notified=%d; dispatched=%d; narrated=%d",
            outcome.opened,
            outcome.refreshed,
            outcome.closed,
            alert_outcome.opened,
            alert_outcome.deduped,
            alert_outcome.closed,
            notified,
            dispatched,
            narrated,
        )
    except Exception:
        logger.exception("trend forecast failed")


async def _run_notify_maintenance_job() -> None:
    """Scheduler callback (Plan 5 Task 6/7, Plan 6 Task 1): INFO-finding aging
    + quiet-hours release + escalation + transport dispatch.

    Own cadence (`settings.notify_maintenance_minutes`), independent of
    tick/forecast — `close_stale_info_findings`, `release_quiet_hours`, and
    `escalate_overdue` are all clock-driven (Israel-day rollover; a fixed
    quiet-hours boundary; a 2h-unacknowledged deadline) rather than tied to a
    specific tick's data. Aging runs first so a same-cycle `sync_alerts` (on
    the next tick/forecast job) can auto-close the newly-stale findings'
    Alerts without waiting an extra cycle; it does not itself call
    `sync_alerts` (that stays owned by the tick/forecast jobs, mirroring
    every other cross-job handoff in this module). `dispatch_pending` runs
    right after release/escalation: both can flip/create `status='pending'`
    `in_app`/`push` rows (a released warning, a fresh critical escalation)
    that would otherwise sit undelivered until the next tick/forecast cycle
    — per Task 7 brief ("critical push -> immediate each engine/maintenance
    cycle"). Gated the same way as the other jobs. Never raises.
    """
    try:
        now = datetime.now(UTC)
        async with SessionLocal() as db:
            aged = await close_stale_info_findings(db, now=now)
            released = await release_quiet_hours(db, now=now)
            escalated = await escalate_overdue(db, now=now)
            dispatched = await _dispatch_safely(db, now=now)
        logger.info(
            "notify maintenance: aged_info=%d released=%d escalated=%d dispatched=%d",
            aged,
            released,
            escalated,
            dispatched,
        )
    except Exception:
        logger.exception("notify maintenance failed")


async def _run_push_warning_batch_job() -> None:
    """Scheduler callback (Plan 5 Task 7): hourly summary push for pending
    'warning' push rows (`app.notify.transport.push_warning_batch`). Own
    cadence (`settings.push_warning_batch_minutes`), deliberately separate
    from `dispatch_pending`'s per-tick cadence — batching is the whole point
    (one push per user per hour, not one per alert). Gated the same way as
    the other jobs. Never raises.
    """
    try:
        now = datetime.now(UTC)
        async with SessionLocal() as db:
            outcome = await push_warning_batch(db, now=now)
        logger.info(
            "warning push batch: sent=%d failed=%d left_pending=%d",
            outcome.push_sent,
            outcome.push_failed,
            outcome.push_left_pending,
        )
    except Exception:
        logger.exception("warning push batch failed")


async def _run_score_snapshot_job() -> None:
    """Scheduler callback (Plan 6 Task 2, deferred since P3): one
    `ScoreSnapshot` row per branch for today (Israel calendar day).

    Cron-triggered once/day (`settings.score_snapshot_hour`/`_minute`,
    Asia/Jerusalem) rather than interval-based like every other job in this
    module — a snapshot is inherently a once-per-calendar-day artifact, not
    a fixed-cadence poll. `write_daily_snapshots` is itself idempotent
    (skips branches that already have today's row), so a scheduler
    restart/coalesced retry landing twice the same day is harmless. Gated
    the same way as the other jobs. Never raises.
    """
    try:
        now = datetime.now(UTC)
        today = now.astimezone(IL_TZ).date()
        async with SessionLocal() as db:
            inserted = await write_daily_snapshots(db, today=today)
        logger.info("score snapshot: inserted=%d for %s", inserted, today)
    except Exception:
        logger.exception("score snapshot job failed")


async def _run_daily_digest_job() -> None:
    """Scheduler callback (Plan 6 Task 5, PRD §6.1 table 7): renders the
    per-user DAILY warning digest email (`app.notify.engine.render_daily_digest`).

    Cron-triggered once/day (`settings.daily_digest_hour`/`_minute`, Asia/
    Jerusalem — same pattern as `_run_score_snapshot_job`), not interval —
    a digest is inherently a once-per-calendar-day artifact.
    `render_daily_digest` is itself idempotent (a rerun finds no more
    `digest_pending` warning rows and sends nothing), so a scheduler
    restart/coalesced retry the same day is harmless. Gated the same way as
    the other jobs. Never raises.
    """
    try:
        now = datetime.now(UTC)
        async with SessionLocal() as db:
            sent = await render_daily_digest(db, now=now)
        logger.info("daily digest: sent=%d", sent)
    except Exception:
        logger.exception("daily digest job failed")


async def _run_weekly_digest_job() -> None:
    """Scheduler callback (Plan 6 Task 5, PRD §6.1 table 7): renders the
    per-user WEEKLY info digest email (`app.notify.engine.render_weekly_digest`).

    Cron-triggered once/week (Sunday, `settings.weekly_digest_hour`/`_minute`,
    Asia/Jerusalem) — same idempotency/gating reasoning as
    `_run_daily_digest_job`. Never raises.
    """
    try:
        now = datetime.now(UTC)
        async with SessionLocal() as db:
            sent = await render_weekly_digest(db, now=now)
        logger.info("weekly digest: sent=%d", sent)
    except Exception:
        logger.exception("weekly digest job failed")


async def _run_insights_job() -> None:
    """Scheduler callback (Plan 8 Task 1, PRD §7): daily InsightCard regeneration.

    **Placement decision (own dedicated daily job, not folded into
    `_run_notify_maintenance_job` or `_run_score_snapshot_job`; justified
    here per task brief):** `_run_score_snapshot_job` is this module's
    closest sibling in shape — both are once-per-Israel-calendar-day
    artifacts, cron-triggered rather than interval-based, self-idempotent
    (a rerun the same day is harmless). But insights derive from open
    Findings/WorkOrders across the *whole* fleet (cross-branch trend
    clusters, SLA rates, consolidation candidates) and are read by their own
    screen (PRD §7) on their own cadence, unrelated to score snapshots' or
    the notify-maintenance job's concerns (INFO-finding aging, quiet-hours,
    escalation) — a shared job would couple two independent failure/retry
    stories for no benefit. Scheduled 3 minutes after `score_snapshot`
    (`settings.insights_regenerate_hour`/`_minute`, default 23:58 Asia/
    Jerusalem — see that setting's docstring) so the day's state has fully
    settled before either daily artifact is captured. Gated the same way as
    every other job. Never raises.
    """
    try:
        now = datetime.now(UTC)
        async with SessionLocal() as db:
            count = await regenerate_insights(db, now=now)
        logger.info("insight regeneration: cards=%d", count)
    except Exception:
        logger.exception("insight regeneration failed")


async def _run_public_demo_reseed_job() -> None:
    """Scheduler callback, registered only when `settings.public_demo` is on:
    re-seeds the demo state (`app.demo.reset.reseed_demo`) so the public
    instance always shows a fresh, populated fleet instead of drifting to
    all-healthy as its storylines recover. Never raises.
    """
    try:
        async with SessionLocal() as db:
            counts = await reseed_demo(db)
        logger.info("public demo reseed: %s", counts)
    except Exception:
        logger.exception("public demo reseed job failed")


async def _run_gateway_liveness_job() -> None:
    """Scheduler callback (ingestion spec §5): derive `Branch.gateway_online`
    for branches with ingest points from their tokens' `last_seen_at`
    (`app.ingest.liveness`). Runs regardless of `simulator_enabled`. A no-op
    on an instance without ingest points. Never raises.
    """
    try:
        now = datetime.now(UTC)
        async with SessionLocal() as db:
            online, offline = await refresh_gateway_liveness(db, now=now)
        if online or offline:
            logger.info("gateway liveness: online=%d offline=%d", online, offline)
    except Exception:
        logger.exception("gateway liveness job failed")


async def _run_session_purge_job() -> None:
    """Scheduler callback (Plan 9 Task 2d, spec §7.3): deletes `AuthSession`
    rows past `expires_at` (`app.services.auth.purge_expired_sessions`).

    Cron-triggered once/day (`settings.session_purge_hour`/`_minute`, Asia/
    Jerusalem — same pattern as `_run_score_snapshot_job` and the digests)
    rather than interval-based — housekeeping, not a fixed-cadence poll.
    Revocation/expiry are already enforced at read time
    (`app.services.auth.get_session_user`), so this job only reclaims
    storage; a missed or doubled run is harmless (deletes only rows already
    unusable). Gated the same way as every other job. Never raises.
    """
    try:
        now = datetime.now(UTC)
        async with SessionLocal() as db:
            purged = await purge_expired_sessions(db, now=now)
        logger.info("session purge: deleted=%d", purged)
    except Exception:
        logger.exception("session purge job failed")


def _register_jobs(scheduler: AsyncIOScheduler) -> None:
    """Every scheduler job. The tick job always registers: with the simulator
    off it runs the rules chain only (see `_run_tick_job`)."""
    scheduler.add_job(
        _run_tick_job,
        "interval",
        seconds=settings.tick_seconds,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _run_forecast_job,
        "interval",
        minutes=settings.forecast_minutes,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _run_notify_maintenance_job,
        "interval",
        minutes=settings.notify_maintenance_minutes,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _run_push_warning_batch_job,
        "interval",
        minutes=settings.push_warning_batch_minutes,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _run_score_snapshot_job,
        CronTrigger(
            hour=settings.score_snapshot_hour,
            minute=settings.score_snapshot_minute,
            timezone=IL_TZ,
        ),
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _run_daily_digest_job,
        CronTrigger(
            hour=settings.daily_digest_hour,
            minute=settings.daily_digest_minute,
            timezone=IL_TZ,
        ),
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _run_weekly_digest_job,
        CronTrigger(
            day_of_week=settings.weekly_digest_day_of_week,
            hour=settings.weekly_digest_hour,
            minute=settings.weekly_digest_minute,
            timezone=IL_TZ,
        ),
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _run_insights_job,
        CronTrigger(
            hour=settings.insights_regenerate_hour,
            minute=settings.insights_regenerate_minute,
            timezone=IL_TZ,
        ),
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _run_session_purge_job,
        CronTrigger(
            hour=settings.session_purge_hour,
            minute=settings.session_purge_minute,
            timezone=IL_TZ,
        ),
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _run_gateway_liveness_job,
        "interval",
        minutes=settings.gateway_liveness_minutes,
        max_instances=1,
        coalesce=True,
    )
    # Re-seeding demo scenarios is simulator machinery (§5 scheduler split).
    if settings.public_demo and settings.simulator_enabled:
        scheduler.add_job(
            _run_public_demo_reseed_job,
            "interval",
            hours=settings.public_demo_reseed_hours,
            max_instances=1,
            coalesce=True,
        )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Plan 5 final review F3: a skipped runbook step (deploy/README step 8)
    # leaves `threshold_configs` empty, in which case the rule evaluator
    # silently produces zero findings/alerts forever — no error, no log, just
    # a client demo with nothing on screen. `seed_if_empty` is a strict
    # no-op the instant any row exists (never overwrites tuned values), so
    # this is safe to run unconditionally on every startup, independent of
    # `should_start_scheduler()`. Wrapped in its own try/except — same
    # tolerance every scheduler job callback below gives its DB work —
    # so a not-yet-migrated DB (fresh container, migrations not applied yet)
    # logs and lets startup continue rather than crashing the process.
    try:
        async with SessionLocal() as seed_db:
            inserted = await seed_if_empty(seed_db)
        if inserted:
            logger.info(
                "threshold_configs was empty at startup; auto-seeded %d default rows", inserted
            )
    except Exception:
        logger.exception(
            "threshold auto-seed check failed (DB not migrated yet?); continuing startup"
        )

    # Auto-populate demo scenarios so the dashboards show live content by
    # default (a fleet is healthy at rest -> empty feeds). Gated behind
    # `should_start_scheduler()` (not a test run) AND `simulator_enabled` so the
    # pytest suite / CI never auto-populate, and `settings.demo_autopopulate`
    # (checked inside `autopopulate_demo`) so a real deploy can opt out.
    # Idempotent — a restart on an already-populated DB is a no-op. Runs after
    # the threshold seed above (its findings need thresholds) and before the
    # scheduler starts. Wrapped in try/except like the seed above: a
    # populate failure must log and let startup continue, never crash boot.
    if should_start_scheduler() and settings.simulator_enabled:
        try:
            async with SessionLocal() as populate_db:
                populated = await autopopulate_demo(populate_db)
            if populated:
                logger.info("demo autopopulate: triggered %d startup scenarios", populated)
        except Exception:
            logger.exception("demo autopopulate failed; continuing startup")

        # Seed realistic health variance across the OTHER branches so the fleet
        # isn't a flat wall of 100% (the ~11 auto-populate scenarios above vary
        # only ~11 branches). Runs right after auto-populate so it skips those
        # scenario branches (it only touches branches with no open finding),
        # gated the same way: `should_start_scheduler()` here (tests never
        # seed) plus `settings.demo_variance` inside the function. Additive &
        # idempotent; own try/except so a failure logs and lets boot continue.
        try:
            async with SessionLocal() as variance_db:
                seeded = await seed_fleet_variance(variance_db)
            if seeded:
                logger.info("fleet variance: seeded %d findings across branches", seeded)
        except Exception:
            logger.exception("fleet variance seed failed; continuing startup")

    scheduler: AsyncIOScheduler | None = None
    # Re-read env at lifespan time: `settings.env` may have been frozen before
    # a test fixture set ENV=test, so os.environ is the source of truth here.
    if should_start_scheduler():
        scheduler = AsyncIOScheduler()
        _register_jobs(scheduler)
        scheduler.start()
    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.shutdown(wait=False)


app = FastAPI(
    title="PdM API",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)
app.state.limiter = limiter


async def _handle_rate_limit(request: Request, exc: Exception) -> Response:
    # slowapi's own handler is typed against `RateLimitExceeded` specifically;
    # this thin wrapper satisfies Starlette's generic `(Request, Exception)`
    # exception-handler signature for mypy. Only ever registered for
    # `RateLimitExceeded` below, so the cast is safe.
    assert isinstance(exc, RateLimitExceeded)
    return _rate_limit_exceeded_handler(request, exc)


app.add_exception_handler(RateLimitExceeded, _handle_rate_limit)
app.add_middleware(SlowAPIMiddleware)
# Inert unless PUBLIC_DEMO is on (see app.api.public_demo).
app.add_middleware(PublicDemoGuard)
app.include_router(auth_router)
app.include_router(oauth_router)
app.include_router(allowlist_router)
app.include_router(audit_router)
app.include_router(signup_router)
app.include_router(password_reset_router)
app.include_router(branches_router)
app.include_router(branch_detail_router)
app.include_router(overview_router)
app.include_router(situation_router)
app.include_router(live_router)
app.include_router(notify_ws_router)
app.include_router(alerts_router)
app.include_router(push_router)
app.include_router(workplan_router)
app.include_router(thresholds_router)
app.include_router(demo_router)
app.include_router(insights_router)
app.include_router(energy_router)
app.include_router(public_demo_router)
app.include_router(branding_router)
app.include_router(ingest_router)


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
