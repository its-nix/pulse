"""National overview aggregate API tests (Plan 3 Task 3, PRD §3.3; Plan 5 Task 4 alert feed;
Plan 6 Task 4 realized-savings KPI).
"""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.core.security import hash_password, new_totp_secret
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BuildingSystem, Equipment, MonitoringPoint
from app.models.user import Role, User
from app.models.workorder import (
    Assignee,
    AssigneeKind,
    Discipline,
    WorkOrder,
    WorkOrderStatus,
    WorkOrderType,
)
from app.scoring.savings import order_savings
from app.simulator.build import persist_fleet
from tests.helpers import login_as

BASE_NOW = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
IL_TZ = ZoneInfo("Asia/Jerusalem")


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


# --- realized_savings_ils KPI (Plan 6 Task 4) ----------------------------------


async def _make_user_id(db) -> int:
    user = User(
        username="creator-savings", password_hash=hash_password("x"),
        totp_secret=new_totp_secret(), role=Role.NATIONAL_MANAGER, region=None,
        display_name="יוצר",
    )
    db.add(user)
    await db.flush()
    return user.id


async def _make_assignee(db, region) -> Assignee:
    a = Assignee(
        name="קבלן", kind=AssigneeKind.CONTRACTOR,
        disciplines=[Discipline.HVAC.value], regions=[region.value],
    )
    db.add(a)
    await db.flush()
    return a


async def _make_closed_ai_work_order(
    db, branch: Branch, point: MonitoringPoint, assignee: Assignee, user_id: int, *,
    severity: AlertSeverity, closed_at: datetime,
) -> WorkOrder:
    alert = await _make_alert(
        db, branch, point, opened_at=closed_at - timedelta(hours=1), severity=severity
    )
    wo = WorkOrder(
        branch_id=branch.id, day=closed_at.date(), discipline=Discipline.HVAC,
        type=WorkOrderType.AI, status=WorkOrderStatus.DONE,
        window_start=closed_at.time(), window_end=closed_at.time(), duration_est_min=120,
        assignee_id=assignee.id, alert_id=alert.id, created_by=user_id, closed_at=closed_at,
    )
    db.add(wo)
    await db.flush()
    return wo


@pytest.mark.asyncio
async def test_overview_realized_savings_sums_closed_ai_orders_this_month(client, db):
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
    assignee = await _make_assignee(db, branch.region)
    user_id = await _make_user_id(db)

    now = datetime.now(UTC)
    await _make_closed_ai_work_order(
        db, branch, point, assignee, user_id, severity=AlertSeverity.CRITICAL, closed_at=now
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/overview")).json()

    assert body["kpis"]["realized_savings_ils"] == order_savings(AlertSeverity.CRITICAL)


@pytest.mark.asyncio
async def test_overview_realized_savings_excludes_last_month_closure(client, db):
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
    assignee = await _make_assignee(db, branch.region)
    user_id = await _make_user_id(db)

    now_il = datetime.now(UTC).astimezone(IL_TZ)
    month_start_il = datetime(now_il.year, now_il.month, 1, tzinfo=IL_TZ)
    last_month_closed_at = (month_start_il - timedelta(days=1)).astimezone(UTC)
    await _make_closed_ai_work_order(
        db, branch, point, assignee, user_id, severity=AlertSeverity.CRITICAL,
        closed_at=last_month_closed_at,
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/overview")).json()

    assert body["kpis"]["realized_savings_ils"] == 0


@pytest.mark.asyncio
async def test_overview_realized_savings_scoped_to_region(client, db):
    await persist_fleet(db, seed=1)
    stmt = (
        select(Branch, MonitoringPoint)
        .join(Equipment, Equipment.branch_id == Branch.id)
        .join(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
        .where(Equipment.system == BuildingSystem.HVAC)
        .order_by(Branch.id, MonitoringPoint.id)
    )
    rows = (await db.execute(stmt)).all()
    north_row = next(r for r in rows if r.Branch.region.value == "צפון")
    other_row = next(r for r in rows if r.Branch.region.value != "צפון")

    north_assignee = await _make_assignee(db, north_row.Branch.region)
    other_assignee = await _make_assignee(db, other_row.Branch.region)
    user_id = await _make_user_id(db)

    now = datetime.now(UTC)
    await _make_closed_ai_work_order(
        db, north_row.Branch, north_row.MonitoringPoint, north_assignee, user_id,
        severity=AlertSeverity.WARNING, closed_at=now,
    )
    await _make_closed_ai_work_order(
        db, other_row.Branch, other_row.MonitoringPoint, other_assignee, user_id,
        severity=AlertSeverity.CRITICAL, closed_at=now,
    )
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון")
    body = (await client.get("/api/overview")).json()

    assert body["kpis"]["realized_savings_ils"] == order_savings(AlertSeverity.WARNING)
