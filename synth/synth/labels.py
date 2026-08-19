"""Derived labels: fault-type, RUL, and threshold-state, all computed as
views of one canonical ground-truth severity trajectory (design spec §3.4) —
not separately authored per label type.

Two of these views read different things on purpose. `threshold_state` is an
*observation*: it applies the PRD's thresholds to the noisy vibration RMS a
sensor would actually report at `t_days`, so it is directly comparable to
what the live deterministic engine would compute. `rul_days` is a property of
the *trajectory*: it is the time until the noiseless severity curve crosses
critical, solved in closed form. RUL must not be read off the noisy
observable — doing so makes it non-monotone in time (a later query can return
a larger RUL purely from a different noise draw) and lets a single noise
spike manufacture a finite RUL for an instance that never actually degrades
that far, which is useless as an ML regression target.
"""
from __future__ import annotations

from dataclasses import dataclass

from synth.catalog import VIBRATION_CRITICAL_MM_S, VIBRATION_WARNING_MM_S
from synth.degradation import day_at_severity, severity_at
from synth.instance import CompressorInstance
from synth.vibration import severity_for_defect_rms, vibration_rms_at


@dataclass(frozen=True)
class Labels:
    """All label views at one `(instance, t_days)`.

    `rul_days` is None in two genuinely different situations, which
    `reaches_critical` disambiguates:

    - `reaches_critical=True,  rul_days=None`  — the crossing is in the past;
      this instance is at or beyond critical already.
    - `reaches_critical=False, rul_days=None`  — this instance's trajectory
      plateaus below the critical threshold and never crosses it at all, so
      no finite RUL exists at any `t_days`.
    - `reaches_critical=True,  rul_days=float` — days remaining until the
      crossing.

    `reaches_critical` is a property of the instance, not of `t_days`: it is
    constant across every row generated for the same instance.
    """

    fault_type: str  # "healthy" | "bearing_wear"
    severity: float
    threshold_state: str  # "healthy" | "warning" | "critical"
    rul_days: float | None
    reaches_critical: bool


def _threshold_state(vibration_rms: float) -> str:
    if vibration_rms >= VIBRATION_CRITICAL_MM_S:
        return "critical"
    if vibration_rms >= VIBRATION_WARNING_MM_S:
        return "warning"
    return "healthy"


def _critical_crossing_day(instance: CompressorInstance) -> float | None:
    """The simulated day on which this instance's *noiseless* vibration RMS
    crosses `VIBRATION_CRITICAL_MM_S`, or None if it never does.

    Closed form, exact, and O(1). The noiseless RMS is
    `vibration_baseline_mm_s + defect_rms(severity)`, so the crossing severity
    is the inverse defect-RMS mapping applied to the headroom between the
    instance's baseline and the threshold; the crossing day is then the
    inverse of the severity ramp at that severity. Both inverses live next to
    their forward mappings (`vibration.severity_for_defect_rms`,
    `degradation.day_at_severity`) so they cannot drift out of sync.

    Returns `-inf` in the degenerate case where the instance's baseline alone
    already meets the critical threshold: the trajectory is then at or above
    critical for all time, so the crossing lies before any queryable day.
    """
    headroom_mm_s = VIBRATION_CRITICAL_MM_S - instance.vibration_baseline_mm_s
    if headroom_mm_s <= 0.0:
        return float("-inf")
    crossing_severity = severity_for_defect_rms(headroom_mm_s)
    if crossing_severity > 1.0:
        # The severity ramp plateaus at 1.0, so the defect never contributes
        # enough RMS to reach critical on this instance.
        return None
    return day_at_severity(instance, crossing_severity)


def labels_at(instance: CompressorInstance, t_days: float) -> Labels:
    """All label views for `instance` at `t_days`. Pure function."""
    severity = severity_at(instance, t_days)
    vibration_rms = vibration_rms_at(instance, t_days)
    crossing_day = _critical_crossing_day(instance)
    reaches_critical = crossing_day is not None
    rul_days = (
        crossing_day - t_days if crossing_day is not None and crossing_day > t_days else None
    )
    return Labels(
        fault_type="healthy" if severity == 0.0 else "bearing_wear",
        severity=severity,
        threshold_state=_threshold_state(vibration_rms),
        rul_days=rul_days,
        reaches_critical=reaches_critical,
    )
