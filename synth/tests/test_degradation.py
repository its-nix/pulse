import pytest

from synth.degradation import severity_at
from synth.instance import sample_instance


def test_severity_is_zero_before_onset():
    instance = sample_instance("d1", seed=1)
    onset = instance.degradation.onset_day
    assert severity_at(instance, 0.0) == 0.0 if onset > 0 else True
    assert severity_at(instance, max(0.0, onset - 0.001)) == 0.0


def test_severity_reaches_one_at_onset_plus_duration():
    instance = sample_instance("d2", seed=2)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    assert severity_at(instance, onset + duration) == pytest.approx(1.0)


def test_severity_plateaus_past_duration():
    instance = sample_instance("d3", seed=3)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    assert severity_at(instance, onset + duration + 1000.0) == pytest.approx(1.0)


def test_severity_is_deterministic():
    instance = sample_instance("d4", seed=4)
    assert severity_at(instance, 7.3) == severity_at(instance, 7.3)


def test_severity_is_monotonically_nondecreasing():
    instance = sample_instance("d5", seed=5)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    ts = [onset + f * duration for f in (0.0, 0.1, 0.25, 0.5, 0.75, 1.0, 1.5)]
    values = [severity_at(instance, t) for t in ts]
    assert values == sorted(values)
