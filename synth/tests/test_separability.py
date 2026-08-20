import numpy as np
import pytest

from synth.compose import AggregateSample, compose_aggregate
from synth.instance import sample_instance
from synth.separability import evaluate_separability


def test_healthy_instance_is_not_separable():
    instance = sample_instance("s1", seed=1)
    onset = instance.degradation.onset_day
    sample = compose_aggregate(instance, max(0.0, onset - 5.0))
    result = evaluate_separability(instance, sample)
    assert not result.separable


def test_fully_degraded_instance_is_separable():
    instance = sample_instance("s2", seed=2)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    sample = compose_aggregate(instance, onset + duration)
    result = evaluate_separability(instance, sample)
    assert result.separable
    assert result.snr >= 3.0


def test_snr_increases_with_severity():
    instance = sample_instance("s3", seed=3)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    early = compose_aggregate(instance, onset + 0.1 * duration)
    late = compose_aggregate(instance, onset + 0.9 * duration)
    early_result = evaluate_separability(instance, early)
    late_result = evaluate_separability(instance, late)
    assert late_result.snr > early_result.snr


def _compressor_only(sample):
    """The same sample with nothing summed in — the composition-is-a-no-op control."""
    return AggregateSample(
        t_days=sample.t_days,
        sample_rate_hz=sample.sample_rate_hz,
        duration_s=sample.duration_s,
        compressor_current=sample.compressor_current,
        background_current=np.zeros_like(sample.background_current),
        aggregate_current=sample.compressor_current,
    )


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_metric_actually_depends_on_the_background_it_is_composed_against(seed):
    """The regression guard for "the harness measures nothing".

    A background consisting only of a noiseless sine at the line frequency is
    invisible to this metric by construction: the fundamental bin is the one
    bin excluded from the noise floor, so the reported SNR comes out
    essentially identical whether or not the background was summed in — the
    harness would be reporting a property of the compressor alone while
    appearing to validate composition. This test pins both halves: the
    line-frequency-only background *is* a no-op (so the failure mode is real
    and precisely characterized), and the actual background is *not*.
    """
    instance = sample_instance(f"bg{seed}", seed=seed)
    t_days = instance.degradation.onset_day + instance.degradation.duration_days

    # Control: exactly the old background — one noiseless sine at LINE_FREQ_HZ.
    line_only = compose_aggregate(
        instance, t_days, background_harmonics=(), background_noise_frac=0.0
    )
    line_only_result = evaluate_separability(instance, line_only)
    no_background_result = evaluate_separability(instance, _compressor_only(line_only))
    assert line_only_result.snr == pytest.approx(no_background_result.snr, rel=1e-6)

    # The real background must move the metric well outside that no-op band.
    real_result = evaluate_separability(instance, compose_aggregate(instance, t_days))
    assert real_result.noise_floor_power > 1.25 * no_background_result.noise_floor_power
    assert real_result.snr < 0.8 * no_background_result.snr


@pytest.mark.parametrize("seed", range(1, 13))
def test_inseparable_background_is_reported_as_not_separable(seed):
    """The adversarial case: a panel whose broadband noise swamps the
    compressor's sideband entirely. A fully-degraded instance that is plainly
    separable against the default panel must score below threshold here.

    Run over a spread of instances rather than one, because the metric's
    pure-noise null is Exponential(1) (the sideband band is a single FFT bin
    at the default bandwidth), so any *single* instance has a ~5% chance of
    reading above threshold on noise alone — a one-seed version of this test
    would be a coin flip dressed up as a regression guard.
    """
    instance = sample_instance(f"s{seed}", seed=seed)
    t_days = instance.degradation.onset_day + instance.degradation.duration_days

    normal = evaluate_separability(instance, compose_aggregate(instance, t_days))
    assert normal.separable, "precondition: separable against the default background"

    hostile = evaluate_separability(
        instance, compose_aggregate(instance, t_days, background_noise_frac=0.5)
    )
    assert not hostile.separable
    assert hostile.snr < 3.0
    # The collapse is the robust part; the absolute value has a heavy tail.
    assert hostile.snr < normal.snr / 5.0


def test_snr_degrades_monotonically_as_the_background_gets_noisier():
    """Only meaningful while the sideband is still above the floor — once the
    background buries it the ratio bottoms out near 1 (band mean vs overall
    mean) and stops carrying information, which is what `separable=False`
    exists to say.
    """
    instance = sample_instance("s6", seed=6)
    t_days = instance.degradation.onset_day + instance.degradation.duration_days
    snrs = [
        evaluate_separability(
            instance, compose_aggregate(instance, t_days, background_noise_frac=frac)
        ).snr
        for frac in (0.0, 0.002, 0.005, 0.01, 0.02)
    ]
    assert all(b < a for a, b in zip(snrs, snrs[1:], strict=False))


