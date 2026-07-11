"""Trend forecaster: rolling OLS over trailing 7d of `readings_hourly` per point.

`run_forecast` is wired as a scheduler job on its own cadence
(`settings.forecast_minutes`, independent of the tick job's cadence). For
each monitoring point whose parameter is one of the three degradation
parameters (`vibration_rms`, `ups_impedance`, `panel_temp`), it:

  1. fetches the trailing 7d of hourly (bucket, avg_value) pairs from the
     real-time `readings_hourly` continuous aggregate,
  2. requires at least `_MIN_BUCKETS` (48, i.e. ~2 days) buckets to even
     attempt a fit — a documented floor against fitting noise-dominated
     sparse data,
  3. fits an OLS line (`numpy.polyfit`, degree 1) over (hours-since-first-
     bucket, avg_value) and computes R² explicitly,
  4. projects the hours-from-`now` until the fitted line reaches the
     parameter's effective critical threshold (equipment override else
     default; `ups_impedance`'s "critical" is baseline-relative, mirroring
     `app.engine.rules._evaluate_ups_impedance`),
  5. opens/refreshes/closes a `kind=TREND` Finding per point when the three
     guards (Plan 5 Global Constraints) do/don't all hold:
     R² >= 0.6, slope > 0, and 0 < ETA <= 30 days.

Findings are looked up by `(monitoring_point_id, kind=TREND)` — one open
trend finding per point (a monitoring point represents exactly one
parameter, so "per point per parameter" collapses to "per point"). Refresh
reassigns `details` to a brand-new dict (not an in-place mutation) so
SQLAlchemy's change tracking picks up the JSONB update without needing
`MutableDict`.

Equipment whose `baseline` JSONB has a `"warp"` key (Plan 7 demo scenarios,
`app.demo.service.trigger`/`complete_recovery`) gets warp-aware *display*:
when the tag is present at fit time, `details` additionally carries
`warp_factor` (copied verbatim from `baseline["warp"]`) and
`eta_simulated_iso` — the real ETA converted to simulated time per spec
§4.1 ("9 days" rather than "6 minutes"): `eta_simulated = now + (eta_real -
now) * warp_factor`. `eta_iso` (real) is always still present — both values
are internally honest; only the narration layer (`app.llm.provider`) picks
which one a viewer sees. Since `details` is a brand-new dict every refresh
(see below) and warp fields are only added when the tag is present *at that
refresh*, a scenario untagging equipment mid-run (recovery/abort ->
`complete_recovery`) makes the very next refresh drop
`warp_factor`/`eta_simulated_iso` automatically — no separate cleanup path
needed.

Live-warp fast path (Plan 7 headline fix, `.superpowers/sdd/plan-7-final-
review.md` "HEADLINE RULING"): a ×2016 warp scenario writes its whole ramp
at REAL timestamps inside ~10 real minutes, nowhere near enough real clock
time to accumulate `_MIN_BUCKETS` (48) hourly `readings_hourly` buckets in
the trailing-7d window — the live gap the ruling names (measured R²≈0.03:
167 flat backfill buckets + 1 partial ramp bucket). So equipment that is
BOTH warp-tagged AND covered by an ACTIVE `ScenarioRun` (over that point's
`equipment_id`) gets its fit sourced from the RAW `readings` table instead,
bounded to `[run.started_at, now]` — the bound is load-bearing: it excludes
the pre-ramp flat backfill history that produced the live R²≈0.03, fitting
only the ramp itself. The floor drops to `_MIN_POINTS_WARP` (8) raw samples.
Everything downstream — `_fit_ols`, `_project_eta`, the R²≥0.6/slope>0/
ETA≤30d guards, and the details+warp-fields construction above — is reused
verbatim; only the *source* of `(timestamp, value)` pairs handed to
`_fit_ols` differs. The gate is strict: a stale/RECOVERING/completed warp
tag with no covering ACTIVE run falls through to the normal hourly path,
where the decaying/sparse series correctly fails the guards and any open
finding closes — "correct for free", no special-casing needed. Non-warp
equipment never queries for an active run at all (see `_active_warp_runs`'s
empty-set short-circuit), so this path is zero-cost for the normal fleet.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.engine.rules import ThresholdMap, effective_thresholds
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Equipment, MonitoringPoint
from app.models.scenario import ScenarioRun, ScenarioStatus

# Mirrors app.engine.rules._DEFAULT_UPS_BASELINE / app.api.branch_detail's
# same fallback for equipment whose baseline JSONB has no
# `ups_impedance_baseline` key.
_DEFAULT_UPS_BASELINE = 8.0

_DEGRADATION_PARAMS: tuple[str, ...] = ("vibration_rms", "ups_impedance", "panel_temp")
_TREND_WINDOW = timedelta(days=7)
_ETA_MAX_HOURS = 30 * 24.0
# Floor against fitting noise-dominated sparse data: below this many hourly
# buckets in the trailing 7d window, don't even attempt a fit.
_MIN_BUCKETS = 48
# Live-warp fast path floor (see module docstring): far lower than
# _MIN_BUCKETS since a ×2016 warp scenario's whole ramp lands in ~10 REAL
# minutes of RAW readings — nowhere near enough real clock time to
# accumulate 48 hourly buckets.
_MIN_POINTS_WARP = 8
_R2_MIN = 0.6
# Floor below which a nominally-positive slope is floating-point noise around
# a flat fit (observed ~1e-18 on an exactly constant series), not a real
# trend — guards against an astronomical (timedelta-overflowing) ETA.
_SLOPE_EPSILON = 1e-6

_HOURLY_SQL = text(
    """
    SELECT point_id, bucket, avg_value
    FROM readings_hourly
    WHERE point_id = ANY(:point_ids)
      AND bucket > :window_start
      AND bucket <= :now
    ORDER BY point_id, bucket
    """
)

_RAW_SQL = text(
    """
    SELECT ts, value
    FROM readings
    WHERE point_id = :point_id
      AND ts >= :started_at
      AND ts <= :now
    ORDER BY ts
    """
)


@dataclass
class ForecastOutcome:
    """Counts of trend findings opened/refreshed/closed by one `run_forecast` call."""

    opened: int = 0
    refreshed: int = 0
    closed: int = 0


@dataclass(frozen=True)
class _Fit:
    slope_per_hour: float
    intercept: float
    r2: float
    t0: datetime


async def _degradation_points(db: AsyncSession) -> list[Any]:
    """Monitoring points for the three degradation parameters (warped equipment included).

    `Equipment.baseline` is carried alongside for two reasons: `ups_impedance`'s
    baseline-relative critical threshold (`_critical_threshold`), and, since
    Plan 7, the `"warp"` key that drives the simulated-ETA fields below.
    """
    stmt = (
        select(
            MonitoringPoint.id,
            MonitoringPoint.parameter,
            MonitoringPoint.equipment_id,
            Equipment.baseline,
        )
        .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
        .where(MonitoringPoint.parameter.in_(_DEGRADATION_PARAMS))
    )
    return list((await db.execute(stmt)).all())


async def _load_open_trend_findings(db: AsyncSession, point_ids: list[int]) -> dict[int, Finding]:
    if not point_ids:
        return {}
    stmt = select(Finding).where(
        Finding.monitoring_point_id.in_(point_ids),
        Finding.kind == FindingKind.TREND,
        Finding.closed_at.is_(None),
    )
    rows = (await db.execute(stmt)).scalars().all()
    return {f.monitoring_point_id: f for f in rows}


async def _fetch_hourly_buckets(
    db: AsyncSession, point_ids: list[int], window_start: datetime, now: datetime
) -> dict[int, list[tuple[datetime, float]]]:
    """Trailing-window hourly buckets for ALL `point_ids` in one round trip.

    Batched the same way `_degradation_points`/`_load_open_trend_findings`
    already are, instead of one query per point (N+1 at fleet scale).
    """
    if not point_ids:
        return {}
    rows = (
        await db.execute(
            _HOURLY_SQL, {"point_ids": point_ids, "window_start": window_start, "now": now}
        )
    ).all()
    buckets_by_point: dict[int, list[tuple[datetime, float]]] = {}
    for r in rows:
        buckets_by_point.setdefault(r.point_id, []).append((r.bucket, r.avg_value))
    return buckets_by_point


async def _fetch_raw_points(
    db: AsyncSession, point_id: int, started_at: datetime, now: datetime
) -> list[tuple[datetime, float]]:
    """RAW minute-cadence readings for one point, bounded to `[started_at, now]`.

    The bound is load-bearing (Plan 7 headline fix): it excludes the
    pre-ramp flat backfill history a warped equipment already has, which is
    exactly what drove the live R²≈0.03 failure the hourly path hits under a
    compressed warp ramp (`.superpowers/sdd/plan-7-final-review.md`).
    `started_at` is always the covering ACTIVE `ScenarioRun.started_at`,
    never a fixed trailing window — a fixed window wide enough to reach
    `_MIN_POINTS_WARP` early in a run would re-import the same flat
    wash-out.

    One query per fast-path point, not batched like `_fetch_hourly_buckets`:
    the number of concurrently ACTIVE warp runs in a live demo is small
    (`ScenarioRun`'s own docstring: "at most a handful concurrently"), so
    this isn't the fleet-scale N+1 the batched hourly path guards against.
    """
    rows = (
        await db.execute(_RAW_SQL, {"point_id": point_id, "started_at": started_at, "now": now})
    ).all()
    return [(r.ts, r.value) for r in rows]


async def _active_warp_runs(db: AsyncSession, equipment_ids: set[int]) -> dict[int, ScenarioRun]:
    """ACTIVE `ScenarioRun`s for warp-tagged equipment, one query, by equipment_id.

    Deliberately ACTIVE-only, not ACTIVE+RECOVERING (unlike
    `app.simulator.overlay.load_active_runs`): per the headline fix's ruling,
    a RECOVERING run's equipment is decaying back toward nominal, and that
    case — along with a stale warp tag with no covering run at all — must
    fall through to the normal hourly path, where the guards correctly fail
    on the decaying/sparse series and any open finding closes on its own.

    No-op (no query) when `equipment_ids` is empty, so a fleet with zero
    warp-tagged equipment never pays for this call — the normal hourly path
    stays exactly as cheap as before this fix.
    """
    if not equipment_ids:
        return {}
    stmt = select(ScenarioRun).where(
        ScenarioRun.equipment_id.in_(equipment_ids),
        ScenarioRun.status == ScenarioStatus.ACTIVE,
    )
    rows = (await db.execute(stmt)).scalars().all()
    return {r.equipment_id: r for r in rows if r.equipment_id is not None}


def _critical_threshold(
    parameter: str,
    thresholds: ThresholdMap,
    equipment_id: int,
    baseline: dict[str, Any] | None,
) -> float | None:
    th = thresholds.get(parameter, equipment_id)
    if th is None:
        return None
    if parameter == "ups_impedance":
        base = float((baseline or {}).get("ups_impedance_baseline", _DEFAULT_UPS_BASELINE))
        crit_pct = th.extra.get("baseline_crit_pct", 25)
        return base * (1 + crit_pct / 100)
    return th.critical


def _fit_ols(buckets: list[tuple[datetime, float]]) -> _Fit | None:
    """OLS fit of avg_value against hours-since-first-bucket; R² computed explicitly."""
    if len(buckets) < 2:
        return None
    t0 = buckets[0][0]
    x = np.array([(ts - t0).total_seconds() / 3600.0 for ts, _ in buckets])
    y = np.array([value for _, value in buckets])
    slope, intercept = np.polyfit(x, y, 1)
    y_hat = slope * x + intercept
    ss_res = float(np.sum((y - y_hat) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
    return _Fit(slope_per_hour=float(slope), intercept=float(intercept), r2=r2, t0=t0)


def _project_eta(fit: _Fit, threshold: float, now: datetime) -> tuple[float, datetime] | None:
    """(hours-from-now, ISO-ready timestamp) the fitted line reaches `threshold`.

    None if the line isn't rising (slope <= 0) or has already reached/passed
    the threshold as of `now` (eta_hours <= 0) — the forecaster only reports
    future crossings; an already-crossed value is the rule evaluator's job.
    """
    if fit.slope_per_hour <= _SLOPE_EPSILON:
        return None
    x_now = (now - fit.t0).total_seconds() / 3600.0
    value_at_now = fit.intercept + fit.slope_per_hour * x_now
    eta_hours = (threshold - value_at_now) / fit.slope_per_hour
    if eta_hours <= 0:
        return None
    return eta_hours, now + timedelta(hours=eta_hours)


def _guards_pass(fit: _Fit | None, projection: tuple[float, datetime] | None) -> bool:
    if fit is None or projection is None:
        return False
    eta_hours, _eta_ts = projection
    return fit.r2 >= _R2_MIN and eta_hours <= _ETA_MAX_HOURS


async def run_forecast(db: AsyncSession, *, now: datetime) -> ForecastOutcome:
    """Rolling-OLS trend evaluation over `readings_hourly` (or, for a live-warp
    fast-path point, over RAW `readings`); mutates trend Findings.

    Deterministic: driven entirely by rows in `readings_hourly` within
    `(now - 7d, now]`, EXCEPT for equipment that is both warp-tagged and
    covered by an ACTIVE `ScenarioRun`, which is sourced from RAW `readings`
    bounded to `[run.started_at, now]` instead (module docstring, "Live-warp
    fast path"). Single commit at the end.
    """
    outcome = ForecastOutcome()
    thresholds = await effective_thresholds(db)
    window_start = now - _TREND_WINDOW

    points = await _degradation_points(db)
    if not points:
        return outcome

    point_ids = [p.id for p in points]
    open_findings = await _load_open_trend_findings(db, point_ids)
    buckets_by_point = await _fetch_hourly_buckets(db, point_ids, window_start, now)

    # Gate strictly on (warp tag present AND an ACTIVE run covers this
    # equipment) — see _active_warp_runs. Empty set short-circuits to a
    # no-op, so a fleet with zero warp-tagged equipment pays no extra query.
    warp_equipment_ids = {
        p.equipment_id for p in points if (p.baseline or {}).get("warp") is not None
    }
    active_warp_runs = await _active_warp_runs(db, warp_equipment_ids)

    for p in points:
        existing = open_findings.get(p.id)
        warp = (p.baseline or {}).get("warp")
        run = active_warp_runs.get(p.equipment_id) if warp is not None else None

        if run is not None:
            # Live-warp fast path (Plan 7 headline fix): RAW readings bounded
            # to [run.started_at, now] — see _fetch_raw_points.
            fit_points = await _fetch_raw_points(db, p.id, run.started_at, now)
            min_points = _MIN_POINTS_WARP
        else:
            fit_points = buckets_by_point.get(p.id, [])
            min_points = _MIN_BUCKETS

        if len(fit_points) < min_points:
            if existing is not None:
                existing.closed_at = now
                outcome.closed += 1
            continue

        crit = _critical_threshold(p.parameter, thresholds, p.equipment_id, p.baseline)
        if crit is None:
            if existing is not None:
                existing.closed_at = now
                outcome.closed += 1
            continue

        fit = _fit_ols(fit_points)
        # Only bother projecting an ETA once R² already clears the bar — also
        # sidesteps computing a (possibly astronomical) ETA for a fit whose
        # "positive" slope is floating-point noise around a flat series.
        projection = _project_eta(fit, crit, now) if fit is not None and fit.r2 >= _R2_MIN else None

        if not _guards_pass(fit, projection):
            if existing is not None:
                existing.closed_at = now
                outcome.closed += 1
            continue

        assert fit is not None and projection is not None  # narrowed by _guards_pass
        _eta_hours, eta_ts = projection
        details: dict[str, Any] = {
            "rule": "trend",
            "parameter": p.parameter,
            "slope_per_hour": fit.slope_per_hour,
            "eta_iso": eta_ts.isoformat(),
            "confidence": fit.r2,
            "threshold": crit,
        }
        if warp is not None:
            warp_factor = float(warp)
            # Spec §4.1: "the forecaster computes its fit in real time and
            # converts the ETA to simulated time by multiplying by the
            # factor before display" — the real-time-until-crossing delta
            # (eta_ts - now), stretched by warp_factor and re-anchored at
            # now. warp_factor > 1 means the curve moves faster in real
            # time than it appears to the viewer, so eta_simulated is
            # LATER (further out) than eta_iso, not sooner.
            eta_simulated = now + (eta_ts - now) * warp_factor
            details["warp_factor"] = warp_factor
            details["eta_simulated_iso"] = eta_simulated.isoformat()

        if existing is None:
            finding = Finding(
                monitoring_point_id=p.id,
                kind=FindingKind.TREND,
                severity=FindingSeverity.TREND,
                details=details,
                opened_at=now,
            )
            db.add(finding)
            await db.flush()
            outcome.opened += 1
        else:
            existing.details = details
            outcome.refreshed += 1

    await db.commit()
    return outcome
