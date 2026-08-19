"""Bearing-defect severity trajectory. Pure function of (instance, t_days) —
no RNG, no wall-clock reads, mirroring backend/app/simulator/signal.py's
determinism discipline: every timestamp is a caller-supplied argument.

Severity is a stochastic-per-instance (not fixed-day) accelerating-growth
model: 0 until the instance's randomized onset day, then an accelerating ramp
(accel_exponent > 1, sampled per instance in instance.py) to 1.0 over the
instance's randomized duration, then plateaus. Accelerating growth is
consistent with real bearing spall-growth behavior (slow initiation, faster
propagation) — see design spec §3.1.
"""
from __future__ import annotations

from synth.instance import CompressorInstance


def severity_at(instance: CompressorInstance, t_days: float) -> float:
    """Severity in [0, 1] at simulated day `t_days`."""
    d = instance.degradation
    if t_days <= d.onset_day:
        return 0.0
    elapsed = t_days - d.onset_day
    frac = min(1.0, elapsed / d.duration_days)
    return frac**d.accel_exponent


def day_at_severity(instance: CompressorInstance, severity: float) -> float:
    """Exact inverse of `severity_at` on the ramp: the simulated day at which
    the trajectory first reaches `severity` (which must be in [0, 1]).

    Because the ramp is strictly increasing, this crossing is unique, so
    callers that need "when does this trajectory cross X" can solve for it in
    closed form instead of stepping a search over `severity_at` — see
    `labels.py`'s RUL derivation.
    """
    d = instance.degradation
    if severity <= 0.0:
        return d.onset_day
    frac = severity ** (1.0 / d.accel_exponent)
    return d.onset_day + frac * d.duration_days
