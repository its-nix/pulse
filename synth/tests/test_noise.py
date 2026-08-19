import numpy as np

from synth.noise import (
    deterministic_noise_vector,
    deterministic_seed,
    deterministic_unit_noise,
)


def test_deterministic_seed_is_stable():
    assert deterministic_seed("a", 1.0, "x") == deterministic_seed("a", 1.0, "x")


def test_deterministic_seed_varies_with_each_argument():
    base = deterministic_seed("a", 1.0, "x")
    assert deterministic_seed("b", 1.0, "x") != base
    assert deterministic_seed("a", 2.0, "x") != base
    assert deterministic_seed("a", 1.0, "y") != base


def test_deterministic_unit_noise_is_bounded_and_stable():
    value = deterministic_unit_noise("a", 1.0, "x")
    assert -3.0 <= value <= 3.0
    assert value == deterministic_unit_noise("a", 1.0, "x")


def test_deterministic_noise_vector_shape_and_determinism():
    a = deterministic_noise_vector("a", 1.0, "x", n=100, std=2.0)
    b = deterministic_noise_vector("a", 1.0, "x", n=100, std=2.0)
    assert a.shape == (100,)
    np.testing.assert_array_equal(a, b)


def test_deterministic_noise_vector_scales_with_std():
    small = deterministic_noise_vector("a", 1.0, "x", n=5000, std=0.1)
    large = deterministic_noise_vector("a", 1.0, "x", n=5000, std=10.0)
    assert large.std() > small.std()
