from dataclasses import replace

from synth.bearing import bpfo_hz
from synth.instance import sample_instance
from synth.vibration import vibration_rms_at


def test_bpfo_is_positive_and_below_ball_pass_upper_bound():
    instance = sample_instance("v1", seed=1)
    freq = bpfo_hz(instance)
    fr = instance.bearing.shaft_speed_rpm / 60.0
    assert 0.0 < freq < instance.bearing.n_balls * fr


def test_bpfo_scales_with_shaft_speed():
    instance = sample_instance("b2", seed=2)
    faster = replace(
        instance,
        bearing=replace(instance.bearing, shaft_speed_rpm=instance.bearing.shaft_speed_rpm * 2.0),
    )
    assert bpfo_hz(faster) == 2.0 * bpfo_hz(instance)


def test_bpfo_does_not_influence_the_scalar_vibration_rms_model():
    """`vibration_rms_at` is a broadband RMS scalar, not a spectral model — no
    defect frequency enters it. Guards the module docstring's claim (and the
    reason `bpfo_hz` does not live in `vibration.py`).
    """
    instance = sample_instance("b3", seed=3)
    retuned = replace(
        instance,
        bearing=replace(instance.bearing, n_balls=instance.bearing.n_balls + 3),
    )
    assert bpfo_hz(retuned) != bpfo_hz(instance)
    assert vibration_rms_at(retuned, 12.0) == vibration_rms_at(instance, 12.0)
