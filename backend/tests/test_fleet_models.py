import pytest
from sqlalchemy import select

from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region


@pytest.mark.asyncio
async def test_fleet_roundtrip(db):
    branch = Branch(name="סניף רחובות", region=Region.CENTER, size=BranchSize.MEDIUM,
                    address="הרצל 1, רחובות")
    db.add(branch)
    await db.flush()
    eq = Equipment(branch_id=branch.id, system=BuildingSystem.HVAC, kind="compressor",
                   label="מדחס 1")
    db.add(eq)
    await db.flush()
    db.add(MonitoringPoint(equipment_id=eq.id, parameter="vibration_rms", unit="mm/s",
                           nominal=2.2))
    await db.commit()

    got = (await db.execute(select(Branch).where(Branch.name == "סניף רחובות"))).scalar_one()
    assert got.region == Region.CENTER
    assert got.gateway_online is True
    point = (await db.execute(select(MonitoringPoint))).scalar_one()
    assert point.parameter == "vibration_rms"


@pytest.mark.asyncio
async def test_cascade_delete_branch_removes_points(db):
    branch = Branch(name="סניף בדיקה", region=Region.NORTH, size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.flush()
    eq = Equipment(branch_id=branch.id, system=BuildingSystem.UPS, kind="ups", label="אל-פסק")
    db.add(eq)
    await db.flush()
    db.add(MonitoringPoint(equipment_id=eq.id, parameter="ups_impedance", unit="mΩ", nominal=8.0))
    await db.commit()

    await db.delete(branch)
    await db.commit()
    assert (await db.execute(select(MonitoringPoint))).scalar_one_or_none() is None
