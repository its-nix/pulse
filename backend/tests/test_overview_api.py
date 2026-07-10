"""National overview aggregate API tests (Plan 3 Task 3, PRD §3.3; Plan 5 Task 4 alert feed)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BuildingSystem, Equipment, MonitoringPoint
from app.models.user import Role
from app.simulator.build import persist_fleet
from tests.helpers import login_as

BASE_NOW = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)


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


async def _make_alert(
    db,
    branch: Branch,
    point: MonitoringPoint,
    *,
    opened_at: datetime,
    status: AlertStatus = AlertStatus.OPEN,
    title: str = "עליית רעידות במדחס — חריגה מסף",
    severity: AlertSeverity = AlertSeverity.WARNING,
) -> Alert:
    finding = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.RULE,
        severity=FindingSeverity.WARNING,
        details={"rule": "vibration_rms", "parameter": "vibration_rms"},
        opened_at=opened_at,
    )
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id,
        branch_id=branch.id,
        equipment_id=point.equipment_id,
        severity=severity,
        status=status,
        title=title,
        narration_source="template",
        repeat_count=1,
        opened_at=opened_at,
        last_seen_at=opened_at,
        closed_at=opened_at if status == AlertStatus.CLOSED else None,
    )
    db.add(alert)
    await db.flush()
    return alert


@pytest.mark.asyncio
async def test_recent_alerts_shape_and_ordering(client, db):
    await persist_fleet(db, seed=1)
    stmt = (
        select(Branch, MonitoringPoint)
        .join(Equipment, Equipment.branch_id == Branch.id)
        .join(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
        .order_by(Branch.id, MonitoringPoint.id)
        .limit(1)
    )
    branch, point = (await db.execute(stmt)).first()

    older = await _make_alert(db, branch, point, opened_at=BASE_NOW)
    newer = await _make_alert(db, branch, point, opened_at=BASE_NOW + timedelta(minutes=5))
    # closed alerts must not appear in the feed
    await _make_alert(
        db, branch, point, opened_at=BASE_NOW + timedelta(minutes=10), status=AlertStatus.CLOSED
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/overview")).json()

    assert len(body["recent_alerts"]) == 2
    assert [a["id"] for a in body["recent_alerts"]] == [newer.id, older.id]
    first = body["recent_alerts"][0]
    assert set(first.keys()) == {"id", "branch_name", "title", "severity", "opened_at"}
    assert first["branch_name"] == branch.name
    assert first["title"] == "עליית רעידות במדחס — חריגה מסף"
    assert first["severity"] == "warning"


@pytest.mark.asyncio
async def test_recent_alerts_capped_at_four(client, db):
    await persist_fleet(db, seed=1)
    stmt = (
        select(Branch, MonitoringPoint)
        .join(Equipment, Equipment.branch_id == Branch.id)
        .join(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
        .order_by(Branch.id, MonitoringPoint.id)
        .limit(1)
    )
    branch, point = (await db.execute(stmt)).first()
    for i in range(6):
        await _make_alert(db, branch, point, opened_at=BASE_NOW + timedelta(minutes=i))
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/overview")).json()

    assert len(body["recent_alerts"]) == 4


@pytest.mark.asyncio
async def test_recent_alerts_scoped_to_region(client, db):
    await persist_fleet(db, seed=1)
    stmt = (
        select(Branch, MonitoringPoint)
        .join(Equipment, Equipment.branch_id == Branch.id)
        .join(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
        .order_by(Branch.id, MonitoringPoint.id)
    )
    rows = (await db.execute(stmt)).all()
    north_row = next(r for r in rows if r.Branch.region.value == "צפון")
    other_row = next(r for r in rows if r.Branch.region.value != "צפון")

    await _make_alert(db, north_row.Branch, north_row.MonitoringPoint, opened_at=BASE_NOW)
    await _make_alert(db, other_row.Branch, other_row.MonitoringPoint, opened_at=BASE_NOW)
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון")
    body = (await client.get("/api/overview")).json()

    assert len(body["recent_alerts"]) == 1
    assert body["recent_alerts"][0]["branch_name"] == north_row.Branch.name
