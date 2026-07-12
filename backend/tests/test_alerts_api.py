"""Alerts-center API tests (Plan 5 Task 6): filters, scoping, ack, mute, badge, outbox."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.audit import AuditLog
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.notification import OutboxMessage
from app.models.user import Role, User
from tests.helpers import login_as

BASE_NOW = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)


async def make_branch(db, region: Region = Region.CENTER) -> Branch:
    branch = Branch(name=f"branch-{id(object())}-{region}", region=region,
                     size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.flush()
    return branch


async def make_equipment(db, branch: Branch) -> Equipment:
    eq = Equipment(branch_id=branch.id, system=BuildingSystem.ELECTRICAL, kind="panel",
                    label="לוח 1", baseline={})
    db.add(eq)
    await db.flush()
    return eq


async def make_alert(
    db,
    branch: Branch,
    equipment: Equipment,
    *,
    severity: AlertSeverity = AlertSeverity.WARNING,
    status: AlertStatus = AlertStatus.OPEN,
    opened_at: datetime = BASE_NOW,
) -> Alert:
    point = MonitoringPoint(equipment_id=equipment.id, parameter="vibration_rms",
                             unit="mm/s", nominal=1.0)
    db.add(point)
    await db.flush()
    finding = Finding(
        monitoring_point_id=point.id, kind=FindingKind.RULE, severity=FindingSeverity.WARNING,
        details={"rule": "vibration_rms", "parameter": "vibration_rms"}, opened_at=opened_at,
    )
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id, branch_id=branch.id, equipment_id=equipment.id,
        severity=severity, status=status, title="עליית רעידות במדחס — חריגה מסף",
        narration_source="template", repeat_count=1, opened_at=opened_at,
        last_seen_at=opened_at, closed_at=opened_at if status == AlertStatus.CLOSED else None,
    )
    db.add(alert)
    await db.flush()
    return alert


# --- filters -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_default_filter_is_open_only(client, db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    open_alert = await make_alert(db, branch, eq, status=AlertStatus.OPEN)
    await make_alert(db, branch, eq, status=AlertStatus.CLOSED)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get("/api/alerts")
    assert resp.status_code == 200
    body = resp.json()
    assert [a["id"] for a in body["items"]] == [open_alert.id]
    assert body["total"] == 1


@pytest.mark.asyncio
async def test_filter_all_includes_closed(client, db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    await make_alert(db, branch, eq, status=AlertStatus.OPEN, opened_at=BASE_NOW)
    await make_alert(
        db, branch, eq, status=AlertStatus.CLOSED, opened_at=BASE_NOW - timedelta(minutes=5)
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/alerts?filter=all")).json()
    assert len(body["items"]) == 2
    assert body["total"] == 2


@pytest.mark.asyncio
async def test_open_filter_includes_service_call_created(client, db):
    """Plan 6 final review I-1: a service-called alert must stay visible in
    the default/"open" list (it's a *displayed* lifecycle stage, PRD table
    6 "קריאה נפתחה (משויכת)"), not vanish on the next refetch."""
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    open_alert = await make_alert(db, branch, eq, status=AlertStatus.OPEN)
    service_called = await make_alert(db, branch, eq, status=AlertStatus.SERVICE_CALL_CREATED)
    await make_alert(db, branch, eq, status=AlertStatus.CLOSED)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/alerts")).json()
    assert {a["id"] for a in body["items"]} == {open_alert.id, service_called.id}
    assert body["total"] == 2


@pytest.mark.asyncio
async def test_severity_filter_implies_open(client, db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    open_critical = await make_alert(
        db, branch, eq, severity=AlertSeverity.CRITICAL, status=AlertStatus.OPEN
    )
    await make_alert(
        db, branch, eq, severity=AlertSeverity.CRITICAL, status=AlertStatus.CLOSED
    )
    await make_alert(db, branch, eq, severity=AlertSeverity.WARNING, status=AlertStatus.OPEN)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/alerts?filter=critical")).json()
    assert [a["id"] for a in body["items"]] == [open_critical.id]
    assert all(a["status"] == "open" for a in body["items"])
    assert body["total"] == 1


@pytest.mark.asyncio
async def test_severity_filter_includes_service_call_created(client, db):
    """Plan 6 final review I-1: severity chips imply the "open queue" scope,
    which — like the bare `filter=open` — now includes service_call_created
    alongside status==open."""
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    open_critical = await make_alert(
        db, branch, eq, severity=AlertSeverity.CRITICAL, status=AlertStatus.OPEN
    )
    serviced_critical = await make_alert(
        db, branch, eq, severity=AlertSeverity.CRITICAL, status=AlertStatus.SERVICE_CALL_CREATED
    )
    await make_alert(
        db, branch, eq, severity=AlertSeverity.CRITICAL, status=AlertStatus.CLOSED
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/alerts?filter=critical")).json()
    assert {a["id"] for a in body["items"]} == {open_critical.id, serviced_critical.id}
    assert body["total"] == 2


@pytest.mark.asyncio
async def test_alerts_shape_and_ordering(client, db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    older = await make_alert(db, branch, eq, opened_at=BASE_NOW)
    newer = await make_alert(db, branch, eq, opened_at=BASE_NOW + timedelta(minutes=5))
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/alerts?filter=all")).json()
    assert [a["id"] for a in body["items"]] == [newer.id, older.id]
    assert body["total"] == 2
    item = body["items"][0]
    assert set(item.keys()) == {
        "id", "branch_id", "branch_name", "title", "severity", "status", "explanation",
        "recommended_action", "repeat_count", "opened_at", "last_seen_at", "acknowledged_at",
        "equipment_label", "system", "is_new",
    }
    assert item["branch_id"] == branch.id
    assert item["equipment_label"] == "לוח 1"
    assert item["system"] == "electrical"


@pytest.mark.asyncio
async def test_is_new_flag(client, db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    now = datetime.now(UTC)
    fresh = await make_alert(db, branch, eq, opened_at=now)
    stale = await make_alert(db, branch, eq, opened_at=now - timedelta(minutes=5))
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/alerts?filter=all")).json()
    by_id = {a["id"]: a for a in body["items"]}
    assert by_id[fresh.id]["is_new"] is True
    assert by_id[stale.id]["is_new"] is False


# --- pagination (Plan 6 Task 5) --------------------------------------------------


@pytest.mark.asyncio
async def test_pagination_default_limit_and_total(client, db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    for i in range(55):
        await make_alert(db, branch, eq, opened_at=BASE_NOW + timedelta(minutes=i))
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/alerts?filter=all")).json()
    assert len(body["items"]) == 50  # default limit
    assert body["total"] == 55


@pytest.mark.asyncio
async def test_pagination_limit_and_offset_walk_the_full_set(client, db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    alerts = [
        await make_alert(db, branch, eq, opened_at=BASE_NOW + timedelta(minutes=i))
        for i in range(5)
    ]
    await db.commit()
    # newest first (opened_at desc), matching the endpoint's ordering
    expected_ids = [a.id for a in reversed(alerts)]

    await login_as(client, db, Role.NATIONAL_MANAGER)
    page1 = (await client.get("/api/alerts?filter=all&limit=2&offset=0")).json()
    page2 = (await client.get("/api/alerts?filter=all&limit=2&offset=2")).json()
    page3 = (await client.get("/api/alerts?filter=all&limit=2&offset=4")).json()

    assert [a["id"] for a in page1["items"]] == expected_ids[0:2]
    assert [a["id"] for a in page2["items"]] == expected_ids[2:4]
    assert [a["id"] for a in page3["items"]] == expected_ids[4:5]
    assert page1["total"] == page2["total"] == page3["total"] == 5


@pytest.mark.asyncio
async def test_pagination_limit_over_max_is_422(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get("/api/alerts?limit=201")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_pagination_negative_offset_is_422(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get("/api/alerts?offset=-1")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_pagination_total_reflects_filtered_scope_not_page(client, db):
    """`total` must count the SAME filtered scope as `items` — a severity
    filter narrows both together, not just the page."""
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    await make_alert(db, branch, eq, severity=AlertSeverity.CRITICAL, status=AlertStatus.OPEN)
    await make_alert(db, branch, eq, severity=AlertSeverity.WARNING, status=AlertStatus.OPEN)
    await make_alert(db, branch, eq, severity=AlertSeverity.WARNING, status=AlertStatus.OPEN)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/alerts?filter=warning&limit=1")).json()
    assert len(body["items"]) == 1
    assert body["total"] == 2


# --- scoping -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_regional_manager_scoped_to_own_region(client, db):
    north = await make_branch(db, Region.NORTH)
    center = await make_branch(db, Region.CENTER)
    north_eq = await make_equipment(db, north)
    center_eq = await make_equipment(db, center)
    north_alert = await make_alert(db, north, north_eq)
    await make_alert(db, center, center_eq)
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון")
    body = (await client.get("/api/alerts")).json()
    assert [a["id"] for a in body["items"]] == [north_alert.id]
    assert body["total"] == 1


@pytest.mark.asyncio
async def test_alerts_anonymous_401(client):
    assert (await client.get("/api/alerts")).status_code == 401


# --- ack -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ack_sets_acknowledged_at_and_audits(client, db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    alert = await make_alert(db, branch, eq)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post(f"/api/alerts/{alert.id}/ack")
    assert resp.status_code == 200
    body = resp.json()
    assert body["acknowledged_at"] is not None

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "alert_acknowledged"))
    ).scalars().all()
    assert len(audit) == 1
    assert audit[0].details["alert_id"] == alert.id

    # idempotent: second ack doesn't change acknowledged_at or double-audit
    first_ack = body["acknowledged_at"]
    resp2 = await client.post(f"/api/alerts/{alert.id}/ack")
    assert resp2.json()["acknowledged_at"] == first_ack
    audit_again = (
        await db.execute(select(AuditLog).where(AuditLog.action == "alert_acknowledged"))
    ).scalars().all()
    assert len(audit_again) == 1


@pytest.mark.asyncio
async def test_ack_forbidden_for_executive(client, db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    alert = await make_alert(db, branch, eq)
    await db.commit()

    await login_as(client, db, Role.EXECUTIVE, username="exec")
    resp = await client.post(f"/api/alerts/{alert.id}/ack")
    assert resp.status_code == 403
    assert alert.acknowledged_at is None


@pytest.mark.asyncio
async def test_ack_forbidden_for_technician(client, db):
    """Least-privilege: ack stops the 2h escalation-to-national safety net
    (a management decision), so a technician — whose job is updating their
    assigned work orders via PATCH /api/work-orders/{id}, not the alerts
    board — gets 403 here, same as executive."""
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    alert = await make_alert(db, branch, eq)
    await db.commit()

    await login_as(client, db, Role.TECHNICIAN, region="מרכז", username="tech")
    resp = await client.post(f"/api/alerts/{alert.id}/ack")
    assert resp.status_code == 403
    assert alert.acknowledged_at is None


@pytest.mark.asyncio
async def test_ack_allowed_for_national_and_regional(client, db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    national_alert = await make_alert(db, branch, eq)
    regional_alert = await make_alert(db, branch, eq)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    assert (await client.post(f"/api/alerts/{national_alert.id}/ack")).status_code == 200

    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז", username="regional")
    assert (await client.post(f"/api/alerts/{regional_alert.id}/ack")).status_code == 200


@pytest.mark.asyncio
async def test_ack_out_of_scope_is_404(client, db):
    north = await make_branch(db, Region.NORTH)
    north_eq = await make_equipment(db, north)
    alert = await make_alert(db, north, north_eq)
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז")
    resp = await client.post(f"/api/alerts/{alert.id}/ack")
    assert resp.status_code == 404

    resp_missing = await client.post("/api/alerts/999999/ack")
    assert resp_missing.status_code == 404
    assert resp_missing.json()["detail"] == resp.json()["detail"]


# --- badge -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_badge_counts_open_scoped(client, db):
    north = await make_branch(db, Region.NORTH)
    center = await make_branch(db, Region.CENTER)
    north_eq = await make_equipment(db, north)
    center_eq = await make_equipment(db, center)
    await make_alert(db, north, north_eq, status=AlertStatus.OPEN)
    await make_alert(db, center, center_eq, status=AlertStatus.OPEN)
    await make_alert(db, center, center_eq, status=AlertStatus.CLOSED)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    assert (await client.get("/api/alerts/badge")).json() == {"open": 2}

    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון", username="u2")
    assert (await client.get("/api/alerts/badge")).json() == {"open": 1}


@pytest.mark.asyncio
async def test_badge_excludes_service_call_created(client, db):
    """Plan 6 final review I-1 (deliberate asymmetry): unlike the list's
    `filter=open`, the badge stays strictly status==open — a service-called
    alert is being handled, so it must not inflate the "needs attention"
    count."""
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    await make_alert(db, branch, eq, status=AlertStatus.OPEN)
    await make_alert(db, branch, eq, status=AlertStatus.SERVICE_CALL_CREATED)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    assert (await client.get("/api/alerts/badge")).json() == {"open": 1}


# --- mute --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mute_validation_errors(client, db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    assert (await client.post(
        f"/api/equipment/{eq.id}/mute", json={"days": 0, "reason": "x"}
    )).status_code == 422
    assert (await client.post(
        f"/api/equipment/{eq.id}/mute", json={"days": 8, "reason": "x"}
    )).status_code == 422
    assert (await client.post(
        f"/api/equipment/{eq.id}/mute", json={"days": 3, "reason": ""}
    )).status_code == 422


@pytest.mark.asyncio
async def test_mute_and_unmute_effect_and_audit(client, db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)

    before = await client.get(f"/api/equipment/{eq.id}/mute")
    assert before.json() == {"muted": False, "mute": None}

    resp = await client.post(
        f"/api/equipment/{eq.id}/mute", json={"days": 5, "reason": "תחזוקה מתוכננת"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["muted"] is True
    assert body["mute"]["reason"] == "תחזוקה מתוכננת"

    after = await client.get(f"/api/equipment/{eq.id}/mute")
    assert after.json()["muted"] is True

    audit_mute = (
        await db.execute(select(AuditLog).where(AuditLog.action == "equipment_muted"))
    ).scalars().all()
    assert len(audit_mute) == 1
    assert audit_mute[0].details["equipment_id"] == eq.id
    assert audit_mute[0].details["days"] == 5

    unmute = await client.post(f"/api/equipment/{eq.id}/unmute")
    assert unmute.status_code == 200
    assert unmute.json() == {"muted": False, "mute": None}

    final = await client.get(f"/api/equipment/{eq.id}/mute")
    assert final.json()["muted"] is False

    audit_unmute = (
        await db.execute(select(AuditLog).where(AuditLog.action == "equipment_unmuted"))
    ).scalars().all()
    assert len(audit_unmute) == 1


@pytest.mark.asyncio
async def test_unmute_without_active_mute_is_404(client, db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post(f"/api/equipment/{eq.id}/unmute")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_mute_and_unmute_forbidden_for_executive(client, db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    await db.commit()

    # seed an active mute as national manager, then confirm executive can't touch it
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    seeded = await client.post(
        f"/api/equipment/{eq.id}/mute", json={"days": 3, "reason": "תחזוקה"}
    )
    assert seeded.status_code == 200

    await login_as(client, db, Role.EXECUTIVE, username="exec")
    resp = await client.post(
        f"/api/equipment/{eq.id}/mute", json={"days": 3, "reason": "x"}
    )
    assert resp.status_code == 403

    resp_unmute = await client.post(f"/api/equipment/{eq.id}/unmute")
    assert resp_unmute.status_code == 403

    # the seeded mute is untouched by the rejected executive unmute attempt
    state = await client.get(f"/api/equipment/{eq.id}/mute")
    assert state.json()["muted"] is True


@pytest.mark.asyncio
async def test_mute_and_unmute_forbidden_for_technician(client, db):
    """Least-privilege: muting silences an equipment's alerts for up to 7
    days (§6.2, a management decision), so a technician gets 403 here too —
    not just executive."""
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    await db.commit()

    # seed an active mute as national manager, then confirm technician can't touch it
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    seeded = await client.post(
        f"/api/equipment/{eq.id}/mute", json={"days": 3, "reason": "תחזוקה"}
    )
    assert seeded.status_code == 200

    await login_as(client, db, Role.TECHNICIAN, region="מרכז", username="tech")
    resp = await client.post(
        f"/api/equipment/{eq.id}/mute", json={"days": 3, "reason": "x"}
    )
    assert resp.status_code == 403

    resp_unmute = await client.post(f"/api/equipment/{eq.id}/unmute")
    assert resp_unmute.status_code == 403

    # the seeded mute is untouched by the rejected technician unmute attempt
    state = await client.get(f"/api/equipment/{eq.id}/mute")
    assert state.json()["muted"] is True


@pytest.mark.asyncio
async def test_mute_and_unmute_allowed_for_national_and_regional(client, db):
    branch = await make_branch(db)
    eq1 = await make_equipment(db, branch)
    eq2 = await make_equipment(db, branch)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    assert (await client.post(
        f"/api/equipment/{eq1.id}/mute", json={"days": 1, "reason": "x"}
    )).status_code == 200
    assert (await client.post(f"/api/equipment/{eq1.id}/unmute")).status_code == 200

    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז", username="regional")
    assert (await client.post(
        f"/api/equipment/{eq2.id}/mute", json={"days": 1, "reason": "x"}
    )).status_code == 200
    assert (await client.post(f"/api/equipment/{eq2.id}/unmute")).status_code == 200


@pytest.mark.asyncio
async def test_mute_out_of_scope_is_404(client, db):
    north = await make_branch(db, Region.NORTH)
    eq = await make_equipment(db, north)
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז")
    resp = await client.post(
        f"/api/equipment/{eq.id}/mute", json={"days": 3, "reason": "x"}
    )
    assert resp.status_code == 404


# --- outbox --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_outbox_national_only_and_shape(client, db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    alert = await make_alert(db, branch, eq)
    await db.commit()
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    # fetch the logged-in user's own id to satisfy the FK
    user = (
        await db.execute(select(User).where(User.username == "national"))
    ).scalar_one()
    db.add(
        OutboxMessage(
            alert_id=alert.id, user_id=user.id, channel="email",
            recipient="national", subject="נושא", body="גוף ההודעה", created_at=BASE_NOW,
        )
    )
    await db.commit()

    resp = await client.get("/api/outbox")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    item = body[0]
    assert set(item.keys()) == {
        "id", "alert_id", "user_id", "channel", "recipient", "subject", "body", "created_at",
    }
    assert item["body"] == "גוף ההודעה"


@pytest.mark.asyncio
async def test_outbox_forbidden_for_non_national(client, db):
    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון")
    assert (await client.get("/api/outbox")).status_code == 403

    await login_as(client, db, Role.EXECUTIVE, username="exec")
    assert (await client.get("/api/outbox")).status_code == 403


@pytest.mark.asyncio
async def test_outbox_anonymous_401(client):
    assert (await client.get("/api/outbox")).status_code == 401
