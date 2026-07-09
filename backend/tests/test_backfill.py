from datetime import UTC, datetime

import pytest
from sqlalchemy import text

from app.simulator.backfill import backfill_history
from app.simulator.build import persist_fleet


@pytest.mark.asyncio
async def test_backfill_small_window(db):
    await persist_fleet(db, seed=1)
    now = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
    rows = await backfill_history(db, seed=1, now=now, daily_days=3, hourly_days=1, minute_hours=1)
    count = (await db.execute(text("select count(*) from readings"))).scalar_one()
    assert rows == count > 0

    # daily rows exist ~3 days back; minute rows only within the last hour
    oldest = (await db.execute(text("select min(ts) from readings"))).scalar_one()
    assert (now - oldest).days >= 2

    again = await backfill_history(db, seed=1, now=now, daily_days=3, hourly_days=1, minute_hours=1)
    assert again == 0  # idempotent


@pytest.mark.asyncio
async def test_backfill_values_deterministic(db):
    await persist_fleet(db, seed=1)
    now = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
    await backfill_history(db, seed=1, now=now, daily_days=1, hourly_days=0, minute_hours=1)
    v1 = (await db.execute(text(
        "select value from readings order by point_id, ts limit 5"))).scalars().all()
    await db.execute(text("truncate readings"))
    await db.commit()
    await backfill_history(db, seed=1, now=now, daily_days=1, hourly_days=0, minute_hours=1)
    v2 = (await db.execute(text(
        "select value from readings order by point_id, ts limit 5"))).scalars().all()
    assert v1 == v2


@pytest.mark.asyncio
async def test_backfill_materializes_caggs(db):
    await persist_fleet(db, seed=1)
    now = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
    await backfill_history(db, seed=1, now=now, daily_days=5, hourly_days=1, minute_hours=1)
    hourly = (await db.execute(text("select count(*) from readings_hourly"))).scalar_one()
    daily = (await db.execute(text("select count(*) from readings_daily"))).scalar_one()
    assert hourly > 0
    assert daily > 0


@pytest.mark.asyncio
async def test_backfill_leaves_caggs_real_time(db):
    """Real-time CAggs (fix A): materialized_only=false, so charts never miss
    freshly-backfilled or freshly-ticked rows waiting on the refresh policy.
    Backfill also explicitly refreshes (fix 2) — this test asserts the CAgg
    setting itself, independent of whether a refresh ran.
    """
    rows = (
        await db.execute(
            text(
                "select view_name, materialized_only from "
                "timescaledb_information.continuous_aggregates "
                "order by view_name"
            )
        )
    ).all()
    assert rows == [("readings_daily", False), ("readings_hourly", False)]
