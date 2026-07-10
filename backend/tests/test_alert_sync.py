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
    assert alert1.closed_reason is None

    assert alert2 is not None
    assert alert2.status == AlertStatus.CLOSED
    assert alert2.closed_at == t2
    assert alert2.closed_reason == "dedup"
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


@pytest.mark.asyncio
async def test_dedup_rekey_phase_imbalance_no_longer_conflates_with_phase_load(db):
    """Plan 6 mandate: dedup keys on details["rule"], not details["parameter"].
    `phase_imbalance` findings carry `parameter="phase_load_l1"` (the l1
    point they're attached to) but `rule="phase_imbalance"` — a distinct
    electrical condition from a plain l1-overload finding
    (`rule="phase_load_l1"`), even though both are warning-tier on the same
    equipment/point. They must NOT dedup into one alert any more.
    """
    eq = await make_equipment(db)
    point = await make_point(db, eq, "phase_load_l1")

    await make_finding(
        db,
        point.id,
        FindingSeverity.WARNING,
        {"rule": "phase_load_l1", "parameter": "phase_load_l1", "value": 90, "threshold": 80},
        opened_at=BASE_NOW,
    )
    outcome1 = await sync_alerts(db, now=BASE_NOW)
    assert outcome1.opened == 1

    t2 = BASE_NOW + timedelta(minutes=5)
    await make_finding(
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
        opened_at=t2,
    )
    outcome2 = await sync_alerts(db, now=t2)

    assert outcome2.opened == 1
    assert outcome2.deduped == 0

    open_alerts = (
        await db.execute(
            select(Alert).where(Alert.equipment_id == eq.id, Alert.status == AlertStatus.OPEN)
        )
    ).scalars().all()
    assert len(open_alerts) == 2


@pytest.mark.asyncio
async def test_dedup_rekey_trend_no_longer_conflates_with_rule_on_same_parameter(db):
    """A trend finding (`rule="trend"`) and a plain threshold-crossing rule
    finding on the SAME parameter (`rule="vibration_rms"`) used to dedup
    together under the old parameter-keyed logic. They no longer do — they
    are independent signals (a forecast vs. an actual crossing) and now
    coexist as two separate alerts.
    """
    eq = await make_equipment(db)
    point = await make_point(db, eq, "vibration_rms")

    await make_finding(
        db,
        point.id,
        FindingSeverity.WARNING,
        {"rule": "vibration_rms", "parameter": "vibration_rms", "value": 5.0, "threshold": 4.5},
        opened_at=BASE_NOW,
    )
    outcome1 = await sync_alerts(db, now=BASE_NOW)
    assert outcome1.opened == 1

    t2 = BASE_NOW + timedelta(minutes=5)
    await make_finding(
        db,
        point.id,
        FindingSeverity.TREND,
        {
            "rule": "trend",
            "parameter": "vibration_rms",
            "slope_per_hour": 0.01,
            "eta_iso": "2026-08-01T00:00:00+00:00",
            "confidence": 0.9,
            "threshold": 7.1,
        },
        opened_at=t2,
        kind=FindingKind.TREND,
    )
    outcome2 = await sync_alerts(db, now=t2)

    assert outcome2.opened == 1
    assert outcome2.deduped == 0

    open_alerts = (
        await db.execute(
            select(Alert).where(Alert.equipment_id == eq.id, Alert.status == AlertStatus.OPEN)
        )
    ).scalars().all()
    assert len(open_alerts) == 2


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
    assert alert.closed_reason == "auto"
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
    assert alert_y.closed_reason is None  # cleared on revival
    assert alert_y.last_seen_at == t3
    assert alert_y.opened_at == t2  # original opened_at preserved
    assert alert_y.repeat_count == 1  # unchanged by revival

    await db.refresh(alert_x)
    assert alert_x.status == AlertStatus.CLOSED
    assert alert_x.closed_at == t3
    assert alert_x.closed_reason == "auto"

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


@pytest.mark.asyncio
async def test_no_revival_of_manually_closed_work_order_alert(db):
    """Plan 5 final review mandate 1 / Plan 6 mandate 2: a manually-closed
    alert (Task 3's `closed_reason="work_order"`) must not match the
    revival signature just because it happens to be CLOSED with an OPEN
    Finding (the work-order flow deliberately leaves the Finding open —
    score recovery follows the physical value, not the manual close; see
    Task 3 brief). Under the OLD "CLOSED alert + OPEN finding" signature
    this alert would have been wrongly revived the moment any same-key
    sibling auto-closed; under the new `closed_reason == "dedup"` signature
    it must not be.
    """
    eq = await make_equipment(db)
    point = await make_point(db, eq, "vibration_rms")
    details = {
        "rule": "vibration_rms",
        "parameter": "vibration_rms",
        "value": 5.0,
        "threshold": 4.5,
    }

    # target alert (will auto-close later, triggering the revival lookup)
    finding_a = await make_finding(
        db, point.id, FindingSeverity.WARNING, dict(details), opened_at=BASE_NOW
    )
    await sync_alerts(db, now=BASE_NOW)

    # a second finding on the SAME key, outside the dedup window, opens its
    # own alert (not a dedup birth) — this simulates the work order's alert.
    t2 = BASE_NOW + timedelta(hours=2)
    finding_b = await make_finding(
        db, point.id, FindingSeverity.WARNING, dict(details), opened_at=t2
    )
    outcome_b = await sync_alerts(db, now=t2)
    assert outcome_b.opened == 1  # genuinely opened, not deduped

    alert_b = await alert_for_finding(db, finding_b.id)
    # simulate Task 3's work-order closure: alert closes, finding stays open.
    alert_b.status = AlertStatus.CLOSED
    alert_b.closed_at = t2
    alert_b.closed_reason = "work_order"
    await db.commit()

    # now the original target's finding closes, driving _auto_close's
    # revival lookup on (equipment, "vibration_rms", warning) — alert_b
    # matches equipment/severity/rule/open-finding but closed_reason is
    # "work_order", not "dedup", so it must be skipped.
    t3 = t2 + timedelta(minutes=5)
    finding_a.closed_at = t3
    await db.commit()
    outcome3 = await sync_alerts(db, now=t3)
    assert outcome3.closed == 1
    assert outcome3.revived == 0

    await db.refresh(alert_b)
    assert alert_b.status == AlertStatus.CLOSED
    assert alert_b.closed_reason == "work_order"


