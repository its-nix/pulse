from synth.catalog import VIBRATION_CRITICAL_MM_S
from synth.instance import sample_instance
from synth.vibration import bpfo_hz, vibration_rms_at


def test_bpfo_is_positive_and_below_ball_pass_upper_bound():
    instance = sample_instance("v1", seed=1)
    freq = bpfo_hz(instance)
    fr = instance.bearing.shaft_speed_rpm / 60.0
    assert 0.0 < freq < instance.bearing.n_balls * fr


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
