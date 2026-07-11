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
`app.demo.service.trigger`/`complete_recovery`) is fitted exactly like any
other equipment — the ramp a warped scenario writes into `readings_hourly`
IS real data, so the OLS fit over it is a genuine real-time fit (slope is
per real hour, guards unchanged). What's warp-aware is *display*: when the
tag is present at fit time, `details` additionally carries `warp_factor`
(copied verbatim from `baseline["warp"]`) and `eta_simulated_iso` — the real
ETA converted to simulated time per spec §4.1 ("9 days" rather than "6
minutes"): `eta_simulated = now + (eta_real - now) * warp_factor`. `eta_iso`
(real) is always still present — both values are internally honest; only
the narration layer (`app.llm.provider`) picks which one a viewer sees.
Since `details` is a brand-new dict every refresh (see below) and warp
fields are only added when the tag is present *at that refresh*, a scenario
untagging equipment mid-run (recovery/abort -> `complete_recovery`) makes
the very next refresh drop `warp_factor`/`eta_simulated_iso` automatically
— no separate cleanup path needed.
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
    """Rolling-OLS trend evaluation over `readings_hourly`; mutates trend Findings.

    Deterministic: driven entirely by rows in `readings_hourly` (real-time
    CAgg, so hand-inserted+refreshed test data is visible immediately)
    within `(now - 7d, now]`. Single commit at the end.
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

    for p in points:
        existing = open_findings.get(p.id)
        buckets = buckets_by_point.get(p.id, [])

        if len(buckets) < _MIN_BUCKETS:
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

        fit = _fit_ols(buckets)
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
        warp = (p.baseline or {}).get("warp")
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
