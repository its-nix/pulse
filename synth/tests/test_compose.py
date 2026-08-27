import numpy as np

from synth.catalog import LINE_FREQ_HZ
from synth.compose import _background_amplitude_amps, compose_aggregate
from synth.instance import sample_instance


def test_aggregate_equals_sum_of_components():
    instance = sample_instance("a1", seed=1)
    sample = compose_aggregate(instance, 3.0)
    np.testing.assert_allclose(
        sample.aggregate_current,
        sample.compressor_current + sample.background_current,
    )


def test_background_current_is_distinct_from_compressor_current():
    instance = sample_instance("a2", seed=2)
    sample = compose_aggregate(instance, 3.0)
    assert not np.allclose(sample.background_current, sample.compressor_current)


def test_aggregate_is_deterministic():
    instance = sample_instance("a3", seed=3)
    s1 = compose_aggregate(instance, 3.0)
    s2 = compose_aggregate(instance, 3.0)
    np.testing.assert_array_equal(s1.aggregate_current, s2.aggregate_current)


def test_background_amplitude_higher_during_business_hours():
    night = _background_amplitude_amps(0.0, base_amps=40.0, daily_amp_amps=15.0)  # midnight
    business = _background_amplitude_amps(0.5, base_amps=40.0, daily_amp_amps=15.0)  # noon
    assert business > night


def test_sample_carries_the_rate_and_duration_it_was_generated_at():
    instance = sample_instance("a4", seed=4)
    sample = compose_aggregate(instance, 3.0, duration_s=0.25, sample_rate_hz=4000.0)
    assert sample.sample_rate_hz == 4000.0
    assert sample.duration_s == 0.25
    assert len(sample.aggregate_current) == 1000


def test_background_carries_odd_harmonics_of_the_line_frequency():
    """Nonlinear-load harmonics — the background must have spectral content
    beyond the fundamental, or it is invisible to the separability metric.
    """
    instance = sample_instance("a5", seed=5)
    sample = compose_aggregate(instance, 12.0, background_noise_frac=0.0)
    n = len(sample.background_current)
    spectrum = np.abs(np.fft.rfft(sample.background_current))
    freqs = np.fft.rfftfreq(n, d=1.0 / sample.sample_rate_hz)

    def peak(target_hz):
        window = (freqs > target_hz - 2.0) & (freqs < target_hz + 2.0)
        return spectrum[window].max()

    fundamental = peak(LINE_FREQ_HZ)
    for order in (3, 5, 7):
        assert peak(order * LINE_FREQ_HZ) > 0.001 * fundamental
    # ...and nothing at the even harmonics we did not model.
    assert peak(4 * LINE_FREQ_HZ) < 1e-6 * fundamental


def test_background_carries_broadband_noise():
    instance = sample_instance("a6", seed=6)
    quiet = compose_aggregate(instance, 12.0, background_noise_frac=0.0)
    noisy = compose_aggregate(instance, 12.0, background_noise_frac=0.05)
    residual = noisy.background_current - quiet.background_current
    assert residual.std() > 0.0
    # Broadband: energy is spread, not concentrated in a handful of bins.
    spectrum = np.abs(np.fft.rfft(residual))
    assert spectrum.max() < 20.0 * spectrum.mean()


def test_background_is_not_a_pure_line_frequency_sine():
    """Guards the specific defect the separability harness was blind to: a
    background consisting only of a noiseless sine at the line frequency.
    """
    instance = sample_instance("a7", seed=7)
    sample = compose_aggregate(instance, 12.0)
    n = len(sample.background_current)
    tt = np.arange(n) / sample.sample_rate_hz
    amplitude = np.abs(sample.background_current).max()
    pure_sine = amplitude * np.sin(2 * np.pi * LINE_FREQ_HZ * tt)
    assert not np.allclose(sample.background_current, pure_sine, atol=1e-3)
