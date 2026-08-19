import pytest

from synth.catalog import VIBRATION_CRITICAL_MM_S
from synth.instance import sample_instance
from synth.vibration import (
    _defect_rms_contribution,
    noiseless_vibration_rms_at,
    severity_for_defect_rms,
    vibration_rms_at,
)


def test_vibration_rms_at_healthy_start_is_near_baseline():
    instance = sample_instance("v2", seed=2)
    value = vibration_rms_at(instance, 0.0)
    assert abs(value - instance.vibration_baseline_mm_s) < 1.0


def test_vibration_rms_grows_with_severity():
    instance = sample_instance("v3", seed=3)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    early = vibration_rms_at(instance, onset + 0.1 * duration)
    late = vibration_rms_at(instance, onset + 0.9 * duration)
    assert late > early


def test_vibration_rms_at_full_severity_exceeds_critical_threshold():
    instance = sample_instance("v4", seed=4)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    value = vibration_rms_at(instance, onset + duration)
    assert value > VIBRATION_CRITICAL_MM_S


def test_vibration_rms_is_deterministic():
    instance = sample_instance("v5", seed=5)
    assert vibration_rms_at(instance, 3.7) == vibration_rms_at(instance, 3.7)


@pytest.mark.parametrize("severity", [0.0, 0.05, 0.37, 0.5, 0.99, 1.0])
def test_severity_for_defect_rms_inverts_defect_rms_contribution(severity):
    assert severity_for_defect_rms(_defect_rms_contribution(severity)) == pytest.approx(severity)


def test_severity_for_defect_rms_exceeds_one_above_the_models_plateau():
    """The signal a caller uses to detect "this trajectory never gets there"."""
    plateau = _defect_rms_contribution(1.0)
    assert severity_for_defect_rms(plateau * 1.5) > 1.0


def test_noiseless_rms_is_the_noise_free_centre_of_the_observed_rms():
    instance = sample_instance("v6", seed=6)
    for t_days in (0.0, 7.5, 40.0):
        observed = vibration_rms_at(instance, t_days)
        noiseless = noiseless_vibration_rms_at(instance, t_days)
        assert abs(observed - noiseless) <= 0.45  # 0.15 * the noise term's [-3, 3] clip


def test_noiseless_rms_is_monotone_non_decreasing_in_time():
    instance = sample_instance("v7", seed=7)
    values = [noiseless_vibration_rms_at(instance, t / 4.0) for t in range(0, 240)]
    assert all(b >= a for a, b in zip(values, values[1:], strict=False))
