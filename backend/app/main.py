"""FastAPI application entrypoint."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.api.branch_detail import router as branch_detail_router
from app.api.branches import router as branches_router
from app.api.live import router as live_router
from app.api.overview import router as overview_router
from app.core.config import settings
from app.core.db import SessionLocal
from app.simulator.tick import run_tick

logger = logging.getLogger(__name__)


def should_start_scheduler() -> bool:
    """Scheduler runs only outside tests and when the simulator is enabled."""
    return settings.simulator_enabled and os.environ.get("ENV", settings.env) != "test"


async def _run_tick_job() -> None:
    """Scheduler callback: one fleet tick in its own session. Never raises."""
    try:
        async with SessionLocal() as db:
            rows = await run_tick(db, seed=settings.sim_seed)
        logger.info("tick complete: %d rows written", rows)
    except Exception:
        logger.exception("fleet tick failed")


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


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
