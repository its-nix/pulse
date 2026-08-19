import pytest

from synth.instance import sample_instance
from synth.labels import labels_at


def test_healthy_before_onset():
    instance = sample_instance("l1", seed=1)
    labels = labels_at(instance, max(0.0, instance.degradation.onset_day - 1.0))
    assert labels.fault_type == "healthy"
    assert labels.severity == 0.0
    assert labels.threshold_state == "healthy"
    assert labels.rul_days is not None
    assert labels.rul_days > 0


def test_bearing_wear_and_critical_at_full_severity():
    instance = sample_instance("l2", seed=2)
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    labels = labels_at(instance, onset + duration)
    assert labels.fault_type == "bearing_wear"
    assert labels.severity == pytest.approx(1.0)
    assert labels.threshold_state == "critical"
    assert labels.rul_days is None


def test_rul_decreases_as_time_approaches_critical():
    instance = sample_instance("l3", seed=3)
    onset = instance.degradation.onset_day
    early = labels_at(instance, onset)
    later = labels_at(instance, onset + 0.5)
    assert early.rul_days is not None
    assert later.rul_days is not None
    assert later.rul_days < early.rul_days


def test_labels_are_deterministic():
    instance = sample_instance("l4", seed=4)
    assert labels_at(instance, 5.0) == labels_at(instance, 5.0)
