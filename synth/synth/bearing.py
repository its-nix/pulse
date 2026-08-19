"""Bearing defect kinematics: the characteristic fault frequencies that fall
out of a rolling-element bearing's geometry and shaft speed.

These are *kinematic* quantities — pure functions of `BearingParams` — not
part of either the vibration or the current signal model. They live in their
own module because both channels consume them: `current.py` places its MCSA
sidebands at `f_line +/- BPFO`, and `separability.py` uses the same frequency
to place its spectral analysis bands. Keeping them here avoids the electrical
model importing a bearing constant from the vibration model (or vice versa).

v1 models outer-race defects only (BPFO) — the most common real-world bearing
fault mode; see design spec §2/§6 for why this generator starts narrow. BPFI /
BSF / FTF are the natural extensions and would be added alongside `bpfo_hz`.
"""
from __future__ import annotations

import math

from synth.instance import CompressorInstance


def bpfo_hz(instance: CompressorInstance) -> float:
    """Ball Pass Frequency Outer race, in Hz.

    Standard bearing kinematics: `(n/2) * f_shaft * (1 - (d/D) * cos(theta))`
    for `n` rolling elements, ball diameter `d`, pitch diameter `D`, and
    contact angle `theta`. Pure function of the instance's bearing geometry —
    independent of severity and of `t_days`, since a defect changes how much
    energy appears at this frequency, not where the frequency itself sits.
    """
    b = instance.bearing
    fr = b.shaft_speed_rpm / 60.0
    ratio = (b.ball_diameter_mm / b.pitch_diameter_mm) * math.cos(math.radians(b.contact_angle_deg))
    return (b.n_balls / 2.0) * fr * (1.0 - ratio)
