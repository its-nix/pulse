from datetime import UTC, datetime

import pytest
from sqlalchemy import text, update

from app.models.fleet import Branch
from app.simulator.build import persist_fleet
from app.simulator.tick import run_tick


@pytest.mark.asyncio
async def test_tick_writes_one_row_per_online_point(db):
    await persist_fleet(db, seed=1)
    total_points = (await db.execute(text("select count(*) from monitoring_points"))).scalar_one()

    now = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
    rows = await run_tick(db, seed=1, now=now)
    assert rows == total_points

    # knock one branch offline — its points are skipped on the next tick
    some_branch = (await db.execute(text("select id from branches limit 1"))).scalar_one()
    await db.execute(update(Branch).where(Branch.id == some_branch).values(gateway_online=False))
    await db.commit()
    offline_points = (await db.execute(text(
        "select count(*) from monitoring_points mp join equipment e on mp.equipment_id = e.id "
        "where e.branch_id = :b"), {"b": some_branch})).scalar_one()

    rows2 = await run_tick(db, seed=1, now=datetime(2026, 7, 8, 12, 1, tzinfo=UTC))
    assert rows2 == total_points - offline_points


@pytest.mark.asyncio
async def test_tick_is_collision_safe(db):
    await persist_fleet(db, seed=1)
    now = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
    first = await run_tick(db, seed=1, now=now)
    second = await run_tick(db, seed=1, now=now)  # same minute — must not raise
    assert first > 0
    assert second == 0
