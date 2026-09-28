"""Region-scoped branches read API (spec §7.4 / rbac.region_filter)."""

from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.fleet import (
    Branch,
    BranchSize,
    BuildingSystem,
    Equipment,
    MonitoringPoint,
    PointSource,
    Region,
)
from app.models.user import Role
from app.simulator.build import persist_fleet
from tests.helpers import login_as


async def _all_branch_ids(db):
    rows = (await db.execute(select(Branch.id, Branch.region))).all()
    return [{"id": r.id, "region": r.region} for r in rows]


@pytest.mark.asyncio
async def test_national_sees_all_regional_sees_region(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.NATIONAL_MANAGER)
    all_branches = (await client.get("/api/branches")).json()
    assert len(all_branches) == 200

    await client.post("/api/auth/logout")
    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון", username="dana")
    north = (await client.get("/api/branches")).json()
    assert len(north) == 46
    assert all(b["region"] == "צפון" for b in north)


@pytest.mark.asyncio
async def test_regional_cannot_read_other_region_points(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון", username="dana")
    branches = (await client.get("/api/branches")).json()
    other = [b for b in (await _all_branch_ids(db)) if b["region"] != "צפון"][0]
    resp = await client.get(f"/api/branches/{other['id']}/points")
    assert resp.status_code == 404
    ok = await client.get(f"/api/branches/{branches[0]['id']}/points")
    assert ok.status_code == 200
    points = ok.json()
    assert len(points) > 0
    assert set(points[0].keys()) == {
        "id", "parameter", "unit", "nominal", "equipment_id", "equipment_label", "system",
        "source",
    }
    assert points[0]["source"] == "sim"

    equipment_by_point = dict(
        (
            await db.execute(
                select(MonitoringPoint.id, MonitoringPoint.equipment_id).where(
                    MonitoringPoint.equipment_id.in_(
                        select(Equipment.id).where(Equipment.branch_id == branches[0]["id"])
                    )
                )
            )
        ).all()
    )
    for point in points:
        assert point["equipment_id"] == equipment_by_point[point["id"]]


@pytest.mark.asyncio
async def test_branches_anonymous_401(client):
    assert (await client.get("/api/branches")).status_code == 401


@pytest.mark.asyncio
async def test_branch_points_anonymous_401(client):
    assert (await client.get("/api/branches/1/points")).status_code == 401


@pytest.mark.asyncio
async def test_branch_data_mode_is_derived_from_point_provenance(client, db):
    """Ingestion spec §5: `simulated` / `replay` / `live` / `mixed`, so the UI
    can badge any branch whose data is not live."""

    async def branch_with(*sources: PointSource) -> int:
        branch = Branch(
            name=f"b-{uuid4()}", region=Region.CENTER, size=BranchSize.SMALL, address="x"
        )
        db.add(branch)
        await db.flush()
        eq = Equipment(branch_id=branch.id, system=BuildingSystem.HVAC, kind="c", label="x")
        db.add(eq)
        await db.flush()
        for src in sources:
            db.add(
                MonitoringPoint(
                    equipment_id=eq.id, parameter="vibration_rms", unit="mm/s", nominal=2.2,
                    source=src,
                )
            )
        await db.commit()
        return branch.id

    expected = {
        await branch_with(PointSource.SIM, PointSource.SIM): "simulated",
        await branch_with(PointSource.REPLAY): "replay",
        await branch_with(PointSource.DEVICE, PointSource.DEVICE): "live",
        await branch_with(PointSource.SIM, PointSource.DEVICE): "mixed",
        await branch_with(): "simulated",
    }
    await login_as(client, db, Role.NATIONAL_MANAGER)
    got = {b["id"]: b["data_mode"] for b in (await client.get("/api/branches")).json()}
    assert got == expected
