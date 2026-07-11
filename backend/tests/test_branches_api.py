"""Region-scoped branches read API (spec §7.4 / rbac.region_filter)."""

import pytest
from sqlalchemy import select

from app.models.fleet import Branch, Equipment, MonitoringPoint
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
    }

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
