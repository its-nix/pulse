"""ThresholdConfig + Alert model roundtrips, uniqueness, seeder, INFO severity (Plan 5 Task 1)."""

from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.engine.seed_thresholds import DEFAULT_THRESHOLDS, seed_defaults
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.threshold import ThresholdConfig
from app.scoring.health import DEDUCTIONS, branch_scores


async def make_point(db, system: BuildingSystem = BuildingSystem.ELECTRICAL) -> MonitoringPoint:
    branch = Branch(
        name=f"branch-{uuid4()}", region=Region.CENTER, size=BranchSize.SMALL, address="x"
    )
    db.add(branch)
    await db.flush()
    eq = Equipment(branch_id=branch.id, system=system, kind="panel", label="לוח 1")
    db.add(eq)
    await db.flush()
    point = MonitoringPoint(equipment_id=eq.id, parameter="vibration_rms", unit="mm/s", nominal=2.2)
    db.add(point)
    await db.flush()
    return point


# --- ThresholdConfig -------------------------------------------------------


@pytest.mark.asyncio
async def test_threshold_default_row_roundtrip(db):
    tc = ThresholdConfig(
        parameter="vibration_rms", equipment_id=None, warning=4.5, critical=7.1
    )
    db.add(tc)
    await db.commit()

    stmt = select(ThresholdConfig).where(ThresholdConfig.parameter == "vibration_rms")
    row = (await db.execute(stmt)).scalar_one()
    assert row.equipment_id is None
    assert row.warning == 4.5
    assert row.critical == 7.1
    assert row.extra == {}
    assert row.updated_at is not None


@pytest.mark.asyncio
async def test_threshold_override_row_roundtrip(db):
    point = await make_point(db)
    default = ThresholdConfig(
        parameter="vibration_rms", equipment_id=None, warning=4.5, critical=7.1
    )
    override = ThresholdConfig(
        parameter="vibration_rms", equipment_id=point.equipment_id, warning=5.0, critical=8.0
    )
    db.add_all([default, override])
    await db.commit()

    stmt = select(ThresholdConfig).where(ThresholdConfig.parameter == "vibration_rms")
    rows = (await db.execute(stmt)).scalars().all()
    assert len(rows) == 2
    by_equipment = {r.equipment_id: r for r in rows}
    assert by_equipment[None].warning == 4.5
    assert by_equipment[point.equipment_id].warning == 5.0


@pytest.mark.asyncio
async def test_threshold_default_row_unique(db):
    db.add(ThresholdConfig(parameter="thd", equipment_id=None, warning=5.0, critical=8.0))
    await db.commit()

    db.add(ThresholdConfig(parameter="thd", equipment_id=None, warning=6.0, critical=9.0))
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()


@pytest.mark.asyncio
async def test_threshold_override_row_unique_per_equipment(db):
    point = await make_point(db)
    db.add(
        ThresholdConfig(parameter="thd", equipment_id=point.equipment_id, warning=5.0, critical=8.0)
    )
    await db.commit()

    db.add(
        ThresholdConfig(parameter="thd", equipment_id=point.equipment_id, warning=6.0, critical=9.0)
    )
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()


@pytest.mark.asyncio
async def test_threshold_extra_jsonb_roundtrip(db):
    tc = ThresholdConfig(
        parameter="ups_impedance",
        equipment_id=None,
        warning=None,
        critical=None,
        extra={"baseline_warn_pct": 15, "baseline_crit_pct": 25},
    )
    db.add(tc)
    await db.commit()

    stmt = select(ThresholdConfig).where(ThresholdConfig.parameter == "ups_impedance")
    row = (await db.execute(stmt)).scalar_one()
    assert row.warning is None
    assert row.critical is None
    assert row.extra == {"baseline_warn_pct": 15, "baseline_crit_pct": 25}


# --- Seeder ------------------------------------------------------------


@pytest.mark.asyncio
async def test_seeder_inserts_all_defaults_once(db):
    inserted = await seed_defaults(db)
    assert inserted == len(DEFAULT_THRESHOLDS)

    rows = (await db.execute(select(ThresholdConfig))).scalars().all()
    assert len(rows) == len(DEFAULT_THRESHOLDS)
    assert all(r.equipment_id is None for r in rows)


@pytest.mark.asyncio
async def test_seeder_idempotent(db):
    first = await seed_defaults(db)
    second = await seed_defaults(db)

    assert first == len(DEFAULT_THRESHOLDS)
    assert second == 0

    rows = (await db.execute(select(ThresholdConfig))).scalars().all()
    assert len(rows) == len(DEFAULT_THRESHOLDS)


@pytest.mark.asyncio
async def test_seeder_values_verbatim(db):
    await seed_defaults(db)

    rows = {r.parameter: r for r in (await db.execute(select(ThresholdConfig))).scalars().all()}

    vibration = rows["vibration_rms"]
    assert vibration.warning == 4.5
    assert vibration.critical == 7.1

    ups = rows["ups_impedance"]
    assert ups.warning is None
    assert ups.critical is None
    assert ups.extra == {"baseline_warn_pct": 15, "baseline_crit_pct": 25}

    for phase in ("phase_load_l1", "phase_load_l2", "phase_load_l3"):
        assert rows[phase].warning == 85.0
        assert rows[phase].critical == 95.0

    imbalance = rows["phase_imbalance"]
    assert imbalance.warning is None
    assert imbalance.critical is None
    assert imbalance.extra == {"imbalance_pct": 20}

    thd = rows["thd"]
    assert thd.warning == 5.0
    assert thd.critical == 8.0

    panel_temp = rows["panel_temp"]
    assert panel_temp.warning == 60.0
    assert panel_temp.critical == 75.0

    battery = rows["ups_battery_temp"]
    assert battery.warning == 35.0
    assert battery.critical == 38.0

    humidity = rows["comms_humidity"]
    assert humidity.warning == 65.0
    assert humidity.critical == 75.0

    flood = rows["flood"]
    assert flood.warning is None
    assert flood.critical is None
    assert flood.extra == {"immediate_critical_above": 0}

    comms_temp = rows["comms_temp"]
    assert comms_temp.warning == 27.0
    assert comms_temp.critical == 32.0

    hvac = rows["hvac_runtime"]
    assert hvac.warning is None
    assert hvac.critical is None
    assert hvac.extra == {"off_hours_max_h": 1}


