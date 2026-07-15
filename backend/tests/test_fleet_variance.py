"""Deterministic fleet health-variance seeder (`app.demo.variance`): seeds
open findings of varying severity across a deterministic slice of branches so
the fleet score distribution spans green/orange/red instead of a flat 100%.
"""

from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.demo.variance import _recipe_for, seed_fleet_variance
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import (
    Branch,
    BranchSize,
    BuildingSystem,
    Equipment,
    MonitoringPoint,
    Region,
)
from app.scoring.health import band, branch_scores

# One equipment of every system, mirroring the real topology so any recipe's
# (system, severity) target resolves to a real monitoring point.
_EQUIPMENT: list[tuple[BuildingSystem, str, list[tuple[str, float]]]] = [
    (BuildingSystem.HVAC, "compressor", [("vibration_rms", 2.2)]),
    (BuildingSystem.ELECTRICAL, "panel", [("panel_temp", 45.0)]),
    (BuildingSystem.UPS, "ups", [("ups_impedance", 8.0)]),
    (BuildingSystem.ENVIRONMENT, "comms_room", [("comms_temp", 22.0)]),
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


async def _open_finding_count(db) -> int:
    return (
        await db.execute(
            select(func.count()).select_from(Finding).where(Finding.closed_at.is_(None))
        )
    ).scalar_one()


def test_recipe_for_is_deterministic_and_hits_target_split():
    """The pure assignment: same id -> same recipe, and a contiguous id range
    splits ~60/25/15 green/orange/red regardless of the starting id."""
    for base in (1, 141, 5000):
        bands: dict[str, int] = {"green": 0, "orange": 0, "red": 0}
        for offset in range(200):
            recipe = _recipe_for(base + offset)
            # Deterministic: identical call, identical result.
            assert recipe == _recipe_for(base + offset)
            if recipe is None:
                bands["green"] += 1
                continue
            # Recompute the band the recipe drives, from the real deductions.
            sysd: dict[BuildingSystem, int] = {}
            ded = {
                FindingSeverity.CRITICAL: 30,
                FindingSeverity.WARNING: 12,
                FindingSeverity.TREND: 8,
            }
            for system, severity in recipe:
                sysd[system] = sysd.get(system, 0) + ded[severity]
            weights = {
                BuildingSystem.HVAC: 0.35,
                BuildingSystem.ELECTRICAL: 0.25,
                BuildingSystem.UPS: 0.25,
                BuildingSystem.ENVIRONMENT: 0.15,
            }
            score = 100 - sum(weights[s] * min(100, d) for s, d in sysd.items())
            bands[band(score)] += 1
        # 200 contiguous ids -> exactly 10 full cycles of the 20-bucket wheel.
        assert bands["green"] == 120  # 60%
        assert bands["orange"] == 50  # 25%
        assert bands["red"] == 30  # 15%


@pytest.mark.asyncio
async def test_seed_spreads_score_distribution_across_bands(db):
    await make_fleet(db, 60)

    created = await seed_fleet_variance(db)
    assert created > 0

    scores = await branch_scores(db)
    bands = {"green": 0, "orange": 0, "red": 0}
    for bs in scores.values():
        bands[bs.band] += 1

    # The whole point: not a flat wall of green.
    assert bands["green"] > 0
    assert bands["orange"] > 0, bands
    assert bands["red"] > 0, bands
    # Green stays the majority (healthy fleet), but orange+red are meaningful.
    assert bands["green"] > bands["orange"] + bands["red"]
    assert bands["orange"] > bands["red"]

    # kind is derived correctly: trend severity -> trend kind, else rule.
    rows = (await db.execute(select(Finding.kind, Finding.severity))).all()
    for kind, severity in rows:
        if severity == FindingSeverity.TREND:
            assert kind == FindingKind.TREND
        else:
            assert kind == FindingKind.RULE


@pytest.mark.asyncio
async def test_seed_skips_branches_with_existing_findings(db):
    branches = await make_fleet(db, 40)
    # Pick a branch the seeder WOULD otherwise touch (an orange/red bucket) and
    # give it a pre-existing open finding.
    target = next(b for b in branches if _recipe_for(b.id) is not None)
    point_id = (
        await db.execute(
            select(MonitoringPoint.id)
            .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
            .where(Equipment.branch_id == target.id)
            .limit(1)
        )
    ).scalar_one()
    db.add(
        Finding(
            monitoring_point_id=point_id,
            kind=FindingKind.RULE,
            severity=FindingSeverity.WARNING,
            details={"source": "manual"},
        )
    )
    await db.commit()

    await seed_fleet_variance(db)

    # The pre-existing branch was left untouched: still exactly its one finding.
    target_open = (
        await db.execute(
            select(func.count())
            .select_from(Finding)
            .join(MonitoringPoint, Finding.monitoring_point_id == MonitoringPoint.id)
            .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
            .where(Equipment.branch_id == target.id, Finding.closed_at.is_(None))
        )
    ).scalar_one()
    assert target_open == 1


@pytest.mark.asyncio
async def test_seed_is_idempotent(db):
    await make_fleet(db, 40)

    first = await seed_fleet_variance(db)
    assert first > 0
    after_first = await _open_finding_count(db)

    # A second run touches only branches with no open finding -> nothing left.
    second = await seed_fleet_variance(db)
    assert second == 0
    assert await _open_finding_count(db) == after_first


@pytest.mark.asyncio
async def test_seed_respects_disabled_flag(db, monkeypatch):
    from app.demo import variance as variance_module

    monkeypatch.setattr(variance_module.settings, "demo_variance", False)
    await make_fleet(db, 40)

    created = await seed_fleet_variance(db)
    assert created == 0
    assert await _open_finding_count(db) == 0
