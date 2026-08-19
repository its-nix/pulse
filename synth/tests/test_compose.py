import numpy as np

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
