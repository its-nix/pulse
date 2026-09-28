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


def _band_for_recipe(recipe) -> str:
    """Recompute the band a recipe drives, from the real scoring deductions."""
    ded = {
        FindingSeverity.CRITICAL: 30,
        FindingSeverity.WARNING: 12,
        FindingSeverity.TREND: 8,
    }
    weights = {
        BuildingSystem.HVAC: 0.35,
        BuildingSystem.ELECTRICAL: 0.25,
        BuildingSystem.UPS: 0.25,
        BuildingSystem.ENVIRONMENT: 0.15,
    }
    sysd: dict[BuildingSystem, int] = {}
    for system, severity in recipe:
        sysd[system] = sysd.get(system, 0) + ded[severity]
    score = 100 - sum(weights[s] * min(100, d) for s, d in sysd.items())
    return band(score)


def test_recipe_for_is_deterministic_and_hits_target_split():
    """The pure assignment: same id -> same recipe, and a contiguous id range
    splits ~88/8/4 green/orange/red (mostly green) regardless of the starting
    id — 200 contiguous ids == exactly 8 full cycles of the 25-bucket wheel."""
    for base in (1, 141, 5000):
        bands: dict[str, int] = {"green": 0, "orange": 0, "red": 0}
        for offset in range(200):
            recipe = _recipe_for(base + offset)
            # Deterministic: identical call, identical result.
            assert recipe == _recipe_for(base + offset)
            if recipe is None:
                bands["green"] += 1
                continue
            bands[_band_for_recipe(recipe)] += 1
        # 8 cycles * (22 green [21 empty + 1 light trend], 2 orange, 1 red).
        assert bands["green"] == 176  # 88%
        assert bands["orange"] == 16  # 8%
        assert bands["red"] == 8  # 4%
        # Mostly green, meaningful orange, a small red tail.
        assert bands["green"] > bands["orange"] > bands["red"] > 0


def test_total_open_findings_is_bounded():
    """The whole point of the re-tune: the seeder can't balloon the alert feed.
    Over a full 200-branch fleet the total findings it would open stays well
    under ~120 (the old cut opened ~235), so once materialized the alert feed
    is a short watch-list, not a wall of red."""
    total = sum(len(_recipe_for(i) or []) for i in range(1, 201))
    assert total < 120
    # And it isn't accidentally near-empty either — variance must still be
    # visible across the fleet.
    assert total > 20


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


@pytest.mark.asyncio
async def test_seed_is_off_when_the_simulator_is_off(db, monkeypatch):
    """A pilot instance runs with the simulator off and real branches fed by
    ingest. Synthetic findings seeded there would read as real evidence."""
    from app.demo import variance as variance_module

    monkeypatch.setattr(variance_module.settings, "simulator_enabled", False)
    await make_fleet(db, 40)

    created = await seed_fleet_variance(db)
    assert created == 0
    assert await _open_finding_count(db) == 0


@pytest.mark.asyncio
async def test_seed_never_touches_a_branch_with_ingest_points(db):
    """Even on a simulator instance (e.g. a labelled replay branch on the public
    demo), a branch with any replay/device point gets no synthetic findings."""
    from app.models.fleet import PointSource

    branches = await make_fleet(db, 40)
    ingest_branch_ids = set()
    # Every other branch, not the first half: the recipe is `id % 25`, and 20
    # consecutive sim-only ids can miss every non-green residue (21-24) and
    # seed nothing, depending on where the id sequence stands. Alternate ids
    # always hit one.
    for branch, source in zip(
        branches[0::2], [PointSource.REPLAY, PointSource.DEVICE] * 10, strict=True
    ):
        eq = Equipment(
            branch_id=branch.id, system=BuildingSystem.ELECTRICAL, kind="panel", label="ingest"
        )
        db.add(eq)
        await db.flush()
        db.add(
            MonitoringPoint(
                equipment_id=eq.id,
                parameter="current",
                unit="A",
                nominal=10.0,
                source=source.value,
            )
        )
        ingest_branch_ids.add(branch.id)
    await db.commit()

    created = await seed_fleet_variance(db)
    assert created > 0  # the sim-only half still gets its variance
    touched = set(
        (
            await db.execute(
                select(Equipment.branch_id)
                .join(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
                .join(Finding, Finding.monitoring_point_id == MonitoringPoint.id)
                .where(Finding.closed_at.is_(None))
            )
        ).scalars()
    )
    assert touched.isdisjoint(ingest_branch_ids)
