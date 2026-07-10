"""Alert manager tests (Plan 5 Task 4): severity mapping, dedup, auto-close."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.engine.alerts import sync_alerts
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.audit import AuditLog
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region

BASE_NOW = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)


async def make_equipment(
    db, region: Region = Region.CENTER, system: BuildingSystem = BuildingSystem.ELECTRICAL
) -> Equipment:
    branch = Branch(name=f"branch-{uuid4()}", region=region, size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.flush()
    eq = Equipment(branch_id=branch.id, system=system, kind="panel", label="לוח 1", baseline={})
    db.add(eq)
    await db.flush()
    return eq


async def make_point(
    db, equipment: Equipment, parameter: str = "vibration_rms", unit: str = "u"
) -> MonitoringPoint:
    point = MonitoringPoint(equipment_id=equipment.id, parameter=parameter, unit=unit, nominal=1.0)
    db.add(point)
    await db.flush()
    return point


async def make_finding(
    db,
    point_id: int,
    severity: FindingSeverity,
    details: dict,
    opened_at: datetime = BASE_NOW,
    closed_at: datetime | None = None,
    kind: FindingKind = FindingKind.RULE,
) -> Finding:
    f = Finding(
        monitoring_point_id=point_id,
        kind=kind,
        severity=severity,
        details=details,
        opened_at=opened_at,
        closed_at=closed_at,
    )
    db.add(f)
    await db.flush()
    return f


async def alert_for_finding(db, finding_id: int) -> Alert | None:
    return (
        await db.execute(select(Alert).where(Alert.finding_id == finding_id))
    ).scalar_one_or_none()


# --- severity mapping matrix -------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "finding_severity,expected_alert_severity",
    [
        (FindingSeverity.CRITICAL, AlertSeverity.CRITICAL),
        (FindingSeverity.WARNING, AlertSeverity.WARNING),
        (FindingSeverity.TREND, AlertSeverity.WARNING),
        (FindingSeverity.INFO, AlertSeverity.INFO),
    ],
)
async def test_severity_mapping_matrix(db, finding_severity, expected_alert_severity):
    eq = await make_equipment(db)
    point = await make_point(db, eq, "vibration_rms")
    kind = FindingKind.TREND if finding_severity == FindingSeverity.TREND else FindingKind.RULE
    finding = await make_finding(
        db,
        point.id,
        finding_severity,
        {"rule": "vibration_rms", "parameter": "vibration_rms", "value": 5.0, "threshold": 4.5},
        kind=kind,
    )

    outcome = await sync_alerts(db, now=BASE_NOW)

    assert outcome.opened == 1
    alert = await alert_for_finding(db, finding.id)
    assert alert is not None
    assert alert.severity == expected_alert_severity
    assert alert.status == AlertStatus.OPEN
    assert alert.explanation is None
    assert alert.recommended_action is None
    assert alert.narration_source == "template"
    assert alert.repeat_count == 1


@pytest.mark.asyncio
async def test_title_hebrew_per_parameter_family(db):
    eq = await make_equipment(db)
    point = await make_point(db, eq, "ups_impedance")
    finding = await make_finding(
        db,
        point.id,
        FindingSeverity.WARNING,
        {"rule": "ups_impedance", "parameter": "ups_impedance", "value": 9.0, "threshold": 9.2},
    )

    await sync_alerts(db, now=BASE_NOW)

    alert = await alert_for_finding(db, finding.id)
    assert alert.title == "הידרדרות סוללות UPS — עכבה עולה"


@pytest.mark.asyncio
async def test_title_phase_imbalance_distinct_from_phase_load(db):
    eq = await make_equipment(db)
    point = await make_point(db, eq, "phase_load_l1")
    finding = await make_finding(
        db,
        point.id,
        FindingSeverity.WARNING,
        {
            "rule": "phase_imbalance",
            "parameter": "phase_load_l1",
            "value": 90,
            "threshold": 20,
            "spread": 25,
        },
    )

    await sync_alerts(db, now=BASE_NOW)

    alert = await alert_for_finding(db, finding.id)
    assert alert.title == "חוסר איזון בין פאזות"


@pytest.mark.asyncio
async def test_title_trend_prefix(db):
    eq = await make_equipment(db)
    point = await make_point(db, eq, "ups_impedance")
    finding = await make_finding(
        db,
        point.id,
        FindingSeverity.TREND,
        {
            "rule": "trend",
            "parameter": "ups_impedance",
            "slope_per_hour": 0.01,
            "eta_iso": "2026-08-01T00:00:00+00:00",
            "confidence": 0.9,
            "threshold": 9.2,
        },
        kind=FindingKind.TREND,
    )

    await sync_alerts(db, now=BASE_NOW)

    alert = await alert_for_finding(db, finding.id)
    assert alert.title == "תחזית: הידרדרות סוללות UPS — עכבה עולה"


@pytest.mark.asyncio
async def test_title_unknown_parameter_generic_fallback(db):
    eq = await make_equipment(db)
    point = await make_point(db, eq, "mystery_param")
    finding = await make_finding(
        db,
        point.id,
        FindingSeverity.WARNING,
        {"rule": "mystery_param", "parameter": "mystery_param", "value": 1, "threshold": 0.5},
    )

    await sync_alerts(db, now=BASE_NOW)

    alert = await alert_for_finding(db, finding.id)
    assert alert.title == "חריגה ממדדי תקינות"


# --- dedup -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_dedup_within_window_increments_repeat_count_and_births_closed(db):
    eq = await make_equipment(db)
    point = await make_point(db, eq, "vibration_rms")
    details = {
        "rule": "vibration_rms",
        "parameter": "vibration_rms",
        "value": 5.0,
        "threshold": 4.5,
    }

    finding1 = await make_finding(
        db, point.id, FindingSeverity.WARNING, dict(details), opened_at=BASE_NOW
    )
    outcome1 = await sync_alerts(db, now=BASE_NOW)
    assert outcome1.opened == 1
    assert outcome1.deduped == 0

    t2 = BASE_NOW + timedelta(minutes=30)
    finding2 = await make_finding(
        db, point.id, FindingSeverity.WARNING, dict(details), opened_at=t2
    )
    outcome2 = await sync_alerts(db, now=t2)
    assert outcome2.opened == 0
    assert outcome2.deduped == 1

    alert1 = await alert_for_finding(db, finding1.id)
    alert2 = await alert_for_finding(db, finding2.id)

    assert alert1.status == AlertStatus.OPEN
    assert alert1.repeat_count == 2
    assert alert1.last_seen_at == t2

    assert alert2 is not None
    assert alert2.status == AlertStatus.CLOSED
    assert alert2.closed_at == t2
    assert alert2.title == alert1.title
    assert alert2.repeat_count == 1

    # only one OPEN alert exists on this dedup key
    open_alerts = (
        await db.execute(
            select(Alert).where(Alert.equipment_id == eq.id, Alert.status == AlertStatus.OPEN)
        )
    ).scalars().all()
    assert len(open_alerts) == 1


@pytest.mark.asyncio
async def test_dedup_window_expiry_opens_new_alert(db):
    eq = await make_equipment(db)
    point = await make_point(db, eq, "vibration_rms")
    details = {
        "rule": "vibration_rms",
        "parameter": "vibration_rms",
        "value": 5.0,
        "threshold": 4.5,
    }

    finding1 = await make_finding(
        db, point.id, FindingSeverity.WARNING, dict(details), opened_at=BASE_NOW
    )
    await sync_alerts(db, now=BASE_NOW)

    t2 = BASE_NOW + timedelta(hours=2)
    finding2 = await make_finding(
        db, point.id, FindingSeverity.WARNING, dict(details), opened_at=t2
    )
    outcome2 = await sync_alerts(db, now=t2)

    assert outcome2.opened == 1
    assert outcome2.deduped == 0

    alert1 = await alert_for_finding(db, finding1.id)
    alert2 = await alert_for_finding(db, finding2.id)
    assert alert1.status == AlertStatus.OPEN
    assert alert1.repeat_count == 1  # untouched by finding2
    assert alert2.status == AlertStatus.OPEN
    assert alert2.repeat_count == 1


@pytest.mark.asyncio
async def test_dedup_different_severity_does_not_dedup(db):
    eq = await make_equipment(db)
    point = await make_point(db, eq, "vibration_rms")

    await make_finding(
        db,
        point.id,
        FindingSeverity.WARNING,
        {"rule": "vibration_rms", "parameter": "vibration_rms", "value": 5.0, "threshold": 4.5},
        opened_at=BASE_NOW,
    )
    await sync_alerts(db, now=BASE_NOW)

    t2 = BASE_NOW + timedelta(minutes=5)
    await make_finding(
        db,
        point.id,
        FindingSeverity.CRITICAL,
        {"rule": "vibration_rms", "parameter": "vibration_rms", "value": 8.0, "threshold": 7.1},
        opened_at=t2,
    )
    outcome2 = await sync_alerts(db, now=t2)

    assert outcome2.opened == 1
    assert outcome2.deduped == 0


# --- auto-close ----------------------------------------------------------


@pytest.mark.asyncio
async def test_auto_close_preserves_narration(db):
    eq = await make_equipment(db)
    point = await make_point(db, eq, "vibration_rms")
    finding = await make_finding(
        db,
        point.id,
        FindingSeverity.WARNING,
        {"rule": "vibration_rms", "parameter": "vibration_rms", "value": 5.0, "threshold": 4.5},
    )
    await sync_alerts(db, now=BASE_NOW)

    alert = await alert_for_finding(db, finding.id)
    alert.explanation = "הסבר מזויף לבדיקה"
    alert.recommended_action = "פעולה מומלצת"
    await db.commit()

    t2 = BASE_NOW + timedelta(minutes=10)
    finding.closed_at = t2
    await db.commit()

    outcome = await sync_alerts(db, now=t2)
    assert outcome.closed == 1

    await db.refresh(alert)
    assert alert.status == AlertStatus.CLOSED
    assert alert.closed_at == t2
    assert alert.explanation == "הסבר מזויף לבדיקה"
    assert alert.recommended_action == "פעולה מומלצת"


@pytest.mark.asyncio
async def test_info_finding_never_closed_alert_stays_open(db):
    eq = await make_equipment(db, system=BuildingSystem.HVAC)
    point = await make_point(db, eq, "hvac_runtime")
    await make_finding(
        db,
        point.id,
        FindingSeverity.INFO,
        {
            "rule": "off_hours_hvac",
            "parameter": "hvac_runtime",
            "value": 1,
            "threshold": 1,
            "accumulated_h": 1.2,
            "day": "2026-07-08",
        },
    )
    outcome1 = await sync_alerts(db, now=BASE_NOW)
    assert outcome1.opened == 1

    t2 = BASE_NOW + timedelta(hours=1)
    outcome2 = await sync_alerts(db, now=t2)
    assert outcome2.closed == 0
    assert outcome2.opened == 0
    assert outcome2.deduped == 0


# --- revival of orphaned dedup siblings --------------------------------------


@pytest.mark.asyncio
async def test_revive_born_closed_sibling_when_dedup_target_closes(db):
    """Reviewer scenario (task-4-review.md): finding A opens alert X; finding B
    (same equipment/parameter/mapped-severity, within the 1h dedup window)
    dedups into X, born-closed as alert Y. When A's finding closes, X auto-closes
    — but B's finding is still open, so Y must be revived rather than leaving the
    key with zero open alerts for an active condition.
    """
    eq = await make_equipment(db)
    point = await make_point(db, eq, "vibration_rms")
    details = {
        "rule": "vibration_rms",
        "parameter": "vibration_rms",
        "value": 5.0,
        "threshold": 4.5,
    }

    finding_a = await make_finding(
        db, point.id, FindingSeverity.WARNING, dict(details), opened_at=BASE_NOW
    )
    outcome1 = await sync_alerts(db, now=BASE_NOW)
    assert outcome1.opened == 1

    t2 = BASE_NOW + timedelta(minutes=30)
    finding_b = await make_finding(
        db, point.id, FindingSeverity.WARNING, dict(details), opened_at=t2
    )
    outcome2 = await sync_alerts(db, now=t2)
    assert outcome2.deduped == 1

    alert_x = await alert_for_finding(db, finding_a.id)
    alert_y = await alert_for_finding(db, finding_b.id)
    assert alert_x.repeat_count == 2
    assert alert_y.status == AlertStatus.CLOSED

    # finding A closes; finding B (behind alert Y) is still open
    t3 = t2 + timedelta(minutes=5)
    finding_a.closed_at = t3
    await db.commit()

    outcome3 = await sync_alerts(db, now=t3)
    assert outcome3.closed == 1
    assert outcome3.revived == 1

    open_alerts = (
        await db.execute(
            select(Alert).where(Alert.equipment_id == eq.id, Alert.status == AlertStatus.OPEN)
        )
    ).scalars().all()
    assert len(open_alerts) == 1
    assert open_alerts[0].id == alert_y.id

    await db.refresh(alert_y)
    assert alert_y.status == AlertStatus.OPEN
    assert alert_y.closed_at is None
    assert alert_y.last_seen_at == t3
    assert alert_y.opened_at == t2  # original opened_at preserved
    assert alert_y.repeat_count == 1  # unchanged by revival

    await db.refresh(alert_x)
    assert alert_x.status == AlertStatus.CLOSED
    assert alert_x.closed_at == t3

    # idempotency still holds after revival: repeat call is a no-op
    outcome4 = await sync_alerts(db, now=t3)
    assert outcome4.opened == 0
    assert outcome4.deduped == 0
    assert outcome4.closed == 0
    assert outcome4.revived == 0


@pytest.mark.asyncio
async def test_no_revival_when_sibling_finding_also_closed(db):
    eq = await make_equipment(db)
    point = await make_point(db, eq, "vibration_rms")
    details = {
        "rule": "vibration_rms",
        "parameter": "vibration_rms",
        "value": 5.0,
        "threshold": 4.5,
    }

    finding_a = await make_finding(
        db, point.id, FindingSeverity.WARNING, dict(details), opened_at=BASE_NOW
    )
    await sync_alerts(db, now=BASE_NOW)

    t2 = BASE_NOW + timedelta(minutes=30)
    finding_b = await make_finding(
        db, point.id, FindingSeverity.WARNING, dict(details), opened_at=t2
    )
    await sync_alerts(db, now=t2)

    # both underlying findings close together — no active condition remains
    t3 = t2 + timedelta(minutes=5)
    finding_a.closed_at = t3
    finding_b.closed_at = t3
    await db.commit()

    outcome3 = await sync_alerts(db, now=t3)
    assert outcome3.closed == 1  # only alert X was OPEN; Y was already born-closed
    assert outcome3.revived == 0

    open_alerts = (
        await db.execute(
            select(Alert).where(Alert.equipment_id == eq.id, Alert.status == AlertStatus.OPEN)
        )
    ).scalars().all()
    assert len(open_alerts) == 0


# --- audit log -------------------------------------------------------------


@pytest.mark.asyncio
async def test_audit_log_rows_for_open_and_close(db):
    eq = await make_equipment(db)
    point = await make_point(db, eq, "vibration_rms")
    finding = await make_finding(
        db,
        point.id,
        FindingSeverity.WARNING,
        {"rule": "vibration_rms", "parameter": "vibration_rms", "value": 5.0, "threshold": 4.5},
    )
    await sync_alerts(db, now=BASE_NOW)

    opened_rows = (
        await db.execute(select(AuditLog).where(AuditLog.action == "alert_opened"))
    ).scalars().all()
    assert len(opened_rows) == 1
    assert opened_rows[0].details["finding_id"] == finding.id
    assert "alert_id" in opened_rows[0].details

    t2 = BASE_NOW + timedelta(minutes=5)
    finding.closed_at = t2
    await db.commit()
    await sync_alerts(db, now=t2)

    closed_rows = (
        await db.execute(select(AuditLog).where(AuditLog.action == "alert_closed"))
    ).scalars().all()
    assert len(closed_rows) == 1
    assert closed_rows[0].details["finding_id"] == finding.id
    assert "alert_id" in closed_rows[0].details


# --- idempotency -------------------------------------------------------------


@pytest.mark.asyncio
async def test_sync_alerts_idempotent_second_call_noop(db):
    eq = await make_equipment(db)
    point = await make_point(db, eq, "vibration_rms")
    await make_finding(
        db,
        point.id,
        FindingSeverity.WARNING,
        {"rule": "vibration_rms", "parameter": "vibration_rms", "value": 5.0, "threshold": 4.5},
    )
    outcome1 = await sync_alerts(db, now=BASE_NOW)
    assert outcome1.opened == 1

    before_count = len((await db.execute(select(Alert))).scalars().all())
    outcome2 = await sync_alerts(db, now=BASE_NOW)
    after_count = len((await db.execute(select(Alert))).scalars().all())

    assert outcome2.opened == 0
    assert outcome2.deduped == 0
    assert outcome2.closed == 0
    assert before_count == after_count
