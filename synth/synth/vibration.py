"""Vibration signal: running-speed baseline + a single dominant bearing
outer-race-defect harmonic (BPFO), scaled by severity (degradation.py). v1
scope is outer-race defects only — the most common real-world bearing fault
mode, see design spec §2/§6 for why this generator starts narrow.

`_defect_rms_contribution`'s severity->amplitude mapping (6.0 * severity**1.3)
is sized to plateau at the same value (baseline 2.2 + 6.0 = 8.2 mm/s) as the
existing demo's bearing_wear storyline
(backend/app/demo/storylines.py::_bearing_wear_curve) — not derived from
that curve, but chosen so a physically-simulated instance and the existing
demo land in the same plausible range for continuity.
"""
from __future__ import annotations

import math

from synth.degradation import severity_at
from synth.instance import CompressorInstance
from synth.noise import deterministic_unit_noise


def bpfo_hz(instance: CompressorInstance) -> float:
    """Ball Pass Frequency Outer race, in Hz."""
    b = instance.bearing
    fr = b.shaft_speed_rpm / 60.0
    ratio = (b.ball_diameter_mm / b.pitch_diameter_mm) * math.cos(math.radians(b.contact_angle_deg))
    return (b.n_balls / 2.0) * fr * (1.0 - ratio)


def _defect_rms_contribution(severity: float) -> float:
    """Added RMS (mm/s) from the bearing defect at this severity."""
    return 6.0 * severity**1.3


def vibration_rms_at(instance: CompressorInstance, t_days: float) -> float:
    """Vibration RMS (mm/s) at simulated day `t_days`. Pure function."""
    severity = severity_at(instance, t_days)
    defect_rms = _defect_rms_contribution(severity)
    noise = 0.15 * deterministic_unit_noise(instance.instance_id, t_days, "vibration")
    baseline = instance.vibration_baseline_mm_s + defect_rms
    return max(0.0, baseline + noise)
