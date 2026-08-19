"""Randomized per-instance compressor parameters. Sampling uses numpy's
Generator (seeded explicitly, no global RNG state) so instance generation is
reproducible. Evaluating an already-sampled instance's signals at a given
time is a separate, pure step done by other modules (degradation.py,
vibration.py, current.py) — this module only produces the frozen parameter
set those functions read.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class MotorParams:
    rated_power_w: float
    line_voltage_v: float
    power_factor: float


@dataclass(frozen=True)
class BearingParams:
    shaft_speed_rpm: float
    n_balls: int
    ball_diameter_mm: float
    pitch_diameter_mm: float
    contact_angle_deg: float


@dataclass(frozen=True)
class DegradationParams:
    onset_day: float
    duration_days: float
    accel_exponent: float


@dataclass(frozen=True)
class CompressorInstance:
    instance_id: str
    motor: MotorParams
    bearing: BearingParams
    degradation: DegradationParams
    vibration_baseline_mm_s: float
    sideband_modulation_depth: float


def sample_instance(instance_id: str, seed: int) -> CompressorInstance:
    """Draw one randomized compressor instance. Pure function of (instance_id, seed)."""
    rng = np.random.default_rng(seed)
    motor = MotorParams(
        rated_power_w=float(rng.uniform(5_000.0, 15_000.0)),
        line_voltage_v=400.0,
        power_factor=float(rng.uniform(0.80, 0.90)),
    )
    bearing = BearingParams(
        # 4-pole 50Hz induction motor (sync speed 1500rpm) with small slip
        shaft_speed_rpm=float(rng.uniform(1_440.0, 1_480.0)),
        n_balls=int(rng.integers(6, 10)),
        ball_diameter_mm=float(rng.uniform(7.0, 12.0)),
        pitch_diameter_mm=float(rng.uniform(35.0, 55.0)),
        contact_angle_deg=0.0,  # deep-groove ball bearing, radial load only
    )
    degradation = DegradationParams(
        onset_day=float(rng.uniform(0.0, 20.0)),
        duration_days=float(rng.uniform(7.0, 30.0)),
        accel_exponent=float(rng.uniform(1.1, 1.6)),
    )
    return CompressorInstance(
        instance_id=instance_id,
        motor=motor,
        bearing=bearing,
        degradation=degradation,
        vibration_baseline_mm_s=float(rng.normal(2.2, 0.3)),
        sideband_modulation_depth=float(rng.uniform(0.01, 0.03)),
    )
