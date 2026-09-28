"""Provenance of monitoring points (ingestion spec §5): every point has exactly
one kind of writer — `sim` (run_tick/backfill), `replay` or `device` (ingest)
— and that never changes. The simulator must never write a non-`sim` point.
"""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError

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
from app.simulator.backfill import backfill_history
from app.simulator.tick import run_tick

NOW = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)


async def _points(db) -> tuple[MonitoringPoint, MonitoringPoint]:
    branch = Branch(name=f"b-{uuid4()}", region=Region.CENTER, size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.flush()
    eq = Equipment(branch_id=branch.id, system=BuildingSystem.HVAC, kind="compressor", label="x")
    db.add(eq)
    await db.flush()
    sim = MonitoringPoint(equipment_id=eq.id, parameter="vibration_rms", unit="mm/s", nominal=2.2)
    replay = MonitoringPoint(
        equipment_id=eq.id,
        parameter="vibration_rms",
        unit="mm/s",
        nominal=2.2,
        source=PointSource.REPLAY,
        external_key="compressor-1/vibration_rms",
    )
    db.add_all([sim, replay])
    await db.commit()
    return sim, replay


async def _count(db, point_id: int) -> int:
    stmt = select(func.count()).select_from(Reading).where(Reading.point_id == point_id)
    return (await db.execute(stmt)).scalar_one()


@pytest.mark.asyncio
async def test_existing_and_new_points_default_to_sim(db):
    sim, replay = await _points(db)
    await db.refresh(sim)
    assert sim.source == "sim"
    assert sim.external_key is None
    assert replay.source == "replay"


@pytest.mark.asyncio
async def test_point_source_cannot_change(db):
    sim, _ = await _points(db)
    with pytest.raises(DBAPIError, match="source"):
        await db.execute(
            update(MonitoringPoint).where(MonitoringPoint.id == sim.id).values(source="device")
        )
    await db.rollback()


@pytest.mark.asyncio
async def test_point_source_is_constrained(db):
    sim, _ = await _points(db)
    db.add(
        MonitoringPoint(
            equipment_id=sim.equipment_id, parameter="x", unit="u", nominal=1.0, source="bogus"
        )
    )
    with pytest.raises(DBAPIError):
        await db.commit()
    await db.rollback()


@pytest.mark.asyncio
async def test_run_tick_never_writes_a_non_sim_point(db):
    sim, replay = await _points(db)
    written = await run_tick(db, seed=1, now=NOW)
    assert written == 1
    assert await _count(db, sim.id) == 1
    assert await _count(db, replay.id) == 0


@pytest.mark.asyncio
async def test_backfill_never_writes_a_non_sim_point(db):
    sim, replay = await _points(db)
    rows = await backfill_history(db, seed=1, now=NOW, daily_days=1, hourly_days=0, minute_hours=1)
    assert rows > 0
    assert await _count(db, sim.id) > 0
    assert await _count(db, replay.id) == 0
