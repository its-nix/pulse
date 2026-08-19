"""Derived labels: fault-type, RUL, and threshold-state, all computed as
views of one canonical ground-truth severity trajectory (design spec §3.4) —
not separately authored per label type.
"""
from __future__ import annotations

from dataclasses import dataclass

from synth.catalog import VIBRATION_CRITICAL_MM_S, VIBRATION_WARNING_MM_S
from synth.degradation import severity_at
from synth.instance import CompressorInstance
from synth.vibration import vibration_rms_at


@dataclass(frozen=True)
class Labels:
    fault_type: str  # "healthy" | "bearing_wear"
    severity: float
    threshold_state: str  # "healthy" | "warning" | "critical"
    rul_days: float | None


def _threshold_state(vibration_rms: float) -> str:
    if vibration_rms >= VIBRATION_CRITICAL_MM_S:
        return "critical"
    if vibration_rms >= VIBRATION_WARNING_MM_S:
        return "warning"
    return "healthy"


def _rul_days(instance: CompressorInstance, t_days: float) -> float | None:
    """Simulated days from `t_days` until vibration_rms crosses the critical
    threshold, found by direct search over the known future trajectory
    (0.1-day step; adequate since degradation.py's severity curve is smooth).
    Returns None if already at/past critical, or if critical is never
    reached within a 2-year search horizon (shouldn't happen given
    instance.py's onset/duration sampling ranges, but returning None rather
    than raising keeps this function total).
    """
    current = vibration_rms_at(instance, t_days)
    if current >= VIBRATION_CRITICAL_MM_S:
        return None
    horizon_days = t_days + 730.0
    step = 0.1
    probe = t_days
    while probe <= horizon_days:
        if vibration_rms_at(instance, probe) >= VIBRATION_CRITICAL_MM_S:
            return probe - t_days
        probe += step
    return None


def labels_at(instance: CompressorInstance, t_days: float) -> Labels:
    """All label views for `instance` at `t_days`. Pure function."""
    severity = severity_at(instance, t_days)
    vibration_rms = vibration_rms_at(instance, t_days)
    return Labels(
        fault_type="healthy" if severity == 0.0 else "bearing_wear",
        severity=severity,
        threshold_state=_threshold_state(vibration_rms),
        rul_days=_rul_days(instance, t_days),
    )
