from synth.instance import sample_instance


def test_sample_instance_is_deterministic_given_same_seed():
    a = sample_instance("i1", seed=42)
    b = sample_instance("i1", seed=42)
    assert a == b


def test_sample_instance_differs_across_seeds():
    a = sample_instance("i1", seed=1)
    b = sample_instance("i1", seed=2)
    assert a != b


def test_sampled_params_are_physically_reasonable():
    instance = sample_instance("i1", seed=7)
    assert 5_000.0 <= instance.motor.rated_power_w <= 15_000.0
    assert 0.75 <= instance.motor.power_factor <= 0.95
    assert 1_400.0 <= instance.bearing.shaft_speed_rpm <= 1_490.0
    assert instance.bearing.n_balls >= 6
    assert instance.degradation.accel_exponent > 1.0
    assert instance.degradation.duration_days > 0.0
    assert instance.vibration_baseline_mm_s > 0.0
    assert 0.0 < instance.sideband_modulation_depth < 1.0