@pytest.mark.asyncio
async def test_revival_recomputes_title_and_severity_from_own_finding(db):
    """Plan 5 final review Important #3 / Plan 6 mandate 2: a revived dedup
    sibling must NOT keep the dedup *target's* title (masquerade bug) — it
    must recompute title/severity from its OWN finding. Constructed with two
    TREND findings sharing `rule="trend"` (the dedup key) but different
    `parameter`s on the same equipment, so a naive reuse of the target's
    title would be visibly wrong (a revived vibration trend showing the
    UPS-impedance title) and would drop the "תחזית: " prefix if it were the
    target that had lost it instead.
    """
    eq = await make_equipment(db)
    point_vib = await make_point(db, eq, "vibration_rms")
    point_ups = await make_point(db, eq, "ups_impedance")

    finding_a = await make_finding(
        db,
        point_vib.id,
        FindingSeverity.TREND,
        {
            "rule": "trend",
            "parameter": "vibration_rms",
            "slope_per_hour": 0.01,
            "eta_iso": "2026-08-01T00:00:00+00:00",
            "confidence": 0.9,
            "threshold": 7.1,
        },
        opened_at=BASE_NOW,
        kind=FindingKind.TREND,
    )
    outcome1 = await sync_alerts(db, now=BASE_NOW)
    assert outcome1.opened == 1

    t2 = BASE_NOW + timedelta(minutes=30)
    finding_b = await make_finding(
        db,
        point_ups.id,
        FindingSeverity.TREND,
        {
            "rule": "trend",
            "parameter": "ups_impedance",
            "slope_per_hour": 0.02,
            "eta_iso": "2026-08-02T00:00:00+00:00",
            "confidence": 0.8,
            "threshold": 9.2,
        },
        opened_at=t2,
        kind=FindingKind.TREND,
    )
    outcome2 = await sync_alerts(db, now=t2)
    # same equipment + rule="trend" + mapped severity=warning -> dedups,
    # even though the underlying parameters differ (exactly the collision
    # the masquerade fix must handle correctly on revival).
    assert outcome2.deduped == 1

    alert_x = await alert_for_finding(db, finding_a.id)
    alert_y = await alert_for_finding(db, finding_b.id)
    assert alert_y.status == AlertStatus.CLOSED
    assert alert_y.title == alert_x.title  # born-closed: still carries target's title

    # finding_a closes; finding_b (behind Y) is still open -> Y revives
    t3 = t2 + timedelta(minutes=5)
    finding_a.closed_at = t3
    await db.commit()
    outcome3 = await sync_alerts(db, now=t3)
    assert outcome3.revived == 1

    await db.refresh(alert_y)
    assert alert_y.status == AlertStatus.OPEN
    # its OWN finding's title (UPS impedance trend), not the vibration
    # target's leftover title, and the "תחזית: " prefix is preserved.
    assert alert_y.title == "תחזית: הידרדרות סוללות UPS — עכבה עולה"
    assert alert_y.title != alert_x.title
    assert alert_y.severity == AlertSeverity.WARNING


# --- ack semantics (Plan 5 final review mandate 3) --------------------------


@pytest.mark.asyncio
async def test_dedup_refresh_does_not_clear_acknowledged_at(db):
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

    alert1 = await alert_for_finding(db, finding1.id)
    ack_time = BASE_NOW + timedelta(minutes=5)
    alert1.acknowledged_at = ack_time
    await db.commit()

    t2 = BASE_NOW + timedelta(minutes=30)
    await make_finding(db, point.id, FindingSeverity.WARNING, dict(details), opened_at=t2)
    outcome2 = await sync_alerts(db, now=t2)
    assert outcome2.deduped == 1

    await db.refresh(alert1)
    assert alert1.repeat_count == 2
    assert alert1.acknowledged_at == ack_time


@pytest.mark.asyncio
async def test_revival_preserves_revived_rows_own_acknowledged_at(db):
    """Edge case: a born-closed dedup artifact is visible under `filter=all`
    (documented minor M5), so it could in principle be acked while still
    CLOSED. Revival must preserve whatever `acknowledged_at` the revived row
    already carried — it only ever writes status/closed_at/closed_reason/
    last_seen_at/title/severity.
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
    await sync_alerts(db, now=BASE_NOW)

    t2 = BASE_NOW + timedelta(minutes=30)
    finding_b = await make_finding(
        db, point.id, FindingSeverity.WARNING, dict(details), opened_at=t2
    )
    await sync_alerts(db, now=t2)

    alert_y = await alert_for_finding(db, finding_b.id)
    assert alert_y.status == AlertStatus.CLOSED
    ack_time = t2 + timedelta(minutes=1)
    alert_y.acknowledged_at = ack_time
    await db.commit()

    t3 = t2 + timedelta(minutes=5)
    finding_a.closed_at = t3
    await db.commit()
    outcome3 = await sync_alerts(db, now=t3)
    assert outcome3.revived == 1

    await db.refresh(alert_y)
    assert alert_y.status == AlertStatus.OPEN
    assert alert_y.acknowledged_at == ack_time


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
