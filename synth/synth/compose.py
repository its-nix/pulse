"""NILM aggregate composition: sum the compressor's current with a
background-load model, producing a synthetic panel-level aggregate current —
mirroring how the real signal physically arises (design spec §3.3), instead
of curve-fitting the aggregate directly. Retains per-load ground truth
alongside the aggregate — the point of this module, per ADR 0003
(docs/adr/0003-nilm-fault-detection-strategy.md).

The background load (everything on the panel besides this compressor) is a
simplified stochastic/daily-cycle stand-in at v1, not individually
physically modeled per appliance — see design spec §3.3 for why that's
explicitly deferred.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from synth.catalog import LINE_FREQ_HZ
from synth.current import current_waveform_at
from synth.instance import CompressorInstance


@dataclass(frozen=True)
class AggregateSample:
    t_days: float
    compressor_current: np.ndarray
    background_current: np.ndarray
    aggregate_current: np.ndarray


def _background_amplitude_amps(t_days: float, base_amps: float, daily_amp_amps: float) -> float:
    """Business-hours-shaped background load amplitude (bump centered on
    09:00-17:00), a simplified stand-in for the rest of the panel's loads.
    """
    hour_of_day = (t_days * 24.0) % 24.0
    bump = 0.5 * (math.tanh((hour_of_day - 8.5) * 1.2) - math.tanh((hour_of_day - 17.5) * 1.2))
    return base_amps + daily_amp_amps * bump


def compose_aggregate(
    instance: CompressorInstance,
    t_days: float,
    *,
    background_base_amps: float = 40.0,
    background_daily_amp_amps: float = 15.0,
    duration_s: float = 0.5,
    sample_rate_hz: float = 2000.0,
) -> AggregateSample:
    """Sum the compressor's current with a background-load waveform at `t_days`."""
    compressor_current = current_waveform_at(
        instance, t_days, duration_s=duration_s, sample_rate_hz=sample_rate_hz
    )
    n_samples = len(compressor_current)
    tt = np.arange(n_samples) / sample_rate_hz
    background_amp = _background_amplitude_amps(
        t_days, background_base_amps, background_daily_amp_amps
    )
    background_current = background_amp * np.sin(2 * math.pi * LINE_FREQ_HZ * tt)
    aggregate = compressor_current + background_current
    return AggregateSample(
        t_days=t_days,
        compressor_current=compressor_current,
        background_current=background_current,
        aggregate_current=aggregate,
    )
