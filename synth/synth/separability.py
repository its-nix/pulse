"""Signal-separability validation: is the compressor's fault signature
actually recoverable from the aggregate it's summed into (design spec §3.5,
ADR 0003 docs/adr/0003-nilm-fault-detection-strategy.md)? Not just "is the
aggregate plausible" — an explicit, measurable detectability check.

Method: spectral SNR at the known sideband frequency versus the average
power of the rest of the spectrum (excluding the fundamental and both known
sideband bins, so the "noise floor" estimate can't be contaminated by the
signal bands themselves regardless of how large BPFO is for a given
instance). This is a baseline metric, not a full disaggregation model — it
quantifies whether the frequency-domain evidence a disaggregation model
would need is actually present above the noise floor. This is also the
software-side counterpart to the physical arduino experiment plan (separate
Todoist task) — the eventual sim2real step re-runs this same method against
real arduino-collected aggregate current data.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from synth.catalog import LINE_FREQ_HZ
from synth.compose import AggregateSample
from synth.instance import CompressorInstance
from synth.vibration import bpfo_hz


@dataclass(frozen=True)
class SeparabilityResult:
    sideband_freq_hz: float
    sideband_power: float
    noise_floor_power: float
    snr: float
    separable: bool


def _band_power(
    waveform: np.ndarray,
    sample_rate_hz: float,
    center_hz: float,
    bandwidth_hz: float,
) -> float:
    n = len(waveform)
    spectrum = np.abs(np.fft.rfft(waveform)) ** 2
    freqs = np.fft.rfftfreq(n, d=1.0 / sample_rate_hz)
    window = (freqs >= center_hz - bandwidth_hz / 2) & (freqs <= center_hz + bandwidth_hz / 2)
    return float(spectrum[window].sum()) if window.any() else 0.0


def _mean_power_excluding_bands(
    waveform: np.ndarray, sample_rate_hz: float, excluded_bands: list[tuple[float, float]]
) -> float:
    n = len(waveform)
    spectrum = np.abs(np.fft.rfft(waveform)) ** 2
    freqs = np.fft.rfftfreq(n, d=1.0 / sample_rate_hz)
    mask = np.ones_like(freqs, dtype=bool)
    for center, bandwidth in excluded_bands:
        mask &= ~((freqs >= center - bandwidth / 2) & (freqs <= center + bandwidth / 2))
    remaining = spectrum[mask]
    return float(remaining.mean()) if remaining.size else 0.0


def evaluate_separability(
    instance: CompressorInstance,
    sample: AggregateSample,
    *,
    sample_rate_hz: float = 2000.0,
    bandwidth_hz: float = 2.0,
    snr_threshold: float = 3.0,
) -> SeparabilityResult:
    """Is the compressor's sideband detectable in the composed aggregate?"""
    f_defect = bpfo_hz(instance)
    sideband_freq = LINE_FREQ_HZ + f_defect
    lower_sideband_freq = LINE_FREQ_HZ - f_defect

    sideband_power = _band_power(
        sample.aggregate_current, sample_rate_hz, sideband_freq, bandwidth_hz
    )
    excluded_bands = [
        (LINE_FREQ_HZ, bandwidth_hz),
        (sideband_freq, bandwidth_hz),
        (lower_sideband_freq, bandwidth_hz),
    ]
    noise_floor_power = _mean_power_excluding_bands(
        sample.aggregate_current, sample_rate_hz, excluded_bands
    )
    snr = sideband_power / noise_floor_power if noise_floor_power > 0 else float("inf")
    return SeparabilityResult(
        sideband_freq_hz=sideband_freq,
        sideband_power=sideband_power,
        noise_floor_power=noise_floor_power,
        snr=snr,
        separable=snr >= snr_threshold,
    )
