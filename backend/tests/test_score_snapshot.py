"""ScoreSnapshot model + daily writer job (Plan 6 Task 2, deferred since P3)."""

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.score_snapshot import ScoreSnapshot
from app.scoring.health import branch_scores
from app.scoring.snapshot import write_daily_snapshots


async def make_branch(db, size: BranchSize = BranchSize.SMALL) -> Branch:
    branch = Branch(name=f"branch-{uuid4()}", region=Region.CENTER, size=size, address="x")
    db.add(branch)
    await db.flush()
    return branch


async def add_finding(db, branch: Branch, severity: FindingSeverity) -> None:
    eq = Equipment(branch_id=branch.id, system=BuildingSystem.HVAC, kind="unit", label="l")
    db.add(eq)
    await db.flush()
    point = MonitoringPoint(equipment_id=eq.id, parameter="p", unit="u", nominal=1.0)
    db.add(point)
    await db.flush()
    db.add(Finding(monitoring_point_id=point.id, kind=FindingKind.RULE, severity=severity))
    await db.flush()


# --- model roundtrip / constraint -------------------------------------------


@pytest.mark.asyncio
async def test_score_snapshot_roundtrip(db):
    branch = await make_branch(db)
    db.add(ScoreSnapshot(branch_id=branch.id, score=87.5, band="green", ts=date(2026, 7, 10)))
    await db.commit()

    got = (await db.execute(select(ScoreSnapshot).where(ScoreSnapshot.branch_id == branch.id))
           ).scalar_one()
    assert got.score == 87.5
    assert got.band == "green"
    assert got.ts == date(2026, 7, 10)


@pytest.mark.asyncio
async def test_score_snapshot_unique_branch_and_ts(db):
    branch = await make_branch(db)
    db.add(ScoreSnapshot(branch_id=branch.id, score=100.0, band="green", ts=date(2026, 7, 10)))
    await db.commit()

    db.add(ScoreSnapshot(branch_id=branch.id, score=50.0, band="orange", ts=date(2026, 7, 10)))
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()


@pytest.mark.asyncio
async def test_score_snapshot_same_branch_different_day_allowed(db):
    branch = await make_branch(db)
    db.add(ScoreSnapshot(branch_id=branch.id, score=100.0, band="green", ts=date(2026, 7, 10)))
    db.add(ScoreSnapshot(branch_id=branch.id, score=90.0, band="green", ts=date(2026, 7, 11)))
    await db.commit()

    count = (
        await db.execute(select(func.count()).select_from(ScoreSnapshot))
    ).scalar_one()
    assert count == 2


# --- daily writer job --------------------------------------------------------


@pytest.mark.asyncio
async def test_write_daily_snapshots_writes_one_row_per_branch(db):
    b1 = await make_branch(db)
    b2 = await make_branch(db)
    await add_finding(db, b1, FindingSeverity.CRITICAL)
    await db.commit()

    today = date(2026, 7, 11)
    inserted = await write_daily_snapshots(db, today=today)
    assert inserted == 2

    rows = (await db.execute(select(ScoreSnapshot))).scalars().all()
    assert len(rows) == 2
    by_branch = {r.branch_id: r for r in rows}
    assert by_branch[b1.id].ts == today
    assert by_branch[b2.id].ts == today


@pytest.mark.asyncio
async def test_write_daily_snapshots_matches_branch_scores(db):
    b1 = await make_branch(db)
    await add_finding(db, b1, FindingSeverity.CRITICAL)
    await db.commit()

    today = date(2026, 7, 11)
    await write_daily_snapshots(db, today=today)

    expected = (await branch_scores(db, [b1.id]))[b1.id]
    got = (
        await db.execute(select(ScoreSnapshot).where(ScoreSnapshot.branch_id == b1.id))
    ).scalar_one()
    assert got.score == expected.score
    assert got.band == expected.band


@pytest.mark.asyncio
async def test_write_daily_snapshots_is_idempotent_same_day(db):
    b1 = await make_branch(db)
    await db.commit()

    today = date(2026, 7, 11)
    first = await write_daily_snapshots(db, today=today)
    assert first == 1

    second = await write_daily_snapshots(db, today=today)
    assert second == 0

    count = (
        await db.execute(
            select(func.count()).select_from(ScoreSnapshot).where(ScoreSnapshot.branch_id == b1.id)
        )
    ).scalar_one()
    assert count == 1


@pytest.mark.asyncio
async def test_write_daily_snapshots_new_row_for_new_day(db):
    await make_branch(db)
    await db.commit()

    await write_daily_snapshots(db, today=date(2026, 7, 11))
    inserted_next_day = await write_daily_snapshots(db, today=date(2026, 7, 12))
    assert inserted_next_day == 1

    count = (
        await db.execute(select(func.count()).select_from(ScoreSnapshot))
    ).scalar_one()
    assert count == 2


@pytest.mark.asyncio
async def test_score_snapshot_job_uses_israel_calendar_day(db):
    # sanity: app.main._run_score_snapshot_job derives `today` via
    # now.astimezone(IL_TZ).date() — exercised indirectly here by calling
    # write_daily_snapshots with an explicit Israel-local date, confirming
    # the writer itself is agnostic to timezone (caller's job).
    b1 = await make_branch(db)
    await db.commit()

    now_utc = datetime(2026, 7, 10, 22, 30, tzinfo=UTC)  # 01:30 next day in Israel (summer, UTC+3)
    from zoneinfo import ZoneInfo
    il_today = now_utc.astimezone(ZoneInfo("Asia/Jerusalem")).date()
    assert il_today == date(2026, 7, 11)

    inserted = await write_daily_snapshots(db, today=il_today)
    assert inserted == 1
    row = (
        await db.execute(select(ScoreSnapshot).where(ScoreSnapshot.branch_id == b1.id))
    ).scalar_one()
    assert row.ts == date(2026, 7, 11)
