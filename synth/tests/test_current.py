import numpy as np

from synth.catalog import LINE_FREQ_HZ
from synth.current import current_waveform_at, fundamental_current_amps
from synth.instance import sample_instance
from synth.vibration import bpfo_hz


def _band_power(waveform, sample_rate_hz, target_hz, tolerance_hz=2.0):
    n = len(waveform)
    spectrum = np.abs(np.fft.rfft(waveform))
    freqs = np.fft.rfftfreq(n, d=1.0 / sample_rate_hz)
    window = (freqs > target_hz - tolerance_hz) & (freqs < target_hz + tolerance_hz)
    return spectrum[window].max() if window.any() else 0.0


def test_fundamental_current_amps_matches_nameplate_formula():
    instance = sample_instance("c1", seed=1)
    expected = instance.motor.rated_power_w / (
        3**0.5 * instance.motor.line_voltage_v * instance.motor.power_factor
    )
    assert fundamental_current_amps(instance) == expected


def test_healthy_current_has_no_significant_sideband():
    instance = sample_instance("c2", seed=2)
    onset = instance.degradation.onset_day
    waveform = current_waveform_at(instance, max(0.0, onset - 5.0), sample_rate_hz=2000.0)
    f_defect = bpfo_hz(instance)
    sideband_power = _band_power(waveform, 2000.0, LINE_FREQ_HZ + f_defect)
    fundamental_power = _band_power(waveform, 2000.0, LINE_FREQ_HZ)
    assert sideband_power < 0.05 * fundamental_power


def test_faulted_current_shows_sideband_at_line_plus_defect_freq():
    instance = sample_instance("c3", seed=3)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    waveform = current_waveform_at(instance, onset + duration, sample_rate_hz=2000.0)
    f_defect = bpfo_hz(instance)
    sideband_power = _band_power(waveform, 2000.0, LINE_FREQ_HZ + f_defect)
    fundamental_power = _band_power(waveform, 2000.0, LINE_FREQ_HZ)
    assert sideband_power > 0.005 * fundamental_power


def test_current_waveform_is_deterministic():
    instance = sample_instance("c4", seed=4)
    a = current_waveform_at(instance, 3.7)
    b = current_waveform_at(instance, 3.7)
    np.testing.assert_array_equal(a, b)


def test_current_waveform_length_matches_duration_and_sample_rate():
    instance = sample_instance("c5", seed=5)
    waveform = current_waveform_at(instance, 1.0, duration_s=0.5, sample_rate_hz=2000.0)
    assert len(waveform) == 1000
