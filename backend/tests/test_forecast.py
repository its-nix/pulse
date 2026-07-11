"""Trend forecaster tests (Plan 5 Task 3): OLS guards, refresh, close.

Plan 7 Task 3 extends this: warp-tagged equipment is fitted normally (no
longer skipped) and details gain `warp_factor`/`eta_simulated_iso`.

Plan 7 headline fix (`.superpowers/sdd/plan-7-final-review.md`): equipment
that is both warp-tagged AND covered by an ACTIVE `ScenarioRun` gets its fit
sourced from RAW `readings` bounded to `[run.started_at, now]` instead of
`readings_hourly` — the live-warp fast path tested below.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.engine.forecast import run_forecast
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.reading import Reading
from app.models.scenario import ScenarioRun, ScenarioStatus
from app.models.threshold import ThresholdConfig
from app.models.user import Role, User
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


async def add_raw_readings(
    db, point_id: int, start: datetime, step: timedelta, values: list[float]
) -> None:
    """Insert `values` as RAW `readings` rows only (no CAgg refresh) — the
    live-warp fast path reads `readings` directly, never `readings_hourly`.
    `values[0]` lands at `start`, `values[i]` at `start + i * step`.
    """
    for i, v in enumerate(values):
        db.add(Reading(ts=start + step * i, point_id=point_id, value=v, quality=0))
    await db.flush()
    await db.commit()


async def make_user(db) -> User:
    user = User(
        username=f"user-{uuid4()}", password_hash="x", totp_secret="s",
        role=Role.NATIONAL_MANAGER, display_name="בדיקה",
    )
    db.add(user)
    await db.flush()
    return user


async def make_active_run(
    db,
    equipment: Equipment,
    *,
    warp_factor: float,
    started_at: datetime,
    status: ScenarioStatus = ScenarioStatus.ACTIVE,
) -> ScenarioRun:
    user = await make_user(db)
    run = ScenarioRun(
        storyline="bearing_wear",
        branch_id=equipment.branch_id,
        equipment_id=equipment.id,
        warp_factor=warp_factor,
        status=status,
        started_at=started_at,
        created_by=user.id,
    )
    db.add(run)
    await db.flush()
    await db.commit()
    return run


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


# --- live-warp fast path (Plan 7 headline fix) --------------------------------


@pytest.mark.asyncio
async def test_warp_active_run_fits_raw_ramp_below_hourly_floor(db):
    """The headline fix: warp-tagged equipment covered by an ACTIVE
    ScenarioRun sources its fit from RAW `readings`, not `readings_hourly`
    -- only 12 raw points (well under `_MIN_BUCKETS`=48, but well above
    `_MIN_POINTS_WARP`=8), spanning 11 REAL minutes total, mimicking exactly
    what a compressed ×2016 warp scenario writes live. No `readings_hourly`
    data exists at all here -- the hourly path alone could never fire.
    """
    warp_factor = 2016.0
    eq = await make_equipment(db, BuildingSystem.HVAC, baseline={"warp": warp_factor})
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    started_at = BASE_NOW - timedelta(minutes=11)
    await make_active_run(db, eq, warp_factor=warp_factor, started_at=started_at)

    # Clean 12-point ramp, one reading per real minute, 3.0 -> 6.3.
    values = ramp_values(12, start=3.0, slope=0.3)
    await add_raw_readings(db, point.id, started_at, timedelta(minutes=1), values)

    outcome = await run_forecast(db, now=BASE_NOW)

    assert outcome.opened == 1
    findings = await open_trend_findings_for(db, point.id)
    assert len(findings) == 1
    details = findings[0].details
    assert details["confidence"] >= 0.6
    assert details["warp_factor"] == pytest.approx(warp_factor)

    eta_real = datetime.fromisoformat(details["eta_iso"])
    eta_simulated = datetime.fromisoformat(details["eta_simulated_iso"])
    expected_simulated = BASE_NOW + (eta_real - BASE_NOW) * warp_factor
    assert eta_simulated == expected_simulated
    # Real ETA is minutes out (the whole live-warp point); simulated is
    # stretched to a human-plausible multi-day horizon.
    assert BASE_NOW < eta_real < BASE_NOW + timedelta(minutes=15)
    assert eta_simulated > BASE_NOW + timedelta(days=1)


@pytest.mark.asyncio
async def test_warp_active_run_bound_excludes_pre_ramp_flat_history(db):
    """The `[run.started_at, now]` bound is load-bearing: a long flat
    pre-ramp history sitting in the RAW `readings` table (the exact live
    failure mode -- 167 flat hourly buckets dragging R² to ~0.03) must NOT
    leak into the fit just because it's in the same table. Only the ramp
    inside the bound should be fitted, so R² stays exactly as high as the
    no-history case above.
    """
    warp_factor = 2016.0
    eq = await make_equipment(db, BuildingSystem.HVAC, baseline={"warp": warp_factor})
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    started_at = BASE_NOW - timedelta(minutes=11)
    await make_active_run(db, eq, warp_factor=warp_factor, started_at=started_at)

    # 300 hours of flat pre-ramp backfill, ending 1h before started_at --
    # entirely OUTSIDE the [started_at, now] bound.
    pre_ramp_start = started_at - timedelta(hours=300)
    await add_raw_readings(
        db, point.id, pre_ramp_start, timedelta(hours=1), [3.0] * 300
    )

    # Same clean ramp as the test above, inside the bound.
    values = ramp_values(12, start=3.0, slope=0.3)
    await add_raw_readings(db, point.id, started_at, timedelta(minutes=1), values)

    outcome = await run_forecast(db, now=BASE_NOW)

    assert outcome.opened == 1
    findings = await open_trend_findings_for(db, point.id)
    details = findings[0].details
    # If the pre-ramp flat history had leaked into the fit, R² would
    # collapse toward the live bug's measured ~0.03, well under the 0.6
    # guard -- this proves the bound, not just the fit math.
    assert details["confidence"] >= 0.6
    assert details["warp_factor"] == pytest.approx(warp_factor)


@pytest.mark.asyncio
async def test_warp_finding_closes_when_run_transitions_to_recovering(db):
    """The RECOVERING-transition lifecycle (headline review's Important gap
    I2): a trend finding opened by the fast path must correctly CLOSE, not
    orphan, once its `ScenarioRun` leaves ACTIVE -- even though the warp tag
    itself stays on `equipment.baseline` through ACTIVE -> RECOVERING (only
    `complete_recovery`, RECOVERING -> COMPLETED/ABORTED, removes it; see
    `app.demo.service.complete_recovery`). Once the run is RECOVERING,
    `_active_warp_runs` (ACTIVE-only) no longer covers this equipment, so
    the next `run_forecast` call falls through to the hourly path -- which
    has zero `readings_hourly` buckets for this point (the raw fast-path
    readings were never CAgg-refreshed) -- so the sparse-data guard closes
    the finding that was actually opened by the fast path.
    """
    warp_factor = 2016.0
    eq = await make_equipment(db, BuildingSystem.HVAC, baseline={"warp": warp_factor})
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    started_at = BASE_NOW - timedelta(minutes=11)
    run = await make_active_run(db, eq, warp_factor=warp_factor, started_at=started_at)

    # Clean 12-point ramp via the raw fast path, same shape as the
    # fast-path-opens test above.
    values = ramp_values(12, start=3.0, slope=0.3)
    await add_raw_readings(db, point.id, started_at, timedelta(minutes=1), values)

    outcome1 = await run_forecast(db, now=BASE_NOW)
    assert outcome1.opened == 1
    findings1 = await open_trend_findings_for(db, point.id)
    assert len(findings1) == 1
    original_id = findings1[0].id

    # ACTIVE -> RECOVERING, exactly what `app.demo.service.abort`/the
    # recovery-tick lifecycle does -- the warp tag is NOT removed here
    # (only `complete_recovery`, RECOVERING -> COMPLETED/ABORTED, does that).
    run.status = ScenarioStatus.RECOVERING
    run.recovery_at = BASE_NOW
    await db.flush()
    await db.commit()

    now2 = BASE_NOW + timedelta(minutes=1)
    outcome2 = await run_forecast(db, now=now2)

    assert outcome2.opened == 0
    assert outcome2.refreshed == 0
    assert outcome2.closed == 1
    assert await open_trend_findings_for(db, point.id) == []

    closed = (
        await db.execute(select(Finding).where(Finding.id == original_id))
    ).scalar_one()
    assert closed.closed_at is not None


@pytest.mark.asyncio
async def test_warp_tag_without_active_run_uses_hourly_path(db):
    """A warp tag with NO covering ACTIVE run (stale tag, or a run that
    finished) must NOT take the raw fast path -- falls through to the
    normal hourly path, where sparse-only raw data can't clear
    `_MIN_BUCKETS` and no finding opens, even though the raw points alone
    would have cleared `_MIN_POINTS_WARP`.
    """
    eq = await make_equipment(db, BuildingSystem.HVAC, baseline={"warp": 500.0})
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    values = ramp_values(10, start=3.0, slope=0.3)
    await add_raw_readings(
        db, point.id, BASE_NOW - timedelta(minutes=9), timedelta(minutes=1), values
    )

    outcome = await run_forecast(db, now=BASE_NOW)

    assert outcome.opened == 0
    assert await open_trend_findings_for(db, point.id) == []


@pytest.mark.asyncio
async def test_warp_recovering_run_uses_hourly_path(db):
    """A RECOVERING (not ACTIVE) run must not trigger the fast path either
    -- per the ruling, RECOVERING equipment is decaying back to nominal and
    belongs on the normal hourly path so the guards can correctly close any
    open finding.
    """
    eq = await make_equipment(db, BuildingSystem.HVAC, baseline={"warp": 500.0})
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    started_at = BASE_NOW - timedelta(minutes=11)
    await make_active_run(
        db, eq, warp_factor=500.0, started_at=started_at, status=ScenarioStatus.RECOVERING
    )

    values = ramp_values(10, start=3.0, slope=0.3)
    await add_raw_readings(db, point.id, started_at, timedelta(minutes=1), values)

    outcome = await run_forecast(db, now=BASE_NOW)

    assert outcome.opened == 0
    assert await open_trend_findings_for(db, point.id) == []


@pytest.mark.asyncio
async def test_active_run_without_warp_tag_uses_hourly_path(db):
    """Defensive gate check: an ACTIVE run alone, with no `"warp"` key on
    the equipment's baseline, must not be enough to trigger the fast path
    either -- the gate is a strict AND of both conditions.
    """
    eq = await make_equipment(db, BuildingSystem.HVAC, baseline={})
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)

    started_at = BASE_NOW - timedelta(minutes=11)
    await make_active_run(db, eq, warp_factor=500.0, started_at=started_at)

    values = ramp_values(12, start=3.0, slope=0.3)
    await add_raw_readings(db, point.id, started_at, timedelta(minutes=1), values)

    outcome = await run_forecast(db, now=BASE_NOW)

    assert outcome.opened == 0
    assert await open_trend_findings_for(db, point.id) == []


@pytest.mark.asyncio
async def test_nonwarp_equipment_unaffected_by_unrelated_active_warp_run(db):
    """Regression guard (final review's non-warp-fleet byte-unchanged
    requirement): an unrelated warp-tagged equipment's ACTIVE run existing
    in the same call must not perturb a plain equipment's normal hourly-path
    result one bit -- same ramp/threshold as the original hourly happy path,
    now exercised alongside an active fast-path point in the same
    `run_forecast` call.
    """
    other_eq = await make_equipment(db, BuildingSystem.HVAC, baseline={"warp": 2016.0})
    other_point = await make_point(db, other_eq, "vibration_rms", "mm/s")
    started_at = BASE_NOW - timedelta(minutes=11)
    await make_active_run(db, other_eq, warp_factor=2016.0, started_at=started_at)
    await add_raw_readings(
        db, other_point.id, started_at, timedelta(minutes=1),
        ramp_values(12, start=3.0, slope=0.3),
    )

    eq = await make_equipment(db, BuildingSystem.HVAC)
    point = await make_point(db, eq, "vibration_rms", "mm/s")
    await add_threshold(db, "vibration_rms", warning=4.5, critical=7.1)
    values = ramp_values(168, start=3.0, slope=0.01)
    await add_hourly_series(db, point.id, BASE_NOW, values)

    outcome = await run_forecast(db, now=BASE_NOW)

    # Both points open: the fast-path point (raw ramp) and the plain point
    # (hourly ramp) -- neither interferes with the other's path/guards.
    assert outcome.opened == 2
    findings = await open_trend_findings_for(db, point.id)
    assert len(findings) == 1
    assert "warp_factor" not in findings[0].details
    eta = datetime.fromisoformat(findings[0].details["eta_iso"])
    assert BASE_NOW + timedelta(days=8) < eta < BASE_NOW + timedelta(days=13)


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
