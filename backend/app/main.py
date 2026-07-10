"""FastAPI application entrypoint."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.alerts import router as alerts_router
from app.api.auth import router as auth_router
from app.api.branch_detail import router as branch_detail_router
from app.api.branches import router as branches_router
from app.api.live import router as live_router
from app.api.overview import router as overview_router
from app.core.config import settings
from app.core.db import SessionLocal
from app.engine.alerts import sync_alerts
from app.engine.forecast import run_forecast
from app.engine.rules import evaluate_tick
from app.llm.narrate import narrate_new_alerts
from app.notify.engine import escalate_overdue, notify_new_alerts, release_quiet_hours
from app.simulator.tick import run_tick

logger = logging.getLogger(__name__)


def should_start_scheduler() -> bool:
    """Scheduler runs only outside tests and when the simulator is enabled."""
    return settings.simulator_enabled and os.environ.get("ENV", settings.env) != "test"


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


async def _run_tick_job() -> None:
    """Scheduler callback: one fleet tick + rule evaluation + alert sync, same session/loop.

    The rule evaluator runs as a post-tick hook right after `run_tick`
    completes, sharing the session and the tick's `now` so it evaluates
    exactly the readings this tick just wrote. `sync_alerts` runs right after
    that, in the same session/loop, so alerts materialize on the same tick
    their findings did (UAT §11.2: threshold crossing -> toast within 10s).
    `notify_new_alerts` (Plan 5 Task 6) runs right after that, so a newly
    materialized alert gets its NotificationDelivery rows on the same tick;
    narration runs last since it only decorates an already-notifiable alert.
    Gated the same way the tick itself is: all four only run when
    `should_start_scheduler()` registered this job in the first place. Never
    raises.
    """
    try:
        now = datetime.now(UTC).replace(second=0, microsecond=0)
        async with SessionLocal() as db:
            rows = await run_tick(db, seed=settings.sim_seed, now=now)
            outcome = await evaluate_tick(db, now=now)
            alert_outcome = await sync_alerts(db, now=now)
            notified = await _notify_safely(db, now=now)
            narrated = await _narrate_safely(db)
        logger.info(
            "tick complete: %d rows written; rules opened=%d upgraded=%d closed=%d; "
            "alerts opened=%d deduped=%d closed=%d; notified=%d; narrated=%d",
            rows,
            outcome.opened,
            outcome.upgraded,
            outcome.closed,
            alert_outcome.opened,
            alert_outcome.deduped,
            alert_outcome.closed,
            notified,
            narrated,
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
    the next tick (recorded mandate). `notify_new_alerts` runs right after
    that (Plan 5 Task 6), same reasoning as `_run_tick_job`. Gated the same
    way as the tick job. Never raises.
    """
    try:
        now = datetime.now(UTC).replace(second=0, microsecond=0)
        async with SessionLocal() as db:
            outcome = await run_forecast(db, now=now)
            alert_outcome = await sync_alerts(db, now=now)
            notified = await _notify_safely(db, now=now)
            narrated = await _narrate_safely(db)
        logger.info(
            "forecast complete: opened=%d refreshed=%d closed=%d; "
            "alerts opened=%d deduped=%d closed=%d; notified=%d; narrated=%d",
            outcome.opened,
            outcome.refreshed,
            outcome.closed,
            alert_outcome.opened,
            alert_outcome.deduped,
            alert_outcome.closed,
            notified,
            narrated,
        )
    except Exception:
        logger.exception("trend forecast failed")


async def _run_notify_maintenance_job() -> None:
    """Scheduler callback (Plan 5 Task 6): quiet-hours release + escalation.

    Own cadence (`settings.notify_maintenance_minutes`), independent of
    tick/forecast — both operations are clock-driven (a fixed quiet-hours
    boundary; a 2h-unacknowledged deadline) rather than tied to a specific
    tick's data. Gated the same way as the other jobs. Never raises.
    """
    try:
        now = datetime.now(UTC)
        async with SessionLocal() as db:
            released = await release_quiet_hours(db, now=now)
            escalated = await escalate_overdue(db, now=now)
        logger.info("notify maintenance: released=%d escalated=%d", released, escalated)
    except Exception:
        logger.exception("notify maintenance failed")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    scheduler: AsyncIOScheduler | None = None
    # Re-read env at lifespan time: `settings.env` may have been frozen before
    # a test fixture set ENV=test, so os.environ is the source of truth here.
    if should_start_scheduler():
        scheduler = AsyncIOScheduler()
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
app.include_router(auth_router)
app.include_router(branches_router)
app.include_router(branch_detail_router)
app.include_router(overview_router)
app.include_router(live_router)
app.include_router(alerts_router)


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
