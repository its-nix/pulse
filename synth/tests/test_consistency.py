"""Cross-channel consistency: current and vibration must be two views of the
*same* severity state, not independently authored curves (design spec §3.2).

Every other test module in this package exercises one module in isolation, so
nothing else would notice if the two channels drifted apart — e.g. if one
started reading a different trajectory, or if a sign/threshold change made one
respond to severity while the other stayed flat.
"""
import numpy as np
import pytest

from synth.bearing import bpfo_hz
from synth.catalog import LINE_FREQ_HZ
from synth.current import current_waveform_at, fundamental_current_amps
from synth.degradation import severity_at
from synth.instance import sample_instance
from synth.vibration import noiseless_vibration_rms_at

SAMPLE_RATE_HZ = 2000.0


def _sideband_amplitude(instance, t_days, bandwidth_hz=5.0):
    """Recovered amplitude (amps) of the upper MCSA sideband at f_line + BPFO.

    Integrates *power* across the band rather than reading the peak bin: BPFO
    is an arbitrary real number and almost never lands on an exact FFT bin, so
    a peak reading loses 30-40% of the amplitude to spectral leakage. For a
    sinusoid of amplitude A in n samples, the band's summed `|rfft|**2` is
    `(A*n/2)**2`, which inverts to the estimator below.
    """
    waveform = current_waveform_at(instance, t_days, sample_rate_hz=SAMPLE_RATE_HZ)
    n = len(waveform)
    power = np.abs(np.fft.rfft(waveform)) ** 2
    freqs = np.fft.rfftfreq(n, d=1.0 / SAMPLE_RATE_HZ)
    target = LINE_FREQ_HZ + bpfo_hz(instance)
    window = (freqs > target - bandwidth_hz) & (freqs < target + bandwidth_hz)
    return float(2.0 * np.sqrt(power[window].sum()) / n)


def _sideband_noise_floor_amplitude(instance):
    """What `_sideband_amplitude` reads when there is no sideband at all —
    i.e. the sensor-noise contribution inside the band, for this instance.
    Used to size tolerances instead of hard-coding an amps figure.
    """
    return _sideband_amplitude(instance, max(0.0, instance.degradation.onset_day - 1.0))


def _defect_vibration(instance, t_days):
    """The severity-driven part of the vibration RMS (mm/s), baseline removed."""
    return noiseless_vibration_rms_at(instance, t_days) - instance.vibration_baseline_mm_s


def _timeline(instance):
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    return [onset + frac * duration for frac in (0.0, 0.25, 0.5, 0.75, 1.0)]


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_both_channels_are_quiet_before_onset(seed):
    instance = sample_instance(f"k{seed}", seed=seed)
    t_days = max(0.0, instance.degradation.onset_day - 1.0)
    assert severity_at(instance, t_days) == 0.0

    # Vibration's defect contribution is exactly zero at severity 0.
    assert _defect_vibration(instance, t_days) == pytest.approx(0.0)
    # Current has no sideband either: what remains in the band is only the
    # waveform's own sensor noise, well under the modulation depth's scale.
    assert _sideband_amplitude(instance, t_days) < 0.1 * (
        fundamental_current_amps(instance) * instance.sideband_modulation_depth
    )


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_both_channels_grow_together_across_the_degradation_ramp(seed):
    """Same instance, same timestamps: as severity rises, the current sideband
    and the vibration defect contribution must both rise, step for step.
    """
    instance = sample_instance(f"g{seed}", seed=seed)
    times = _timeline(instance)

    severities = [severity_at(instance, t) for t in times]
    sidebands = [_sideband_amplitude(instance, t) for t in times]
    vibrations = [_defect_vibration(instance, t) for t in times]

    assert all(b > a for a, b in zip(severities, severities[1:], strict=False))
    assert all(b > a for a, b in zip(sidebands, sidebands[1:], strict=False))
    assert all(b > a for a, b in zip(vibrations, vibrations[1:], strict=False))


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_both_channels_are_exact_functions_of_the_shared_severity_state(seed):
    """Stronger than co-monotonicity: each channel's severity-driven part must
    match the closed form implied by `severity_at`, so neither channel can be
    tracking its own private trajectory.
    """
    instance = sample_instance(f"f{seed}", seed=seed)
    # Tolerance is the band's own sensor-noise floor, doubled — not a magic
    # amps figure — so this stays honest across the instance population.
    noise_floor = _sideband_noise_floor_amplitude(instance)
    for t_days in _timeline(instance):
        severity = severity_at(instance, t_days)
        expected_sideband = (
            fundamental_current_amps(instance) * instance.sideband_modulation_depth * severity
        )
        assert _sideband_amplitude(instance, t_days) == pytest.approx(
            expected_sideband, rel=0.20, abs=2.0 * noise_floor
        )
        assert _defect_vibration(instance, t_days) == pytest.approx(6.0 * severity**1.3)


def test_channels_stay_consistent_when_the_severity_trajectory_is_shifted():
    """Move the onset day and both channels must move with it, together."""
    from dataclasses import replace

    instance = sample_instance("shift", seed=11)
    shifted = replace(
        instance,
        degradation=replace(
            instance.degradation, onset_day=instance.degradation.onset_day + 10.0
        ),
    )
    probe = instance.degradation.onset_day + 5.0

    assert severity_at(instance, probe) > 0.0
    assert severity_at(shifted, probe) == 0.0

    assert _defect_vibration(instance, probe) > 0.0
    assert _defect_vibration(shifted, probe) == pytest.approx(0.0)
    assert _sideband_amplitude(instance, probe) > _sideband_amplitude(shifted, probe)
