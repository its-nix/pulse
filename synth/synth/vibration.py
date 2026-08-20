"""Vibration channel: a scalar overall-RMS model, in mm/s.

This is deliberately *not* a spectral model. It reports a single broadband
RMS number — the same quantity the live product's deterministic engine
computes and the same quantity the PRD's thresholds (catalog.py, PRD §9.2)
are stated against — so labels derived from it are directly comparable to
what the running system would report. It is a per-instance baseline plus a
severity-scaled defect contribution plus a small sensor-noise term; no
defect frequency (BPFO) appears anywhere in it, because a broadband RMS
integrates over the spectrum rather than resolving it. The spectral,
defect-frequency-resolved view of the same underlying severity state lives in
`current.py` (MCSA sidebands at `f_line +/- BPFO`, using `bearing.bpfo_hz`).

Both channels read the *same* `degradation.severity_at` value for a given
`(instance, t_days)`, so they are guaranteed physically consistent with each
other rather than independently curve-fit (design spec §3.2). v1 scope is
outer-race defects only — see design spec §2/§6 for why this generator starts
narrow.

`_defect_rms_contribution`'s severity->amplitude mapping (6.0 * severity**1.3)
is sized to plateau at the same value (baseline 2.2 + 6.0 = 8.2 mm/s) as the
existing demo's bearing_wear storyline
(backend/app/demo/storylines.py::_bearing_wear_curve) — not derived from
that curve, but chosen so a physically-simulated instance and the existing
demo land in the same plausible range for continuity.
"""
from __future__ import annotations

from synth.degradation import severity_at
from synth.instance import CompressorInstance
from synth.noise import deterministic_unit_noise

DEFECT_RMS_SCALE_MM_S = 6.0
DEFECT_RMS_EXPONENT = 1.3


def _defect_rms_contribution(severity: float) -> float:
    """Added RMS (mm/s) from the bearing defect at this severity."""
    return DEFECT_RMS_SCALE_MM_S * severity**DEFECT_RMS_EXPONENT


def severity_for_defect_rms(defect_rms_mm_s: float) -> float:
    """Exact inverse of `_defect_rms_contribution`: the severity that produces
    `defect_rms_mm_s` of added RMS.

    Kept here, next to the forward mapping, so the two can never drift apart.
    `labels.py` uses it to solve for the severity at which the noiseless RMS
    curve crosses a threshold, in closed form rather than by search. The
    return value is *not* clamped to [0, 1] — a caller asking for more added
    RMS than the model's plateau (`DEFECT_RMS_SCALE_MM_S`) can deliver gets a
    value > 1.0, which is the caller's signal that the trajectory never
    reaches that RMS.
    """
    if defect_rms_mm_s <= 0.0:
        return 0.0
    return (defect_rms_mm_s / DEFECT_RMS_SCALE_MM_S) ** (1.0 / DEFECT_RMS_EXPONENT)


def noiseless_vibration_rms_at(instance: CompressorInstance, t_days: float) -> float:
    """The underlying (sensor-noise-free) vibration RMS at `t_days`.

    This is the ground-truth trajectory; `vibration_rms_at` is a noisy
    observation of it. Labels that reason about the trajectory's future (RUL)
    must use this one — a noise draw is not a property of the trajectory.
    """
    defect_rms = _defect_rms_contribution(severity_at(instance, t_days))
    return instance.vibration_baseline_mm_s + defect_rms


def vibration_rms_at(instance: CompressorInstance, t_days: float) -> float:
    """Observed vibration RMS (mm/s) at simulated day `t_days`.

    The noiseless trajectory plus a deterministic sensor-noise term — what a
    sensor would report. Pure function of `(instance, t_days)`.
    """
    noise = 0.15 * deterministic_unit_noise(instance.instance_id, t_days, "vibration")
    return max(0.0, noiseless_vibration_rms_at(instance, t_days) + noise)
