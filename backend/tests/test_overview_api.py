"""National overview aggregate API tests (Plan 3 Task 3, PRD §3.3)."""

import pytest
from sqlalchemy import select

from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BuildingSystem, Equipment, MonitoringPoint
from app.models.user import Role
from app.simulator.build import persist_fleet
from tests.helpers import login_as


@pytest.mark.asyncio
async def test_national_overview_all_regions_all_branches(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.NATIONAL_MANAGER)

    resp = await client.get("/api/overview")
    assert resp.status_code == 200
    body = resp.json()

    assert [r["region"] for r in body["regions"]] == [
        "צפון",
        "מרכז",
        "שפלה ודרום",
        "ירושלים",
    ]
    assert sum(len(r["branches"]) for r in body["regions"]) == 200

    kpis = body["kpis"]
    assert kpis["national_score"] == 100.0
    assert kpis["national_band"] == "green"
    assert kpis["open_critical"] == 0
    assert kpis["open_warning"] == 0
    assert kpis["gateways_online"] == 200
    assert kpis["gateways_total"] == 200
    assert kpis["realized_savings_ils"] == 0

    assert len(body["priority_branches"]) == 4
    assert all(pb["score"] == 100.0 for pb in body["priority_branches"])

    assert body["recent_alerts"] == []


@pytest.mark.asyncio
async def test_overview_reflects_critical_finding(client, db):
    await persist_fleet(db, seed=1)

    stmt = (
        select(Branch, MonitoringPoint)
        .join(Equipment, Equipment.branch_id == Branch.id)
        .join(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
        .where(Equipment.system == BuildingSystem.HVAC)
        .order_by(Branch.id, MonitoringPoint.id)
        .limit(1)
    )
    branch, point = (await db.execute(stmt)).first()
    db.add(
        Finding(
            monitoring_point_id=point.id,
            kind=FindingKind.RULE,
            severity=FindingSeverity.CRITICAL,
            closed_at=None,
        )
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/overview")).json()

    assert body["kpis"]["open_critical"] == 1
    assert body["priority_branches"][0]["id"] == branch.id
    assert body["priority_branches"][0]["score"] == 89.5
    assert body["priority_branches"][0]["band"] == "green"

    region_entry = next(r for r in body["regions"] if r["region"] == branch.region.value)
    scored_branch = next(b for b in region_entry["branches"] if b["id"] == branch.id)
    assert scored_branch["score"] == 89.5
    assert scored_branch["score"] < 100.0


@pytest.mark.asyncio
async def test_regional_manager_scoped_overview(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון")

    body = (await client.get("/api/overview")).json()

    assert len(body["regions"]) == 1
    assert body["regions"][0]["region"] == "צפון"
    assert len(body["regions"][0]["branches"]) == 46
    assert body["kpis"]["gateways_total"] == 46


@pytest.mark.asyncio
async def test_overview_gateway_offline_reflected(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.NATIONAL_MANAGER)

    baseline = (await client.get("/api/overview")).json()
    online_before = baseline["kpis"]["gateways_online"]

    branch_id = baseline["regions"][0]["branches"][0]["id"]
    branch = await db.get(Branch, branch_id)
    branch.gateway_online = False
    await db.commit()

    updated = (await client.get("/api/overview")).json()
    assert updated["kpis"]["gateways_online"] == online_before - 1


@pytest.mark.asyncio
async def test_overview_anonymous_401(client):
    assert (await client.get("/api/overview")).status_code == 401
