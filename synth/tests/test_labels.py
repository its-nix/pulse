from dataclasses import replace

import pytest

from synth.catalog import VIBRATION_CRITICAL_MM_S
from synth.instance import sample_instance
from synth.labels import labels_at
from synth.vibration import noiseless_vibration_rms_at


def test_healthy_before_onset():
    instance = sample_instance("l1", seed=1)
    labels = labels_at(instance, max(0.0, instance.degradation.onset_day - 1.0))
    assert labels.fault_type == "healthy"
    assert labels.severity == 0.0
    assert labels.threshold_state == "healthy"
    assert labels.reaches_critical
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
    # None because the crossing is behind us, not because it never happens.
    assert labels.rul_days is None
    assert labels.reaches_critical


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


def test_rul_is_strictly_monotone_decreasing_on_a_fine_time_grid():
    """The regression guard for RUL-from-the-noisy-observable. A search over
    the *noisy* vibration signal re-draws noise at every probe point, so RUL
    could increase as time advanced by small steps. The closed form is exact,
    so RUL must fall by exactly the elapsed time.
    """
    instance = sample_instance("l5", seed=5)
    grid = [instance.degradation.onset_day + 0.01 * i for i in range(200)]
    ruls = [labels_at(instance, t).rul_days for t in grid]
    assert all(r is not None for r in ruls)
    pairs = list(zip(grid, ruls, strict=True))
    for (t_a, rul_a), (t_b, rul_b) in zip(pairs, pairs[1:], strict=False):
        assert rul_b < rul_a
        assert rul_a - rul_b == pytest.approx(t_b - t_a)


def test_rul_predicts_the_actual_noiseless_critical_crossing():
    """RUL is only meaningful if the trajectory really is at critical then."""
    instance = sample_instance("l6", seed=6)
    t_days = instance.degradation.onset_day
    rul = labels_at(instance, t_days).rul_days
    assert rul is not None
    crossing = t_days + rul
    assert noiseless_vibration_rms_at(instance, crossing) == pytest.approx(
        VIBRATION_CRITICAL_MM_S
    )
    assert noiseless_vibration_rms_at(instance, crossing - 0.5) < VIBRATION_CRITICAL_MM_S
    assert noiseless_vibration_rms_at(instance, crossing + 0.5) > VIBRATION_CRITICAL_MM_S


def _instance_that_plateaus_below_critical(instance_id="l7", seed=7, baseline=0.5):
    """An instance whose baseline is low enough that even a fully-grown defect
    (severity 1.0, the model's plateau of 6.0 mm/s) leaves it under critical.
    """
    return replace(sample_instance(instance_id, seed=seed), vibration_baseline_mm_s=baseline)


def test_rul_is_none_when_only_sensor_noise_could_cross_the_threshold():
    """The regression guard for RUL-as-noise-artifact.

    Baseline 1.0 puts the noiseless plateau at 7.0 mm/s — 0.1 below the 7.1
    critical threshold, i.e. *inside* the +/-0.45 sensor-noise band. A search
    over the noisy observable finds a "crossing" at some probed point and
    reports a confident finite RUL for a machine that never actually degrades
    that far. The closed form reads the trajectory, so it says None.
    """
    instance = _instance_that_plateaus_below_critical("noise", seed=21, baseline=1.0)
    plateau_day = instance.degradation.onset_day + 5 * instance.degradation.duration_days
    plateau = noiseless_vibration_rms_at(instance, plateau_day)
    assert plateau < VIBRATION_CRITICAL_MM_S
    assert plateau > VIBRATION_CRITICAL_MM_S - 0.45, "precondition: within the noise band"

    for t_days in (0.0, instance.degradation.onset_day, plateau_day):
        labels = labels_at(instance, t_days)
        assert labels.rul_days is None
        assert not labels.reaches_critical


def test_instance_that_never_reaches_critical_reports_no_rul_at_any_time():
    instance = _instance_that_plateaus_below_critical()
    onset = instance.degradation.onset_day
    duration = instance.degradation.duration_days
    # Sanity: the noiseless plateau really is below critical.
    assert noiseless_vibration_rms_at(instance, onset + 2 * duration) < VIBRATION_CRITICAL_MM_S

    for t_days in (0.0, onset, onset + 0.5 * duration, onset + duration, onset + 5 * duration):
        labels = labels_at(instance, t_days)
        assert labels.rul_days is None
        assert not labels.reaches_critical
        assert labels.threshold_state != "critical"


def test_reaches_critical_distinguishes_never_from_already_past():
    """The two None-RUL cases must be tellable apart by a consumer."""
    never = _instance_that_plateaus_below_critical()
    normal = sample_instance("l8", seed=8)
    past_critical_day = normal.degradation.onset_day + normal.degradation.duration_days + 10.0

    never_labels = labels_at(never, past_critical_day)
    past_labels = labels_at(normal, past_critical_day)

    assert never_labels.rul_days is None
    assert past_labels.rul_days is None
    assert never_labels.reaches_critical is False
    assert past_labels.reaches_critical is True


def test_reaches_critical_is_constant_across_time_for_one_instance():
    instance = sample_instance("l9", seed=9)
    states = {labels_at(instance, t).reaches_critical for t in (0.0, 5.0, 25.0, 100.0)}
    assert len(states) == 1


def test_baseline_already_above_critical_reports_no_forward_rul():
    """Degenerate instance: the healthy baseline alone meets the threshold, so
    there is no future crossing to count down to — but there *is* a crossing.
    """
    instance = replace(
        sample_instance("l10", seed=10),
        vibration_baseline_mm_s=VIBRATION_CRITICAL_MM_S + 1.0,
    )
    labels = labels_at(instance, 0.0)
    assert labels.rul_days is None
    assert labels.reaches_critical
    assert labels.threshold_state == "critical"
