"""NILM aggregate composition: sum the compressor's current with a
background-load model, producing a synthetic panel-level aggregate current —
mirroring how the real signal physically arises (design spec §3.3), instead
of curve-fitting the aggregate directly. Retains per-load ground truth
alongside the aggregate — the point of this module, per ADR 0003
(docs/adr/0003-nilm-fault-detection-strategy.md).

The background load (everything on the panel besides this compressor) is a
simplified stand-in at v1, not individually physically modeled per appliance
— see design spec §3.3 for why that's explicitly deferred. "Simplified" still
has to mean *spectrally realistic enough to be an obstacle*, though: the
background is what `separability.py` has to detect the compressor's sideband
*against*, so a background with no spectral content anywhere except the
fundamental would make composition a no-op for that metric and the metric
would measure nothing. So it has three parts:

1. A business-hours-shaped fundamental at the line frequency (the daily
   duty cycle of the rest of the panel).
2. Odd harmonics of the line frequency, at percent-level amplitudes — the
   signature of nonlinear loads (switch-mode supplies, VFDs, LED drivers),
   which ADR 0003 names as the kind of content a panel model owes. These
   sit at 150/250/350Hz, away from the compressor's 99-145Hz sideband band,
   but they raise the broadband floor a detector has to work above.
3. Broadband measurement/aggregation noise, so the floor is continuous
   rather than a handful of spikes.

All three are deterministic in `(instance_id, t_days)` like everything else
in this package. The amplitudes are tunable per call so a test can construct
a deliberately hostile panel (see `tests/test_separability.py`).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from synth.catalog import LINE_FREQ_HZ
from synth.current import current_waveform_at
from synth.instance import CompressorInstance
from synth.noise import deterministic_noise_vector

#: Odd-harmonic content of the background load, as `(harmonic order, amplitude
#: fraction of the background fundamental)`. Percent-level odd harmonics are
#: the characteristic signature of nonlinear loads on a building panel. These
#: sit at the conservative end of real panel THD; they were sized against the
#: separability harness so that the background is a genuine obstacle (it drops
#: a fully-degraded instance's measured SNR by roughly 5x versus a noiseless
#: background, and it removes the false "separable" readings a bare noise floor
#: produced on *healthy* instances) while still leaving every sampled instance
#: detectable at full severity — the generator's ADR 0003 success criterion.
DEFAULT_BACKGROUND_HARMONICS: tuple[tuple[int, float], ...] = ((3, 0.01), (5, 0.005), (7, 0.003))


@dataclass(frozen=True)
class AggregateSample:
    """One composed aggregate snippet, with the per-load ground truth kept.

    Carries `sample_rate_hz` and `duration_s` because they are properties *of
    this sample* — every consumer that transforms these waveforms into the
    frequency domain needs them, and a consumer that had to be told the rate
    separately could silently be told the wrong one.
    """

    t_days: float
    sample_rate_hz: float
    duration_s: float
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
    background_harmonics: tuple[tuple[int, float], ...] = DEFAULT_BACKGROUND_HARMONICS,
    background_noise_frac: float = 0.005,
    duration_s: float = 0.5,
    sample_rate_hz: float = 2000.0,
) -> AggregateSample:
    """Sum the compressor's current with a background-load waveform at `t_days`.

    `background_harmonics` and `background_noise_frac` set how much spectral
    obstacle the background presents; both are fractions of the background
    fundamental's amplitude. Raising `background_noise_frac` toward 1.0 gives
    a panel noisy enough to bury the compressor's sideband entirely, which is
    how the separability harness is tested against a known-inseparable case.
    """
    compressor_current = current_waveform_at(
        instance, t_days, duration_s=duration_s, sample_rate_hz=sample_rate_hz
    )
    n_samples = len(compressor_current)
    tt = np.arange(n_samples) / sample_rate_hz
    background_amp = _background_amplitude_amps(
        t_days, background_base_amps, background_daily_amp_amps
    )

    background_current = background_amp * np.sin(2 * math.pi * LINE_FREQ_HZ * tt)
    for order, frac in background_harmonics:
        # Each harmonic gets its own phase offset so the background isn't a
        # single cophased spike train, which would be unrealistically peaky.
        phase = math.pi * order / 4.0
        background_current = background_current + background_amp * frac * np.sin(
            2 * math.pi * order * LINE_FREQ_HZ * tt + phase
        )
    if background_noise_frac > 0.0:
        background_current = background_current + deterministic_noise_vector(
            instance.instance_id,
            t_days,
            "background",
            n_samples,
            background_noise_frac * background_amp,
        )

    aggregate = compressor_current + background_current
    return AggregateSample(
        t_days=t_days,
        sample_rate_hz=sample_rate_hz,
        duration_s=duration_s,
        compressor_current=compressor_current,
        background_current=background_current,
        aggregate_current=aggregate,
    )
