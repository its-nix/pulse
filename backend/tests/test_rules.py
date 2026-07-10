"""Rule evaluator tests (Plan 5 Task 2): open/upgrade/close/hysteresis/compound paths."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.engine.rules import IL_TZ, close_stale_info_findings, evaluate_tick
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.reading import Reading
from app.models.threshold import ThresholdConfig

BASE_NOW = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)


async def make_equipment(
    db, system: BuildingSystem = BuildingSystem.ELECTRICAL, baseline: dict | None = None
) -> Equipment:
    branch = Branch(
        name=f"branch-{uuid4()}", region=Region.CENTER, size=BranchSize.SMALL, address="x"
    )
    db.add(branch)
    await db.flush()
    eq = Equipment(
        branch_id=branch.id, system=system, kind="panel", label="לוח 1", baseline=baseline or {}
    )
    db.add(eq)
    await db.flush()
    return eq


async def make_point(
    db, equipment: Equipment, parameter: str, unit: str = "u", nominal: float = 1.0
) -> MonitoringPoint:
    point = MonitoringPoint(
        equipment_id=equipment.id, parameter=parameter, unit=unit, nominal=nominal
    )
    db.add(point)
    await db.flush()
    return point


async def add_reading(db, point_id: int, ts: datetime, value: float) -> None:
    db.add(Reading(ts=ts, point_id=point_id, value=value, quality=0))
    await db.flush()


async def add_threshold(
    db,
    parameter: str,
    equipment_id: int | None = None,
    warning: float | None = None,
    critical: float | None = None,
    extra: dict | None = None,
) -> None:
    db.add(
        ThresholdConfig(
            parameter=parameter,
            equipment_id=equipment_id,
            warning=warning,
            critical=critical,
            extra=extra or {},
        )
    )
    await db.flush()


async def open_findings_for(db, point_id: int) -> list[Finding]:
    rows = (
        await db.execute(
            select(Finding).where(
                Finding.monitoring_point_id == point_id, Finding.closed_at.is_(None)
            )
        )
    ).scalars().all()
    return list(rows)


# --- simple threshold rules -------------------------------------------------


@pytest.mark.asyncio
async def test_simple_open_warning(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "vibration_rms", "mm/s", 2.2)
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)
    await add_reading(db, point.id, BASE_NOW, 5.0)

    outcome = await evaluate_tick(db, now=BASE_NOW)

    assert outcome.opened == 1
    assert outcome.upgraded == 0
    assert outcome.closed == 0
    findings = await open_findings_for(db, point.id)
    assert len(findings) == 1
    f = findings[0]
    assert f.kind == FindingKind.RULE
    assert f.severity == FindingSeverity.WARNING
    assert f.details == {
        "parameter": "vibration_rms",
        "value": 5.0,
        "threshold": 4.5,
        "rule": "vibration_rms",
    }


@pytest.mark.asyncio
async def test_simple_open_critical_direct(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "vibration_rms", "mm/s", 2.2)
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)
    await add_reading(db, point.id, BASE_NOW, 7.5)

    outcome = await evaluate_tick(db, now=BASE_NOW)

    assert outcome.opened == 1
    findings = await open_findings_for(db, point.id)
    assert len(findings) == 1
    assert findings[0].severity == FindingSeverity.CRITICAL
    assert findings[0].details["threshold"] == 7.1


@pytest.mark.asyncio
async def test_upgrade_warning_to_critical(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "vibration_rms", "mm/s", 2.2)
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    t1 = BASE_NOW
    await add_reading(db, point.id, t1, 5.0)
    outcome1 = await evaluate_tick(db, now=t1)
    assert outcome1.opened == 1

    t2 = t1 + timedelta(minutes=1)
    await add_reading(db, point.id, t2, 7.5)
    outcome2 = await evaluate_tick(db, now=t2)

    assert outcome2.upgraded == 1
    assert outcome2.opened == 0
    assert outcome2.closed == 0

    all_findings = (
        await db.execute(select(Finding).where(Finding.monitoring_point_id == point.id))
    ).scalars().all()
    assert len(all_findings) == 2
    by_status = {f.closed_at is None: f for f in all_findings}
    assert by_status[False].severity == FindingSeverity.WARNING
    assert by_status[False].closed_at == t2
    assert by_status[True].severity == FindingSeverity.CRITICAL


@pytest.mark.asyncio
async def test_hysteresis_stays_open_in_buffer_zone(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "vibration_rms", "mm/s", 2.2)
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    t1 = BASE_NOW
    await add_reading(db, point.id, t1, 5.0)
    await evaluate_tick(db, now=t1)

    t2 = t1 + timedelta(minutes=1)
    await add_reading(db, point.id, t2, 4.4)  # 4.4 > 4.5 * 0.95 = 4.275
    outcome2 = await evaluate_tick(db, now=t2)

    assert outcome2.closed == 0
    findings = await open_findings_for(db, point.id)
    assert len(findings) == 1
    assert findings[0].severity == FindingSeverity.WARNING


@pytest.mark.asyncio
async def test_hysteresis_closes_below_floor(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "vibration_rms", "mm/s", 2.2)
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    t1 = BASE_NOW
    await add_reading(db, point.id, t1, 5.0)
    await evaluate_tick(db, now=t1)

    t2 = t1 + timedelta(minutes=1)
    await add_reading(db, point.id, t2, 4.2)  # 4.2 < 4.275
    outcome2 = await evaluate_tick(db, now=t2)

    assert outcome2.closed == 1
    findings = await open_findings_for(db, point.id)
    assert findings == []
    closed = (
        await db.execute(select(Finding).where(Finding.monitoring_point_id == point.id))
    ).scalars().one()
    assert closed.closed_at == t2


@pytest.mark.asyncio
async def test_no_dup_on_repeated_tick_same_severity(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "vibration_rms", "mm/s", 2.2)
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    t1 = BASE_NOW
    await add_reading(db, point.id, t1, 5.0)
    await evaluate_tick(db, now=t1)

    t2 = t1 + timedelta(minutes=1)
    await add_reading(db, point.id, t2, 5.2)  # still WARNING range
    outcome2 = await evaluate_tick(db, now=t2)

    assert outcome2.opened == 0
    assert outcome2.upgraded == 0
    assert outcome2.closed == 0
    findings = await open_findings_for(db, point.id)
    assert len(findings) == 1
    assert findings[0].details["value"] == 5.0  # untouched, not refreshed to 5.2


@pytest.mark.asyncio
async def test_equipment_override_beats_default(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "vibration_rms", "mm/s", 2.2)
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)
    await add_threshold(db, "vibration_rms", equipment_id=eq.id, warning=10.0, critical=15.0)

    # below default warning but also below override warning -> nothing
    await add_reading(db, point.id, BASE_NOW, 5.0)
    outcome1 = await evaluate_tick(db, now=BASE_NOW)
    assert outcome1.opened == 0

    t2 = BASE_NOW + timedelta(minutes=1)
    await add_reading(db, point.id, t2, 12.0)  # crosses override warning (10), not default's
    outcome2 = await evaluate_tick(db, now=t2)

    assert outcome2.opened == 1
    findings = await open_findings_for(db, point.id)
    assert findings[0].severity == FindingSeverity.WARNING
    assert findings[0].details["threshold"] == 10.0


# --- UPS impedance (baseline-relative) --------------------------------------


@pytest.mark.asyncio
async def test_ups_impedance_baseline_relative(db):
    eq = await make_equipment(db, BuildingSystem.UPS, baseline={"ups_impedance_baseline": 10.0})
    point = await make_point(db, eq, "ups_impedance", "mΩ", 8.0)
    await add_threshold(
        db, "ups_impedance", extra={"baseline_warn_pct": 15, "baseline_crit_pct": 25}
    )

    # 10 * 1.15 = 11.5 warn, 10 * 1.25 = 12.5 crit
    await add_reading(db, point.id, BASE_NOW, 11.8)
    outcome = await evaluate_tick(db, now=BASE_NOW)

    assert outcome.opened == 1
    findings = await open_findings_for(db, point.id)
    assert findings[0].severity == FindingSeverity.WARNING
    assert findings[0].details["threshold"] == pytest.approx(11.5)
    assert findings[0].details["baseline"] == 10.0

    t2 = BASE_NOW + timedelta(minutes=1)
    await add_reading(db, point.id, t2, 13.0)  # above 12.5 crit
    outcome2 = await evaluate_tick(db, now=t2)
    assert outcome2.upgraded == 1
    findings2 = await open_findings_for(db, point.id)
    assert findings2[0].severity == FindingSeverity.CRITICAL
    assert findings2[0].details["threshold"] == pytest.approx(12.5)


@pytest.mark.asyncio
async def test_ups_impedance_default_baseline_when_missing(db):
    eq = await make_equipment(db, BuildingSystem.UPS)  # no baseline key -> default 8.0
    point = await make_point(db, eq, "ups_impedance", "mΩ", 8.0)
    await add_threshold(
        db, "ups_impedance", extra={"baseline_warn_pct": 15, "baseline_crit_pct": 25}
    )

    # 8.0 * 1.15 = 9.2
    await add_reading(db, point.id, BASE_NOW, 9.3)
    outcome = await evaluate_tick(db, now=BASE_NOW)

    assert outcome.opened == 1
    findings = await open_findings_for(db, point.id)
    assert findings[0].details["baseline"] == 8.0
    assert findings[0].details["threshold"] == pytest.approx(9.2)


# --- phase imbalance (compound) ---------------------------------------------


@pytest.mark.asyncio
async def test_phase_imbalance_opens_on_l1(db):
    eq = await make_equipment(db, BuildingSystem.ELECTRICAL)
    l1 = await make_point(db, eq, "phase_load_l1", "%", 55.0)
    l2 = await make_point(db, eq, "phase_load_l2", "%", 55.0)
    l3 = await make_point(db, eq, "phase_load_l3", "%", 55.0)
    await add_threshold(db, "phase_load_l1", warning=85.0, critical=95.0)
    await add_threshold(db, "phase_load_l2", warning=85.0, critical=95.0)
    await add_threshold(db, "phase_load_l3", warning=85.0, critical=95.0)
    await add_threshold(db, "phase_imbalance", extra={"imbalance_pct": 20})

    await add_reading(db, l1.id, BASE_NOW, 70.0)
    await add_reading(db, l2.id, BASE_NOW, 40.0)
    await add_reading(db, l3.id, BASE_NOW, 40.0)

    outcome = await evaluate_tick(db, now=BASE_NOW)

    assert outcome.opened == 1
    findings = await open_findings_for(db, l1.id)
    assert len(findings) == 1
    f = findings[0]
    assert f.severity == FindingSeverity.WARNING
    assert f.details["rule"] == "phase_imbalance"
    assert f.details["spread"] == 30.0
    assert f.details["parameter"] == "phase_load_l1"

    # no finding attached to l2/l3 for the imbalance rule
    assert await open_findings_for(db, l2.id) == []
    assert await open_findings_for(db, l3.id) == []


@pytest.mark.asyncio
async def test_phase_imbalance_closes_on_hysteresis(db):
    eq = await make_equipment(db, BuildingSystem.ELECTRICAL)
    l1 = await make_point(db, eq, "phase_load_l1", "%", 55.0)
    l2 = await make_point(db, eq, "phase_load_l2", "%", 55.0)
    l3 = await make_point(db, eq, "phase_load_l3", "%", 55.0)
    await add_threshold(db, "phase_imbalance", extra={"imbalance_pct": 20})

    t1 = BASE_NOW
    await add_reading(db, l1.id, t1, 90.0)
    await add_reading(db, l2.id, t1, 60.0)
    await add_reading(db, l3.id, t1, 60.0)
    await evaluate_tick(db, now=t1)

    t2 = t1 + timedelta(minutes=1)
    await add_reading(db, l1.id, t2, 65.0)
    await add_reading(db, l2.id, t2, 60.0)
    await add_reading(db, l3.id, t2, 60.0)  # spread 5 < 20*0.95=19
    outcome2 = await evaluate_tick(db, now=t2)

    assert outcome2.closed == 1
    assert await open_findings_for(db, l1.id) == []


# --- flood -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_flood_immediate_critical(db):
    eq = await make_equipment(db, BuildingSystem.ENVIRONMENT)
    point = await make_point(db, eq, "flood", "bool", 0.0)
    await add_threshold(db, "flood", extra={"immediate_critical_above": 0})

    await add_reading(db, point.id, BASE_NOW, 1.0)
    outcome = await evaluate_tick(db, now=BASE_NOW)

    assert outcome.opened == 1
    findings = await open_findings_for(db, point.id)
    assert findings[0].severity == FindingSeverity.CRITICAL
    assert findings[0].details == {
        "parameter": "flood",
        "value": 1.0,
        "threshold": 0,
        "rule": "flood",
    }


@pytest.mark.asyncio
async def test_flood_closes_when_water_clears(db):
    eq = await make_equipment(db, BuildingSystem.ENVIRONMENT)
    point = await make_point(db, eq, "flood", "bool", 0.0)
    await add_threshold(db, "flood", extra={"immediate_critical_above": 0})

    t1 = BASE_NOW
    await add_reading(db, point.id, t1, 1.0)
    outcome1 = await evaluate_tick(db, now=t1)
    assert outcome1.opened == 1

    t2 = t1 + timedelta(minutes=1)
    await add_reading(db, point.id, t2, 0.0)  # water cleared
    outcome2 = await evaluate_tick(db, now=t2)

    assert outcome2.closed == 1
    assert await open_findings_for(db, point.id) == []
    closed = (
        await db.execute(
            select(Finding).where(
                Finding.monitoring_point_id == point.id, Finding.details["rule"].astext == "flood"
            )
        )
    ).scalars().one()
    assert closed.closed_at == t2


# --- off-hours HVAC accumulation ---------------------------------------------


def _il(y, m, d, h, mi) -> datetime:
    return datetime(y, m, d, h, mi, tzinfo=ZoneInfo("Asia/Jerusalem"))


@pytest.mark.asyncio
async def test_hvac_offhours_accumulation_opens_info_once_per_day(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "hvac_runtime", "fraction", 0.1)
    await add_threshold(db, "hvac_runtime", extra={"off_hours_max_h": 1})

    # 61 minutes of off-hours running, 01:00 - 02:01 Israel time (well before 06:30)
    start = _il(2026, 1, 5, 1, 0)
    last_ts = None
    for i in range(61):
        ts_il = start + timedelta(minutes=i)
        ts_utc = ts_il.astimezone(UTC)
        await add_reading(db, point.id, ts_utc, 0.6)
        last_ts = ts_utc

    outcome = await evaluate_tick(db, now=last_ts)

    assert outcome.opened == 1
    info_findings = (
        await db.execute(
            select(Finding).where(
                Finding.monitoring_point_id == point.id, Finding.severity == FindingSeverity.INFO
            )
        )
    ).scalars().all()
    assert len(info_findings) == 1
    details = info_findings[0].details
    assert details["rule"] == "off_hours_hvac"
    assert details["accumulated_h"] >= 1.0
    assert details["day"] == "2026-01-05"

    # second off-hours tick, same day -> no dup
    t2 = last_ts + timedelta(minutes=1)
    await add_reading(db, point.id, t2, 0.6)
    outcome2 = await evaluate_tick(db, now=t2)

    assert outcome2.opened == 0
    info_findings2 = (
        await db.execute(
            select(Finding).where(
                Finding.monitoring_point_id == point.id, Finding.severity == FindingSeverity.INFO
            )
        )
    ).scalars().all()
    assert len(info_findings2) == 1


@pytest.mark.asyncio
async def test_hvac_in_hours_no_finding(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "hvac_runtime", "fraction", 0.1)
    await add_threshold(db, "hvac_runtime", extra={"off_hours_max_h": 1})

    ts_il = _il(2026, 1, 5, 10, 0)  # business hours
    ts_utc = ts_il.astimezone(UTC)
    await add_reading(db, point.id, ts_utc, 0.8)

    outcome = await evaluate_tick(db, now=ts_utc)

    assert outcome.opened == 0
    assert await open_findings_for(db, point.id) == []


def test_il_tz_is_asia_jerusalem():
    assert str(IL_TZ) == "Asia/Jerusalem"


# --- INFO-finding aging (Plan 6 mandate 4) -----------------------------------


@pytest.mark.asyncio
async def test_close_stale_info_findings_closes_past_day_leaves_today_open(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "hvac_runtime", "fraction", 0.1)

    stale = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.RULE,
        severity=FindingSeverity.INFO,
        details={
            "rule": "off_hours_hvac",
            "parameter": "hvac_runtime",
            "value": 0.6,
            "threshold": 1,
            "accumulated_h": 1.2,
            "day": "2026-01-04",
        },
        opened_at=_il(2026, 1, 4, 21, 0).astimezone(UTC),
    )
    today_open = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.RULE,
        severity=FindingSeverity.INFO,
        details={
            "rule": "off_hours_hvac",
            "parameter": "hvac_runtime",
            "value": 0.6,
            "threshold": 1,
            "accumulated_h": 1.5,
            "day": "2026-01-05",
        },
        opened_at=_il(2026, 1, 5, 21, 0).astimezone(UTC),
    )
    db.add_all([stale, today_open])
    await db.commit()

    now = _il(2026, 1, 5, 22, 0).astimezone(UTC)  # still "2026-01-05" in Israel
    closed = await close_stale_info_findings(db, now=now)
    assert closed == 1

    await db.refresh(stale)
    await db.refresh(today_open)
    assert stale.closed_at is not None
    assert today_open.closed_at is None

    # idempotent: a second call the same day is a no-op
    closed_again = await close_stale_info_findings(db, now=now)
    assert closed_again == 0


@pytest.mark.asyncio
async def test_close_stale_info_findings_ignores_non_info_and_already_closed(db):
    eq = await make_equipment(db, BuildingSystem.ELECTRICAL)
    point = await make_point(db, eq, "vibration_rms")

    # a WARNING (non-INFO) finding with a "day"-shaped key must be untouched
    warning = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.RULE,
        severity=FindingSeverity.WARNING,
        details={"rule": "vibration_rms", "parameter": "vibration_rms", "day": "2026-01-01"},
        opened_at=_il(2026, 1, 1, 12, 0).astimezone(UTC),
    )
    # an already-closed INFO finding must stay untouched (closed_at preserved)
    already_closed_at = _il(2026, 1, 2, 12, 0).astimezone(UTC)
    already_closed = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.RULE,
        severity=FindingSeverity.INFO,
        details={"rule": "off_hours_hvac", "parameter": "hvac_runtime", "day": "2026-01-01"},
        opened_at=_il(2026, 1, 1, 21, 0).astimezone(UTC),
        closed_at=already_closed_at,
    )
    db.add_all([warning, already_closed])
    await db.commit()

    now = _il(2026, 1, 5, 12, 0).astimezone(UTC)
    closed = await close_stale_info_findings(db, now=now)
    assert closed == 0

    await db.refresh(warning)
    await db.refresh(already_closed)
    assert warning.closed_at is None
    assert already_closed.closed_at == already_closed_at


@pytest.mark.asyncio
async def test_close_stale_info_findings_then_alert_auto_closes(db):
    """End-to-end with app.engine.alerts.sync_alerts: aging the Finding must
    flow through to `closed_reason="auto"` on the linked Alert, exactly like
    any other hysteresis close (Plan 6 mandate 4).
    """
    from app.engine.alerts import sync_alerts
    from app.models.alert import Alert, AlertStatus

    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "hvac_runtime", "fraction", 0.1)
    finding = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.RULE,
        severity=FindingSeverity.INFO,
        details={
            "rule": "off_hours_hvac",
            "parameter": "hvac_runtime",
            "value": 0.6,
            "threshold": 1,
            "accumulated_h": 1.2,
            "day": "2026-01-04",
        },
        opened_at=_il(2026, 1, 4, 21, 0).astimezone(UTC),
    )
    db.add(finding)
    await db.commit()

    opened_now = _il(2026, 1, 4, 22, 0).astimezone(UTC)
    await sync_alerts(db, now=opened_now)
    alert = (
        await db.execute(select(Alert).where(Alert.finding_id == finding.id))
    ).scalar_one()
    assert alert.status == AlertStatus.OPEN

    next_day = _il(2026, 1, 5, 8, 0).astimezone(UTC)
    closed = await close_stale_info_findings(db, now=next_day)
    assert closed == 1

    await sync_alerts(db, now=next_day)
    await db.refresh(alert)
    assert alert.status == AlertStatus.CLOSED
    assert alert.closed_reason == "auto"