@pytest.mark.parametrize("rate_hz", [1000.0, 2000.0, 4000.0, 8000.0])
def test_evaluation_uses_the_samples_own_sample_rate(rate_hz):
    """A sample composed off the default rate must still evaluate correctly.

    The rate travels with the sample instead of being a second, independently
    defaulted argument: a caller who composed at 4kHz and evaluated with a
    2kHz default used to get a confident, silently wrong answer (the analysis
    bands land at the wrong frequencies and the sideband collapses to zero)
    rather than an error.
    """
    instance = sample_instance("s7", seed=7)
    t_days = instance.degradation.onset_day + instance.degradation.duration_days

    sample = compose_aggregate(instance, t_days, sample_rate_hz=rate_hz)
    assert sample.sample_rate_hz == rate_hz
    result = evaluate_separability(instance, sample)

    # The fault is plainly present at every rate that resolves the sideband.
    assert result.separable
    assert result.snr > 3.0
    assert result.sideband_power > 0.0


def test_mismatched_sample_rate_is_not_expressible():
    """The specific silent-wrong-answer this API shape prevents: evaluating a
    4kHz sample as if it were 2kHz. Reconstructing a sample with a lied-about
    rate is the only way to get there, and it produces a visibly broken
    result — confirming the divergence really would matter.
    """
    instance = sample_instance("s9", seed=9)
    t_days = instance.degradation.onset_day + instance.degradation.duration_days
    honest = compose_aggregate(instance, t_days, sample_rate_hz=4000.0)
    lying = AggregateSample(
        t_days=honest.t_days,
        sample_rate_hz=2000.0,  # the wrong rate a separate parameter could supply
        duration_s=honest.duration_s,
        compressor_current=honest.compressor_current,
        background_current=honest.background_current,
        aggregate_current=honest.aggregate_current,
    )
    assert evaluate_separability(instance, honest).separable
    assert not evaluate_separability(instance, lying).separable


def test_snr_is_not_inflated_by_widening_the_analysis_band():
    """SNR compares the band's total power against the total the noise floor
    would put in a band of that width. Without that bin scaling a wider band
    would sum more bins against an unchanged per-bin mean, so a band holding
    nothing but noise would score roughly its own bin count — at the default
    bandwidth, right on the separability threshold.
    """
    instance = sample_instance("s10", seed=10)
    t_days = instance.degradation.onset_day + instance.degradation.duration_days
    # A background loud enough that the sideband band holds essentially only noise.
    noise_only = compose_aggregate(instance, t_days, background_noise_frac=0.5)

    for bandwidth_hz in (2.0, 4.0, 8.0, 16.0, 32.0):
        snr = evaluate_separability(
            instance, noise_only, bandwidth_hz=bandwidth_hz
        ).snr
        assert snr < 3.0, f"noise-only band scored {snr:.2f} at bandwidth {bandwidth_hz}Hz"


def test_lower_sideband_is_excluded_from_the_noise_floor():
    """BPFO exceeds the 50Hz line frequency for nearly every instance, so the
    lower sideband sits at abs(50 - BPFO). If the exclusion band used the
    signed difference it would land at a negative frequency, match no bin, and
    silently leave the lower sideband's energy inside the noise floor.
    """
    from synth.bearing import bpfo_hz
    from synth.catalog import LINE_FREQ_HZ
    from synth.separability import _band_power, _mean_power_excluding_bands

    instance = sample_instance("s8", seed=8)
    assert bpfo_hz(instance) > LINE_FREQ_HZ, "precondition: BPFO above the line frequency"
    t_days = instance.degradation.onset_day + instance.degradation.duration_days
    sample = compose_aggregate(instance, t_days)

    f_defect = bpfo_hz(instance)
    upper = LINE_FREQ_HZ + f_defect
    correct_lower = abs(LINE_FREQ_HZ - f_defect)
    signed_lower = LINE_FREQ_HZ - f_defect
    assert signed_lower < 0.0

    # The lower sideband carries real energy that must not be in the floor.
    lower_power, lower_bins = _band_power(
        sample.aggregate_current, sample.sample_rate_hz, correct_lower, 2.0
    )
    assert lower_bins > 0
    assert lower_power > 0.0
    # The signed center matches no rfftfreq bin at all — the silent no-op.
    assert _band_power(sample.aggregate_current, sample.sample_rate_hz, signed_lower, 2.0) == (
        0.0,
        0,
    )

    floor_correct = _mean_power_excluding_bands(
        sample.aggregate_current,
        sample.sample_rate_hz,
        [(LINE_FREQ_HZ, 2.0), (upper, 2.0), (correct_lower, 2.0)],
    )
    floor_buggy = _mean_power_excluding_bands(
        sample.aggregate_current,
        sample.sample_rate_hz,
        [(LINE_FREQ_HZ, 2.0), (upper, 2.0), (signed_lower, 2.0)],
    )
    assert floor_correct < floor_buggy


def test_unresolvable_sideband_band_is_not_reported_as_separable():
    """A duration_s short enough that the FFT bin spacing exceeds the
    exclusion bandwidth leaves the sideband window matching zero bins.
    `sideband_power` and `expected_noise_in_band` are then both 0.0 -- the
    metric must not divide 0/0 into an infinite, maximally "separable"
    reading. Zero recoverable sideband energy is the maximally *inseparable*
    case.
    """
    instance = sample_instance("s9", seed=9)
    t_days = instance.degradation.onset_day + instance.degradation.duration_days
    sample = compose_aggregate(instance, t_days, duration_s=0.1, sample_rate_hz=2000.0)

    result = evaluate_separability(instance, sample)

    assert result.sideband_power == 0.0
    assert result.snr == 0.0
    assert result.separable is False
