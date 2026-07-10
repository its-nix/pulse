from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region


async def make_point(db) -> MonitoringPoint:
    branch = Branch(
        name="סניף בדיקת ממצאים", region=Region.CENTER, size=BranchSize.SMALL, address="x"
    )
    db.add(branch)
    await db.flush()
    eq = Equipment(
        branch_id=branch.id, system=BuildingSystem.HVAC, kind="compressor", label="מדחס 1"
    )
    db.add(eq)
    await db.flush()
    point = MonitoringPoint(equipment_id=eq.id, parameter="vibration_rms", unit="mm/s", nominal=2.2)
    db.add(point)
    await db.flush()
    return point


@pytest.mark.asyncio
async def test_finding_roundtrip_and_open_filter(db):
    point = await make_point(db)
    open_f = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.RULE,
        severity=FindingSeverity.CRITICAL,
        details={"threshold": 7.1},
    )
    closed_f = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.TREND,
        severity=FindingSeverity.TREND,
        closed_at=datetime.now(UTC),
    )
    db.add_all([open_f, closed_f])
    await db.commit()

    open_rows = (
        (await db.execute(select(Finding).where(Finding.closed_at.is_(None)))).scalars().all()
    )
    assert len(open_rows) == 1
    assert open_rows[0].severity == FindingSeverity.CRITICAL
    assert open_rows[0].details["threshold"] == 7.1
    assert open_rows[0].opened_at is not None


@pytest.mark.asyncio
async def test_finding_cascade_from_point(db):
    point = await make_point(db)
    db.add(
        Finding(
            monitoring_point_id=point.id, kind=FindingKind.RULE, severity=FindingSeverity.WARNING
        )
    )
    await db.commit()
    await db.delete(point)
    await db.commit()
    assert (await db.execute(select(Finding))).scalar_one_or_none() is None
