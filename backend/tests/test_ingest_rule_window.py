"""Rule window per provenance (ingestion spec §4.5): a 60 s gateway batch plus
network time can miss the simulator's 90 s window, so ingest-fed points are
evaluated over `ingest_rule_window_s` (180 s). Rules still only see "now": a
late backlog never fires threshold rules.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.engine.rules import evaluate_tick
from app.engine.seed_thresholds import seed_if_empty
from app.models.finding import Finding
from app.models.fleet import (
    Branch,
    BranchSize,
    BuildingSystem,
    Equipment,
    MonitoringPoint,
    PointSource,
    Region,
)
from app.models.reading import Reading

NOW = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)


async def _point(db, source: PointSource) -> MonitoringPoint:
    branch = Branch(name=f"b-{uuid4()}", region=Region.CENTER, size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.flush()
    eq = Equipment(branch_id=branch.id, system=BuildingSystem.HVAC, kind="compressor", label="x")
    db.add(eq)
    await db.flush()
    point = MonitoringPoint(
        equipment_id=eq.id, parameter="vibration_rms", unit="mm/s", nominal=2.2, source=source
    )
    db.add(point)
    await db.flush()
    return point


async def _finding_points(db) -> set[int]:
    rows = (await db.execute(select(Finding.monitoring_point_id))).scalars().all()
    return set(rows)


@pytest.mark.asyncio
async def test_ingest_points_get_the_wider_window_sim_points_do_not(db):
    await seed_if_empty(db)
    sim = await _point(db, PointSource.SIM)
    replay = await _point(db, PointSource.REPLAY)
    device = await _point(db, PointSource.DEVICE)
    stale = NOW - timedelta(seconds=150)  # outside 90 s, inside 180 s
    for p in (sim, replay, device):
        db.add(Reading(ts=stale, point_id=p.id, value=9.0, quality=0))
    await db.commit()

    await evaluate_tick(db, now=NOW)
    assert await _finding_points(db) == {replay.id, device.id}


@pytest.mark.asyncio
async def test_a_late_backlog_never_fires_rules(db):
    await seed_if_empty(db)
    device = await _point(db, PointSource.DEVICE)
    db.add(Reading(ts=NOW - timedelta(minutes=6), point_id=device.id, value=9.0, quality=0))
    await db.commit()

    await evaluate_tick(db, now=NOW)
    assert await _finding_points(db) == set()
