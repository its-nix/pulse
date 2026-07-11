"""Trend forecaster tests (Plan 5 Task 3): OLS guards, refresh, close.

Plan 7 Task 3 extends this: warp-tagged equipment is fitted normally (no
longer skipped) and details gain `warp_factor`/`eta_simulated_iso`.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.engine.forecast import run_forecast
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.reading import Reading
from app.models.threshold import ThresholdConfig
from app.simulator.backfill import _refresh_caggs

BASE_NOW = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)


async def make_equipment(
    db, system: BuildingSystem = BuildingSystem.HVAC, baseline: dict | None = None
) -> Equipment:
    branch = Branch(
        name=f"branch-{uuid4()}", region=Region.CENTER, size=BranchSize.SMALL, address="x"
    )
    db.add(branch)
    await db.flush()
    eq = Equipment(
        branch_id=branch.id,
        system=system,
        kind="compressor",
        label="מדחס 1",
        baseline=baseline or {},
    )
    db.add(eq)
    await db.flush()
    return eq


async def make_point(db, equipment: Equipment, parameter: str, unit: str = "u") -> MonitoringPoint:
    point = MonitoringPoint(equipment_id=equipment.id, parameter=parameter, unit=unit, nominal=1.0)
    db.add(point)
    await db.flush()
    return point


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


async def add_hourly_series(db, point_id: int, end: datetime, values: list[float]) -> None:
    """Insert one reading per hour; values[-1] lands exactly at `end`, values[0] at end-(n-1)h."""
    n = len(values)
    for i, v in enumerate(values):
        ts = end - timedelta(hours=(n - 1 - i))
        db.add(Reading(ts=ts, point_id=point_id, value=v, quality=0))
    await db.flush()
    await db.commit()
    await _refresh_caggs(db)


async def open_trend_findings_for(db, point_id: int) -> list[Finding]:
    rows = (
        await db.execute(
            select(Finding).where(
                Finding.monitoring_point_id == point_id,
                Finding.kind == FindingKind.TREND,
                Finding.closed_at.is_(None),
            )
        )
    ).scalars().all()
    return list(rows)


def ramp_values(n: int, start: float, slope: float) -> list[float]:
    return [start + slope * i for i in range(n)]


# --- opens on a clean trending ramp -----------------------------------------


@pytest.mark.asyncio
async def test_ramp_opens_with_sane_eta_and_confidence(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    # 168 hourly points (exactly a trailing 7d window), slope 0.01/hr, ending well
    # under the 7.1 critical threshold so the crossing is a genuine future projection.
    values = ramp_values(168, start=3.0, slope=0.01)
    await add_hourly_series(db, point.id, BASE_NOW, values)

    outcome = await run_forecast(db, now=BASE_NOW)

    assert outcome.opened == 1
    assert outcome.refreshed == 0
    assert outcome.closed == 0

    findings = await open_trend_findings_for(db, point.id)
    assert len(findings) == 1
    f = findings[0]
    assert f.kind == FindingKind.TREND
    assert f.severity == FindingSeverity.TREND
    details = f.details
    assert details["rule"] == "trend"
    assert details["parameter"] == "vibration_rms"
    assert details["confidence"] >= 0.6
    assert details["slope_per_hour"] == pytest.approx(0.01, abs=1e-3)
    assert details["threshold"] == 7.1

    eta = datetime.fromisoformat(details["eta_iso"])
    # last value ~4.67, needs ~243h (~10.1 days) at slope 0.01/hr to reach 7.1
    assert BASE_NOW + timedelta(days=8) < eta < BASE_NOW + timedelta(days=13)


# --- flat series: nothing ----------------------------------------------------


@pytest.mark.asyncio
async def test_flat_series_no_finding(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    values = [5.0] * 168
    await add_hourly_series(db, point.id, BASE_NOW, values)

    outcome = await run_forecast(db, now=BASE_NOW)

    assert outcome.opened == 0
    assert outcome.refreshed == 0
    assert outcome.closed == 0
    assert await open_trend_findings_for(db, point.id) == []


# --- noisy/oscillating series: R² guard rejects -----------------------------


@pytest.mark.asyncio
async def test_low_r2_oscillating_series_no_finding(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    # perfectly alternating -> zero linear trend, zero R² (no variance explained)
    values = [4.0 if i % 2 == 0 else 6.0 for i in range(168)]
    await add_hourly_series(db, point.id, BASE_NOW, values)

    outcome = await run_forecast(db, now=BASE_NOW)

    assert outcome.opened == 0
    assert await open_trend_findings_for(db, point.id) == []


# --- positive slope but ETA beyond 30 days: nothing -------------------------


@pytest.mark.asyncio
async def test_slope_positive_but_eta_too_far_no_finding(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    # tiny slope: ~3400 days to reach 7.1 from ~3.0
    values = ramp_values(168, start=3.0, slope=0.00005)
    await add_hourly_series(db, point.id, BASE_NOW, values)

    outcome = await run_forecast(db, now=BASE_NOW)

    assert outcome.opened == 0
    assert await open_trend_findings_for(db, point.id) == []


# --- <48 buckets: nothing ----------------------------------------------------


@pytest.mark.asyncio
async def test_sparse_data_below_floor_no_finding(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    values = ramp_values(10, start=3.0, slope=0.05)  # would cross 7.1 fast, but too sparse
    await add_hourly_series(db, point.id, BASE_NOW, values)

    outcome = await run_forecast(db, now=BASE_NOW)

    assert outcome.opened == 0
    assert await open_trend_findings_for(db, point.id) == []


# --- warp-tagged equipment: fitted normally, both ETAs in details ------------


@pytest.mark.asyncio
async def test_warp_tagged_equipment_fits_normally_with_both_etas(db):
    """Plan 7: warped equipment is fitted like any other — no more skip.

    Details gain `warp_factor` (verbatim from `baseline["warp"]`) and
    `eta_simulated_iso` = now + (eta_real - now) * warp_factor; `eta_iso`
    (real) stays exactly what the unwarped fit would have produced.
    """
    warp_factor = 2016.0
    eq = await make_equipment(db, BuildingSystem.HVAC, baseline={"warp": warp_factor})
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    values = ramp_values(168, start=3.0, slope=0.01)  # same ramp as the unwarped-fit test
    await add_hourly_series(db, point.id, BASE_NOW, values)

    outcome = await run_forecast(db, now=BASE_NOW)

    assert outcome.opened == 1
    findings = await open_trend_findings_for(db, point.id)
    assert len(findings) == 1
    details = findings[0].details

    assert details["warp_factor"] == pytest.approx(warp_factor)
    eta_real = datetime.fromisoformat(details["eta_iso"])
    eta_simulated = datetime.fromisoformat(details["eta_simulated_iso"])
    expected_simulated = BASE_NOW + (eta_real - BASE_NOW) * warp_factor
    assert eta_simulated == expected_simulated
    # Sanity: with a ~10-day real ETA stretched by a ×2016 factor, the
    # simulated horizon is wildly further out than the real one (the whole
    # point — the viewer sees a plausible-feeling far-future date instead
    # of an alarming near-instant one).
    assert eta_simulated > eta_real


@pytest.mark.asyncio
async def test_untagged_equipment_has_no_warp_fields(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    values = ramp_values(168, start=3.0, slope=0.01)
    await add_hourly_series(db, point.id, BASE_NOW, values)

    outcome = await run_forecast(db, now=BASE_NOW)

    assert outcome.opened == 1
    findings = await open_trend_findings_for(db, point.id)
    assert "warp_factor" not in findings[0].details
    assert "eta_simulated_iso" not in findings[0].details


@pytest.mark.asyncio
async def test_refresh_drops_warp_fields_after_untag(db):
    """Recovery/abort untags `Equipment.baseline["warp"]` mid-run (Task 1/2's
    `complete_recovery`); the next forecaster refresh must reflect that —
    `details` is a brand-new dict every refresh, so simply not being tagged
    at fit time is sufficient to drop both warp keys, with no separate
    cleanup path.
    """
    eq = await make_equipment(db, BuildingSystem.HVAC, baseline={"warp": 500.0})
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    values = ramp_values(168, start=3.0, slope=0.01)
    await add_hourly_series(db, point.id, BASE_NOW, values)

    outcome1 = await run_forecast(db, now=BASE_NOW)
    assert outcome1.opened == 1
    findings1 = await open_trend_findings_for(db, point.id)
    original_id = findings1[0].id
    assert "warp_factor" in findings1[0].details

    # Untag (recovery/abort completed) and refresh with a steepened fit so
    # the row is still guaranteed to refresh (same trick as
    # test_still_trending_refreshes_existing_row).
    eq.baseline = {}
    await db.flush()
    now2 = BASE_NOW + timedelta(hours=1)
    await add_hourly_series(db, point.id, now2, [3.0 + 0.01 * 168 + 1.0])

    outcome2 = await run_forecast(db, now=now2)

    assert outcome2.opened == 0
    assert outcome2.refreshed == 1
    findings2 = await open_trend_findings_for(db, point.id)
    assert len(findings2) == 1
    assert findings2[0].id == original_id
    assert "warp_factor" not in findings2[0].details
    assert "eta_simulated_iso" not in findings2[0].details


# --- ups_impedance uses baseline-relative critical ---------------------------


@pytest.mark.asyncio
async def test_ups_impedance_baseline_relative_critical(db):
    eq = await make_equipment(
        db, BuildingSystem.UPS, baseline={"ups_impedance_baseline": 10.0}
    )
    point = await make_point(db, eq, "ups_impedance", "mΩ")
    await add_threshold(
        db, "ups_impedance", extra={"baseline_warn_pct": 15, "baseline_crit_pct": 25}
    )

    # crit = 10 * 1.25 = 12.5; ramp from 8.0 with slope reaching it well within 30d
    values = ramp_values(168, start=8.0, slope=0.01)
    await add_hourly_series(db, point.id, BASE_NOW, values)

    outcome = await run_forecast(db, now=BASE_NOW)

    assert outcome.opened == 1
    findings = await open_trend_findings_for(db, point.id)
    assert findings[0].details["parameter"] == "ups_impedance"
    assert findings[0].details["threshold"] == pytest.approx(12.5)


# --- refresh: still trending updates the same row ----------------------------


@pytest.mark.asyncio
async def test_still_trending_refreshes_existing_row(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    values = ramp_values(168, start=3.0, slope=0.01)
    await add_hourly_series(db, point.id, BASE_NOW, values)

    outcome1 = await run_forecast(db, now=BASE_NOW)
    assert outcome1.opened == 1
    findings1 = await open_trend_findings_for(db, point.id)
    original_id = findings1[0].id
    original_eta = findings1[0].details["eta_iso"]

    # advance one more hour with a jump above the extrapolated line: still
    # trending (guards still pass) but the fit visibly steepens, so the
    # refreshed details (slope/eta/confidence) actually drift.
    now2 = BASE_NOW + timedelta(hours=1)
    await add_hourly_series(db, point.id, now2, [3.0 + 0.01 * 168 + 1.0])

    outcome2 = await run_forecast(db, now=now2)

    assert outcome2.opened == 0
    assert outcome2.refreshed == 1
    assert outcome2.closed == 0
    findings2 = await open_trend_findings_for(db, point.id)
    assert len(findings2) == 1
    assert findings2[0].id == original_id
    assert findings2[0].details["eta_iso"] != original_eta


# --- trend gone: closes the existing row -------------------------------------


@pytest.mark.asyncio
async def test_trend_gone_closes_existing_row(db):
    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    values = ramp_values(168, start=3.0, slope=0.01)
    await add_hourly_series(db, point.id, BASE_NOW, values)

    outcome1 = await run_forecast(db, now=BASE_NOW)
    assert outcome1.opened == 1

    # 200 hours of a flat tail after the ramp: the trailing-7d window at now2
    # is fully inside the flat region, killing both slope and R².
    last_value = values[-1]
    now2 = BASE_NOW + timedelta(hours=200)
    await add_hourly_series(db, point.id, now2, [last_value] * 200)

    outcome2 = await run_forecast(db, now=now2)

    assert outcome2.opened == 0
    assert outcome2.refreshed == 0
    assert outcome2.closed == 1
    assert await open_trend_findings_for(db, point.id) == []