# --- Alert -------------------------------------------------------------


@pytest.mark.asyncio
async def test_alert_roundtrip_fk_chain(db):
    point = await make_point(db)
    finding = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.RULE,
        severity=FindingSeverity.CRITICAL,
        details={"threshold": 7.1},
    )
    db.add(finding)
    await db.flush()

    eq_stmt = select(Equipment).where(Equipment.id == point.equipment_id)
    eq = (await db.execute(eq_stmt)).scalar_one()
    alert = Alert(
        finding_id=finding.id,
        branch_id=eq.branch_id,
        equipment_id=point.equipment_id,
        severity=AlertSeverity.CRITICAL,
        title="רעידה חריגה",
        explanation="הרעידה חצתה את סף הקריטי.",
        recommended_action="לתאם שירות למדחס.",
        narration_source="template",
    )
    db.add(alert)
    await db.commit()

    row = (await db.execute(select(Alert).where(Alert.finding_id == finding.id))).scalar_one()
    assert row.branch_id == eq.branch_id
    assert row.equipment_id == point.equipment_id
    assert row.severity == AlertSeverity.CRITICAL
    assert row.status == AlertStatus.OPEN
    assert row.narration_source == "template"
    assert row.repeat_count == 1
    assert row.opened_at is not None
    assert row.last_seen_at is not None
    assert row.acknowledged_at is None
    assert row.closed_at is None


@pytest.mark.asyncio
async def test_alert_finding_id_unique(db):
    point = await make_point(db)
    finding = Finding(
        monitoring_point_id=point.id, kind=FindingKind.RULE, severity=FindingSeverity.WARNING
    )
    db.add(finding)
    await db.flush()
    eq_stmt = select(Equipment).where(Equipment.id == point.equipment_id)
    eq = (await db.execute(eq_stmt)).scalar_one()

    db.add(
        Alert(
            finding_id=finding.id,
            branch_id=eq.branch_id,
            equipment_id=point.equipment_id,
            severity=AlertSeverity.WARNING,
            title="a",
        )
    )
    await db.commit()

    db.add(
        Alert(
            finding_id=finding.id,
            branch_id=eq.branch_id,
            equipment_id=point.equipment_id,
            severity=AlertSeverity.WARNING,
            title="b",
        )
    )
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()


@pytest.mark.asyncio
async def test_alert_cascade_delete_from_finding(db):
    point = await make_point(db)
    finding = Finding(
        monitoring_point_id=point.id, kind=FindingKind.RULE, severity=FindingSeverity.INFO
    )
    db.add(finding)
    await db.flush()
    eq_stmt = select(Equipment).where(Equipment.id == point.equipment_id)
    eq = (await db.execute(eq_stmt)).scalar_one()
    db.add(
        Alert(
            finding_id=finding.id,
            branch_id=eq.branch_id,
            equipment_id=point.equipment_id,
            severity=AlertSeverity.INFO,
            title="info alert",
        )
    )
    await db.commit()

    await db.delete(finding)
    await db.commit()

    remaining = (await db.execute(select(Alert))).scalars().all()
    assert remaining == []


# --- FindingSeverity.INFO + scoring -------------------------------------


@pytest.mark.asyncio
async def test_finding_info_severity_usable(db):
    point = await make_point(db)
    finding = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.RULE,
        severity=FindingSeverity.INFO,
        details={"off_hours_hours": 1.5},
    )
    db.add(finding)
    await db.commit()

    row = (await db.execute(select(Finding).where(Finding.id == finding.id))).scalar_one()
    assert row.severity == FindingSeverity.INFO


def test_deductions_info_is_zero():
    assert DEDUCTIONS[FindingSeverity.INFO] == 0


@pytest.mark.asyncio
async def test_branch_with_only_info_finding_scores_100_green(db):
    branch = Branch(
        name=f"branch-{uuid4()}", region=Region.CENTER, size=BranchSize.SMALL, address="x"
    )
    db.add(branch)
    await db.flush()
    eq = Equipment(branch_id=branch.id, system=BuildingSystem.HVAC, kind="ahu", label="מזגן 1")
    db.add(eq)
    await db.flush()
    point = MonitoringPoint(
        equipment_id=eq.id, parameter="hvac_runtime", unit="fraction", nominal=0.1
    )
    db.add(point)
    await db.flush()

    db.add(
        Finding(
            monitoring_point_id=point.id,
            kind=FindingKind.RULE,
            severity=FindingSeverity.INFO,
            details={"off_hours_hours": 1.5},
        )
    )
    await db.commit()

    scores = await branch_scores(db, [branch.id])
    bs = scores[branch.id]

    assert bs.score == 100.0
    assert bs.band == "green"
    assert bs.systems["hvac"].score == 100.0
    assert bs.systems["hvac"].band == "green"
