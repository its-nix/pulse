"""Signal-separability validation: is the compressor's fault signature
actually recoverable from the aggregate it's summed into (design spec §3.5,
ADR 0003 docs/adr/0003-nilm-fault-detection-strategy.md)? Not just "is the
aggregate plausible" — an explicit, measurable detectability check.

Method: spectral SNR at the known sideband frequency versus the average
power of the rest of the spectrum (excluding the fundamental and both known
sideband bins, so the "noise floor" estimate can't be contaminated by the
signal bands themselves). Note that the *lower* sideband must be excluded at
`abs(f_line - f_defect)`, not `f_line - f_defect`: BPFO exceeds the 50Hz line
frequency for nearly every sampled instance, and a real spectrum folds the
negative difference frequency back onto its absolute value. Taking the signed
difference would put the exclusion band at a negative center that matches no
`rfftfreq` bin — a silent no-op that leaves the lower sideband's energy
sitting in the very noise floor it was meant to be kept out of, understating
SNR.

Known limits of this baseline metric, so nobody over-reads a single number:
the sideband band is one FFT bin wide at the default settings, so its
pure-noise null distribution is Exponential(1) — an instance with *no*
recoverable sideband still reads above the default `snr_threshold` of 3.0
about e^-3 ~ 5% of the time. That is fine for the population-level question
this harness exists to answer ("does the generator produce separable data?"),
but a per-instance verdict should not be treated as certain, and any suite
asserting on inseparability should do it over a spread of instances rather
than one. Averaging several snippets per instance, or a wider band with a
matched-filter weighting, is the obvious upgrade if that ever matters.

This is a baseline metric, not a full disaggregation model — it
quantifies whether the frequency-domain evidence a disaggregation model
would need is actually present above the noise floor. This is also the
software-side counterpart to the physical arduino experiment plan (separate
Todoist task) — the eventual sim2real step re-runs this same method against
real arduino-collected aggregate current data.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from synth.bearing import bpfo_hz
from synth.catalog import LINE_FREQ_HZ
from synth.compose import AggregateSample
from synth.instance import CompressorInstance


@dataclass(frozen=True)
class SeparabilityResult:
    """`snr` is the sideband band's total power over the total power the noise
    floor alone would put in a band of that width, so it is dimensionless,
    independent of the analysis bandwidth, and equal to ~1.0 when the band
    holds nothing but noise. `sideband_power` is the band total; is
    `noise_floor_power` the per-bin mean of everything outside the excluded
    bands, so the two are not directly comparable without that bin scaling.
    """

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
) -> tuple[float, int]:
    """Total power in the band, and how many FFT bins that band spans.

    The bin count is returned because the caller compares this total against
    a *per-bin* noise-floor mean and must scale one to the other; without it
    the ratio would grow with `bandwidth_hz` and a pure-noise band would score
    roughly its own bin count.
    """
    n = len(waveform)
    spectrum = np.abs(np.fft.rfft(waveform)) ** 2
    freqs = np.fft.rfftfreq(n, d=1.0 / sample_rate_hz)
    window = (freqs >= center_hz - bandwidth_hz / 2) & (freqs <= center_hz + bandwidth_hz / 2)
    n_bins = int(window.sum())
    return (float(spectrum[window].sum()), n_bins) if n_bins else (0.0, 0)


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
    bandwidth_hz: float = 2.0,
    snr_threshold: float = 3.0,
) -> SeparabilityResult:
    """Is the compressor's sideband detectable in the composed aggregate?

    The sample rate is read from `sample`, not passed separately: it is a
    property of the waveforms being analyzed, and an independently-supplied
    rate that disagreed with the one the sample was generated at would put
    every analysis band at the wrong frequency and return a confidently wrong
    number rather than an error.
    """
    sample_rate_hz = sample.sample_rate_hz
    f_defect = bpfo_hz(instance)
    sideband_freq = LINE_FREQ_HZ + f_defect
    # abs(): BPFO > LINE_FREQ_HZ for nearly every instance, and the lower
    # sideband's energy lands at the absolute difference frequency.
    lower_sideband_freq = abs(LINE_FREQ_HZ - f_defect)

    sideband_power, sideband_bins = _band_power(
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
    # Compare like with like: the sideband's *total* band power against the
    # total power noise alone would deposit in a band of the same width. Using
    # the per-bin mean directly would make SNR scale with `bandwidth_hz`, so a
    # band containing nothing but noise would score ~its own bin count — which
    # at the default bandwidth sits right on `snr_threshold`, making the
    # decision a coin flip on pure noise.
    expected_noise_in_band = noise_floor_power * sideband_bins
    if sideband_bins == 0:
        # The analysis window matched no FFT bin (e.g. a coarse duration_s or
        # a sample_rate_hz that pushes the sideband past Nyquist) -- there is
        # no recoverable sideband energy to measure, which is the maximally
        # *inseparable* case, not the maximally separable one. Falling through
        # to the general zero-noise-floor branch below would divide 0/0 and
        # read as infinite SNR -- the opposite of what happened.
        snr = 0.0
    elif expected_noise_in_band > 0:
        snr = sideband_power / expected_noise_in_band
    elif sideband_power > 0:
        snr = float("inf")
    else:
        snr = 0.0
    return SeparabilityResult(
        sideband_freq_hz=sideband_freq,
        sideband_power=sideband_power,
        noise_floor_power=noise_floor_power,
        snr=snr,
        separable=snr >= snr_threshold,
    )
