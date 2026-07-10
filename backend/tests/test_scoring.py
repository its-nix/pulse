"""§9.1 health-score engine — worked-example fixtures are the acceptance tests."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.scoring.health import BranchScore, band, branch_scores, national_score


async def make_branch(db, size: BranchSize = BranchSize.SMALL) -> Branch:
    branch = Branch(name=f"branch-{uuid4()}", region=Region.CENTER, size=size, address="x")
    db.add(branch)
    await db.flush()
    return branch


async def make_point(db, branch: Branch, system: BuildingSystem) -> MonitoringPoint:
    eq = Equipment(branch_id=branch.id, system=system, kind="unit", label="l")
    db.add(eq)
    await db.flush()
    point = MonitoringPoint(equipment_id=eq.id, parameter="p", unit="u", nominal=1.0)
    db.add(point)
    await db.flush()
    return point


async def add_finding(
    db, point: MonitoringPoint, severity: FindingSeverity, *, closed: bool = False
) -> Finding:
    finding = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.RULE,
        severity=severity,
        closed_at=datetime.now(UTC) if closed else None,
    )
    db.add(finding)
    await db.flush()
    return finding


@pytest.mark.asyncio
async def test_no_findings_scores_100(db):
    branch = await make_branch(db)
    await db.commit()

    scores = await branch_scores(db, [branch.id])
    bs = scores[branch.id]

    assert bs.score == 100.0
    assert bs.band == "green"
    for system in BuildingSystem:
        assert bs.systems[system.value].score == 100.0
        assert bs.systems[system.value].band == "green"


@pytest.mark.asyncio
async def test_one_critical_hvac(db):
    branch = await make_branch(db)
    point = await make_point(db, branch, BuildingSystem.HVAC)
    await add_finding(db, point, FindingSeverity.CRITICAL)
    await db.commit()

    bs = (await branch_scores(db, [branch.id]))[branch.id]

    assert bs.systems["hvac"].score == 70.0
    assert bs.systems["hvac"].open_critical == 1
    assert bs.systems["electrical"].score == 100.0
    assert bs.systems["ups"].score == 100.0
    assert bs.systems["environment"].score == 100.0
    assert bs.score == 89.5
    assert bs.band == "green"


@pytest.mark.asyncio
async def test_mixed_findings(db):
    branch = await make_branch(db)
    hvac_point = await make_point(db, branch, BuildingSystem.HVAC)
    await add_finding(db, hvac_point, FindingSeverity.CRITICAL)
    await add_finding(db, hvac_point, FindingSeverity.WARNING)
    elec_point = await make_point(db, branch, BuildingSystem.ELECTRICAL)
    await add_finding(db, elec_point, FindingSeverity.TREND)
    await db.commit()

    bs = (await branch_scores(db, [branch.id]))[branch.id]

    assert bs.systems["hvac"].score == 58.0
    assert bs.systems["electrical"].score == 92.0
    assert bs.systems["ups"].score == 100.0
    assert bs.systems["environment"].score == 100.0
    assert bs.score == 83.3
    assert bs.band == "orange"


@pytest.mark.asyncio
async def test_closed_findings_do_not_deduct(db):
    branch = await make_branch(db)
    point = await make_point(db, branch, BuildingSystem.HVAC)
    await add_finding(db, point, FindingSeverity.CRITICAL, closed=True)
    await db.commit()

    bs = (await branch_scores(db, [branch.id]))[branch.id]

    assert bs.score == 100.0
    assert bs.band == "green"
    assert bs.systems["hvac"].score == 100.0
    assert bs.systems["hvac"].open_critical == 0


@pytest.mark.asyncio
async def test_deduction_floor_zero(db):
    branch = await make_branch(db)
    point = await make_point(db, branch, BuildingSystem.HVAC)
    for _ in range(4):
        await add_finding(db, point, FindingSeverity.CRITICAL)
    await db.commit()

    bs = (await branch_scores(db, [branch.id]))[branch.id]

    assert bs.systems["hvac"].score == 0.0
    assert bs.systems["hvac"].band == "red"
    assert bs.systems["hvac"].open_critical == 4


def test_national_score_size_weighted():
    scores = {
        1: BranchScore(score=100.0, band="green", systems={}),
        2: BranchScore(score=40.0, band="red", systems={}),
    }
    sizes = {1: BranchSize.SMALL, 2: BranchSize.LARGE}

    assert national_score(scores, sizes) == 55.0
    assert national_score({}, {}) == 100.0


@pytest.mark.parametrize(
    "score,expected",
    [
        (85, "green"),
        (84.99, "orange"),
        (70, "orange"),
        (69.99, "red"),
    ],
)
def test_band_boundaries(score, expected):
    assert band(score) == expected
