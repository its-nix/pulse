from synth.compose import compose_aggregate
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
