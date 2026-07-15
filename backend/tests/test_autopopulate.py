"""Startup demo auto-populate (`app.demo.autopopulate`): a fresh fleet is
healthy at rest, so `autopopulate_demo` spreads a curated set of real
storylines across distinct branches and runs the real engine passes so
findings, alerts and AI-insight cards exist immediately.
"""

from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.demo.autopopulate import autopopulate_demo
from app.engine.seed_thresholds import seed_if_empty
from app.models.alert import Alert
from app.models.finding import Finding
from app.models.fleet import (
    Branch,
    BranchSize,
    BuildingSystem,
    Equipment,
    MonitoringPoint,
    Region,
)
from app.models.insight import InsightCard, InsightCategory
from app.models.scenario import ScenarioRun
from app.models.user import Role, User

# Each branch carries one equipment of every system a plan storyline needs,
# with the parameter that storyline's curve drives (mirrors the real
# topology, which puts all four systems in every branch).
_EQUIPMENT: list[tuple[BuildingSystem, str, list[tuple[str, float]]]] = [
    (BuildingSystem.HVAC, "compressor", [("vibration_rms", 2.2)]),
    (BuildingSystem.ELECTRICAL, "panel", [("panel_temp", 45.0)]),
    (BuildingSystem.UPS, "ups", [("ups_impedance", 8.0)]),
    (BuildingSystem.ENVIRONMENT, "comms_room", [("comms_temp", 22.0), ("comms_humidity", 55.0)]),
]


async def make_fleet(db, n: int) -> list[Branch]:
    branches: list[Branch] = []
    regions = list(Region)
    for i in range(n):
        branch = Branch(
            name=f"branch-{uuid4()}",
            region=regions[i % len(regions)],
            size=BranchSize.MEDIUM,
            address="x",
        )
        db.add(branch)
        await db.flush()
        for system, kind, points in _EQUIPMENT:
            eq = Equipment(branch_id=branch.id, system=system, kind=kind, label=kind)
            db.add(eq)
            await db.flush()
            for parameter, nominal in points:
                db.add(
                    MonitoringPoint(
                        equipment_id=eq.id, parameter=parameter, unit="u", nominal=nominal
                    )
                )
        branches.append(branch)
    await db.commit()
    return branches


async def make_manager(db) -> User:
    user = User(
        username=f"mgr-{uuid4()}",
        password_hash="x",
        totp_secret="s",
        role=Role.NATIONAL_MANAGER,
        display_name="מנהל",
    )
    db.add(user)
    await db.commit()
    return user


async def _open_finding_count(db) -> int:
    return (
        await db.execute(
            select(func.count()).select_from(Finding).where(Finding.closed_at.is_(None))
        )
    ).scalar_one()


@pytest.mark.asyncio
async def test_autopopulate_spreads_scenarios_and_generates_insights(db):
    await seed_if_empty(db)
    await make_fleet(db, 12)
    await make_manager(db)

    triggered = await autopopulate_demo(db)
    assert triggered == 11  # the curated plan's total

    # N active findings across M distinct branches.
    n_findings = await _open_finding_count(db)
    assert 10 <= n_findings <= 15, n_findings

    open_alerts = (
        await db.execute(select(func.count()).select_from(Alert).where(Alert.closed_at.is_(None)))
    ).scalar_one()
    assert open_alerts >= 10

    distinct_branches = (
        await db.execute(select(func.count(func.distinct(Alert.branch_id))))
    ).scalar_one()
    assert distinct_branches > 1
    assert distinct_branches >= 8  # scenarios landed on many distinct branches

    # Cross-branch clusters produce AI-insight cards, including a fleet_trend
    # (the same degradation parameter trending in >= 2 branches).
    cards = (await db.execute(select(InsightCard))).scalars().all()
    assert len(cards) >= 1
    categories = {c.category for c in cards}
    assert InsightCategory.FLEET_TREND in categories


@pytest.mark.asyncio
async def test_autopopulate_is_idempotent(db):
    await seed_if_empty(db)
    await make_fleet(db, 12)
    await make_manager(db)

    first = await autopopulate_demo(db)
    assert first == 11
    findings_after_first = await _open_finding_count(db)
    runs_after_first = (
        await db.execute(select(func.count()).select_from(ScenarioRun))
    ).scalar_one()

    # A restart on an already-populated DB must be a strict no-op.
    second = await autopopulate_demo(db)
    assert second == 0
    assert await _open_finding_count(db) == findings_after_first
    assert (
        await db.execute(select(func.count()).select_from(ScenarioRun))
    ).scalar_one() == runs_after_first


@pytest.mark.asyncio
async def test_autopopulate_respects_disabled_flag(db, monkeypatch):
    from app.demo import autopopulate as autopopulate_module

    monkeypatch.setattr(autopopulate_module.settings, "demo_autopopulate", False)

    await seed_if_empty(db)
    await make_fleet(db, 12)
    await make_manager(db)

    triggered = await autopopulate_demo(db)
    assert triggered == 0
    assert await _open_finding_count(db) == 0
    assert (
        await db.execute(select(func.count()).select_from(ScenarioRun))
    ).scalar_one() == 0


@pytest.mark.asyncio
async def test_autopopulate_no_op_without_users(db):
    """No user to attribute scenario runs to -> populate is skipped gracefully."""
    await seed_if_empty(db)
    await make_fleet(db, 12)

    triggered = await autopopulate_demo(db)
    assert triggered == 0
    assert await _open_finding_count(db) == 0
