from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, text, update

from app.demo import service
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.reading import Reading
from app.models.scenario import ScenarioStatus
from app.models.user import Role, User
from app.simulator.build import persist_fleet
from app.simulator.overlay import load_active_runs
from app.simulator.tick import run_tick


async def make_branch(db, region: Region = Region.CENTER) -> Branch:
    branch = Branch(name=f"branch-{uuid4()}", region=region, size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.flush()
    return branch


async def make_equipment(
    db, branch: Branch, system: BuildingSystem = BuildingSystem.HVAC
) -> Equipment:
    eq = Equipment(branch_id=branch.id, system=system, kind="compressor", label="מדחס 1")
    db.add(eq)
    await db.flush()
    return eq


async def make_user(db) -> User:
    user = User(
        username=f"user-{uuid4()}", password_hash="x", totp_secret="s",
        role=Role.NATIONAL_MANAGER, display_name="בדיקה",
    )
    db.add(user)
    await db.flush()
    return user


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


# --- scenario overlay integration (Plan 7 Task 2) ---------------------------


@pytest.mark.asyncio
async def test_tick_writes_elevated_value_under_active_run(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    point = MonitoringPoint(
        equipment_id=equipment.id, parameter="vibration_rms", unit="mm/s", nominal=2.2
    )
    db.add(point)
    await db.flush()
    user = await make_user(db)

    started_at = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
    await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=2016.0, created_by=user.id, now=started_at,
    )

    now = started_at + timedelta(hours=1)  # 3600s real * warp 2016 >> 14-day duration -> plateau
    runs_by_equipment, _outage = await load_active_runs(db)
    await run_tick(db, seed=1, now=now, runs_by_equipment=runs_by_equipment)

    value = (
        await db.execute(
            select(Reading.value).where(Reading.point_id == point.id, Reading.ts == now)
        )
    ).scalar_one()
    assert value > 7.5  # nominal 2.2 + plateaued delta 6.0 (~8.2) — nowhere near a healthy reading


@pytest.mark.asyncio
async def test_tick_no_overlay_when_runs_by_equipment_omitted(db):
    """Default (no scenario) tick behavior is unchanged — no overlay is applied."""
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    point = MonitoringPoint(
        equipment_id=equipment.id, parameter="vibration_rms", unit="mm/s", nominal=2.2
    )
    db.add(point)
    await db.commit()

    now = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
    await run_tick(db, seed=1, now=now)

    value = (
        await db.execute(
            select(Reading.value).where(Reading.point_id == point.id, Reading.ts == now)
        )
    ).scalar_one()
    assert value < 3.0  # healthy signal only — nowhere near a bearing-wear-elevated value


@pytest.mark.asyncio
async def test_tick_skips_outage_branch_readings(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    point = MonitoringPoint(
        equipment_id=equipment.id, parameter="vibration_rms", unit="mm/s", nominal=2.2
    )
    db.add(point)
    await db.flush()
    user = await make_user(db)

    now = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
    await service.trigger(
        db, storyline_key="gateway_outage", branch_id=branch.id,
        equipment_id=None, warp_factor=1.0, created_by=user.id, now=now,
    )

    _runs_by_equipment, outage_branch_ids = await load_active_runs(db)
    assert outage_branch_ids == {branch.id}
    changed = await service.ensure_outage_offline(db, outage_branch_ids, now=now)
    assert changed == 1

    await db.refresh(branch)
    assert branch.gateway_online is False

    written = await run_tick(db, seed=1, now=now)
    assert written == 0  # branch offline -> its only point gets no reading

    count = (
        await db.execute(select(Reading).where(Reading.point_id == point.id))
    ).all()
    assert count == []


@pytest.mark.asyncio
async def test_ensure_outage_offline_is_idempotent(db):
    branch = await make_branch(db)
    user = await make_user(db)
    now = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
    await service.trigger(
        db, storyline_key="gateway_outage", branch_id=branch.id,
        equipment_id=None, warp_factor=1.0, created_by=user.id, now=now,
    )
    _runs, outage_branch_ids = await load_active_runs(db)
    first = await service.ensure_outage_offline(db, outage_branch_ids, now=now)
    second = await service.ensure_outage_offline(db, outage_branch_ids, now=now)
    assert first == 1
    assert second == 0  # already offline — no-op


@pytest.mark.asyncio
async def test_abort_outage_restores_gateway_online_and_completes_run(db):
    branch = await make_branch(db)
    user = await make_user(db)
    started_at = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
    run = await service.trigger(
        db, storyline_key="gateway_outage", branch_id=branch.id,
        equipment_id=None, warp_factor=1.0, created_by=user.id, now=started_at,
    )
    _runs, outage_branch_ids = await load_active_runs(db)
    await service.ensure_outage_offline(db, outage_branch_ids, now=started_at)
    await db.refresh(branch)
    assert branch.gateway_online is False

    abort_at = started_at.replace(minute=5)
    run = await service.abort_outage(db, run, now=abort_at)

    assert run.status == ScenarioStatus.ABORTED
    assert run.ended_at == abort_at

    await db.refresh(branch)
    assert branch.gateway_online is True

    runs_by_equipment, outage_branch_ids = await load_active_runs(db)
    assert runs_by_equipment == {}
    assert outage_branch_ids == set()
