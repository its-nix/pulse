"""Storyline curve shapes: determinism, ramps, threshold crossings (Plan 7 Task 1, spec §10)."""

from datetime import UTC, datetime

import pytest

from app.demo.storylines import (
    RECOVERY_HALF_LIFE_S,
    STORYLINES,
    curve,
    get_storyline,
    recovery_delta,
)
from app.engine.seed_thresholds import DEFAULT_THRESHOLDS
from app.models.fleet import BuildingSystem
from app.simulator.catalog import PARAMS
from app.simulator.signal import value_at

DAY = 86400

_THRESHOLDS = {t.parameter: t for t in DEFAULT_THRESHOLDS}


def nominal(param: str) -> float:
    return PARAMS[param].nominal


# --- registry -----------------------------------------------------------


def test_all_seven_storylines_present():
    assert set(STORYLINES) == {
        "bearing_wear",
        "phase_overload",
        "ups_aging",
        "comms_cooling",
        "panel_overheat",
        "hvac_waste",
        "gateway_outage",
    }


def test_hebrew_names_match_spec():
    assert STORYLINES["bearing_wear"].name_he == "שחיקת מיסב מדחס"
    assert STORYLINES["phase_overload"].name_he == "עומס יתר ואי-איזון פאזות"
    assert STORYLINES["ups_aging"].name_he == "הזדקנות סוללות UPS"
    assert STORYLINES["comms_cooling"].name_he == "כשל קירור חדר תקשורת"
    assert STORYLINES["panel_overheat"].name_he == "התחממות לוח חשמל"
    assert STORYLINES["hvac_waste"].name_he == "בזבוז מיזוג בשעות לא פעילות"
    assert STORYLINES["gateway_outage"].name_he == "נפילת תקשורת סניף"


def test_systems_match_spec():
    assert STORYLINES["bearing_wear"].system == BuildingSystem.HVAC
    assert STORYLINES["phase_overload"].system == BuildingSystem.ELECTRICAL
    assert STORYLINES["ups_aging"].system == BuildingSystem.UPS
    assert STORYLINES["comms_cooling"].system == BuildingSystem.ENVIRONMENT
    assert STORYLINES["panel_overheat"].system == BuildingSystem.ELECTRICAL
    assert STORYLINES["hvac_waste"].system == BuildingSystem.HVAC
    assert STORYLINES["gateway_outage"].system is None


def test_only_gateway_outage_is_outage():
    outages = [k for k, s in STORYLINES.items() if s.is_outage]
    assert outages == ["gateway_outage"]
    assert STORYLINES["gateway_outage"].affected_parameters == ()
    assert STORYLINES["gateway_outage"].simulated_duration_s == 0


def test_get_storyline_unknown_key_raises():
    with pytest.raises(KeyError):
        get_storyline("does_not_exist")


def test_curve_unknown_storyline_raises():
    with pytest.raises(KeyError):
        curve("does_not_exist", "vibration_rms", 2.2, 0, {})


# --- determinism ----------------------------------------------------------


@pytest.mark.parametrize(
    "storyline_key,parameter",
    [
        ("bearing_wear", "vibration_rms"),
        ("phase_overload", "phase_load_l2"),
        ("ups_aging", "ups_impedance"),
        ("comms_cooling", "comms_temp"),
        ("panel_overheat", "panel_temp"),
        ("hvac_waste", "hvac_runtime"),
    ],
)
def test_curve_is_deterministic(storyline_key, parameter):
    nom = nominal(parameter)
    for elapsed in (0, 1000, DAY, 5 * DAY):
        a = curve(storyline_key, parameter, nom, elapsed, {})
        b = curve(storyline_key, parameter, nom, elapsed, {})
        assert a == b


def test_recovery_delta_is_deterministic():
    a = recovery_delta("bearing_wear", "vibration_rms", 2.2, 4.0, 1800)
    b = recovery_delta("bearing_wear", "vibration_rms", 2.2, 4.0, 1800)
    assert a == b


# --- t=0 starts at (approximately) zero delta for ramp storylines ---------


@pytest.mark.parametrize(
    "storyline_key,parameter",
    [
        ("bearing_wear", "vibration_rms"),
        ("phase_overload", "phase_load_l2"),
        ("ups_aging", "ups_impedance"),
        ("comms_cooling", "comms_temp"),
        ("comms_cooling", "comms_humidity"),
        ("panel_overheat", "panel_temp"),
    ],
)
def test_curve_starts_near_zero_delta(storyline_key, parameter):
    nom = nominal(parameter)
    assert curve(storyline_key, parameter, nom, 0, {}) == pytest.approx(0.0, abs=1e-9)


# --- monotonic ramps --------------------------------------------------------


@pytest.mark.parametrize(
    "storyline_key,parameter",
    [
        ("bearing_wear", "vibration_rms"),
        ("phase_overload", "phase_load_l2"),
        ("ups_aging", "ups_impedance"),
        ("comms_cooling", "comms_temp"),
        ("comms_cooling", "comms_humidity"),
        ("panel_overheat", "panel_temp"),
    ],
)
def test_curve_is_monotonic_nondecreasing(storyline_key, parameter):
    nom = nominal(parameter)
    duration = STORYLINES[storyline_key].simulated_duration_s
    samples = [duration * f for f in (0, 0.1, 0.25, 0.5, 0.75, 1.0, 1.5)]
    deltas = [curve(storyline_key, parameter, nom, t, {}) for t in samples]
    assert deltas == sorted(deltas)
    # plateaus at/after full duration rather than continuing to grow
    assert deltas[-1] == pytest.approx(deltas[-2], abs=1e-9)


# --- threshold crossings (measured at warp x1) -----------------------------


def _crossing_time(storyline_key: str, parameter: str, target_total: float) -> float:
    """Bisection search for the elapsed time at which nominal+curve first hits target_total."""
    nom = nominal(parameter)
    duration = STORYLINES[storyline_key].simulated_duration_s
    lo, hi = 0.0, float(duration)
    if nom + curve(storyline_key, parameter, nom, hi, {}) < target_total:
        return float("inf")
    for _ in range(100):
        mid = (lo + hi) / 2
        if nom + curve(storyline_key, parameter, nom, mid, {}) >= target_total:
            hi = mid
        else:
            lo = mid
    return hi


def test_bearing_wear_crosses_warn_then_critical():
    th = _THRESHOLDS["vibration_rms"]
    t_warn = _crossing_time("bearing_wear", "vibration_rms", th.warning)
    t_crit = _crossing_time("bearing_wear", "vibration_rms", th.critical)
    assert th.warning == 4.5 and th.critical == 7.1
    assert 0 < t_warn < t_crit < STORYLINES["bearing_wear"].simulated_duration_s
    assert t_warn / DAY == pytest.approx(6.7, abs=0.05)
    assert t_crit / DAY == pytest.approx(11.98, abs=0.05)


def test_phase_overload_l2_crosses_warn_then_critical_l1_l3_unaffected():
    th = _THRESHOLDS["phase_load_l2"]
    t_warn = _crossing_time("phase_overload", "phase_load_l2", th.warning)
    t_crit = _crossing_time("phase_overload", "phase_load_l2", th.critical)
    assert 0 < t_warn < t_crit < STORYLINES["phase_overload"].simulated_duration_s
    assert t_warn / DAY == pytest.approx(4.67, abs=0.05)
    assert t_crit / DAY == pytest.approx(6.22, abs=0.05)

    duration = STORYLINES["phase_overload"].simulated_duration_s
    for param in ("phase_load_l1", "phase_load_l3"):
        for t in (0, duration / 2, duration):
            assert curve("phase_overload", param, nominal(param), t, {}) == 0.0


def test_phase_overload_spread_exceeds_20_before_warning():
    nom = nominal("phase_load_l2")
    duration = STORYLINES["phase_overload"].simulated_duration_s
    lo, hi = 0.0, float(duration)
    for _ in range(100):
        mid = (lo + hi) / 2
        if curve("phase_overload", "phase_load_l2", nom, mid, {}) >= 20.0:
            hi = mid
        else:
            lo = mid
    assert hi / DAY == pytest.approx(3.11, abs=0.05)
    th = _THRESHOLDS["phase_load_l2"]
    t_warn = _crossing_time("phase_overload", "phase_load_l2", th.warning)
    assert hi < t_warn


def test_ups_aging_crosses_15pct_then_25pct_of_baseline():
    th = _THRESHOLDS["ups_impedance"]
    nom = nominal("ups_impedance")
    warn_target = nom * (1 + th.extra["baseline_warn_pct"] / 100)
    crit_target = nom * (1 + th.extra["baseline_crit_pct"] / 100)
    t_warn = _crossing_time("ups_aging", "ups_impedance", warn_target)
    t_crit = _crossing_time("ups_aging", "ups_impedance", crit_target)
    # critical must cross with real margin before the run ends, not at the
    # literal last instant (frac==1.0) — see storylines.py Important #1 fix.
    assert 0 < t_warn < t_crit < STORYLINES["ups_aging"].simulated_duration_s
    assert t_warn / DAY == pytest.approx(30.0, abs=0.1)
    assert t_crit / DAY == pytest.approx(50.0, abs=0.1)
    # critical crosses at ~83.3% of the window, comfortably inside 80-85%
    assert t_crit / STORYLINES["ups_aging"].simulated_duration_s == pytest.approx(
        5 / 6, abs=0.01
    )
    # final value at full duration overshoots the +25% critical threshold
    # (like every other ramp storyline), reaching +30% over baseline
    ups_duration = STORYLINES["ups_aging"].simulated_duration_s
    final = nom + curve("ups_aging", "ups_impedance", nom, ups_duration, {})
    assert final == pytest.approx(nom * 1.30, rel=1e-6)
    assert final > crit_target


def test_comms_cooling_temp_and_humidity_cross_warn_then_critical():
    duration = STORYLINES["comms_cooling"].simulated_duration_s

    th_temp = _THRESHOLDS["comms_temp"]
    t_warn = _crossing_time("comms_cooling", "comms_temp", th_temp.warning)
    t_crit = _crossing_time("comms_cooling", "comms_temp", th_temp.critical)
    assert 0 < t_warn < t_crit < duration
    assert t_warn / DAY == pytest.approx(0.83, abs=0.02)
    assert t_crit / DAY == pytest.approx(1.67, abs=0.02)

    th_hum = _THRESHOLDS["comms_humidity"]
    t_warn_h = _crossing_time("comms_cooling", "comms_humidity", th_hum.warning)
    t_crit_h = _crossing_time("comms_cooling", "comms_humidity", th_hum.critical)
    assert 0 < t_warn_h < t_crit_h < duration
    assert t_warn_h / DAY == pytest.approx(0.8, abs=0.02)
    assert t_crit_h / DAY == pytest.approx(1.6, abs=0.02)


def test_comms_cooling_flood_variant_steps_at_80pct_duration():
    duration = STORYLINES["comms_cooling"].simulated_duration_s
    nom = nominal("flood")

    # without the flood flag, flood never moves
    for t in (0, duration * 0.5, duration * 0.9, duration):
        assert curve("comms_cooling", "flood", nom, t, {}) == 0.0

    # with the flag, it's a hard step at 80% duration
    params = {"flood": True}
    assert curve("comms_cooling", "flood", nom, duration * 0.79, params) == 0.0
    assert curve("comms_cooling", "flood", nom, duration * 0.8, params) == 1.0
    assert curve("comms_cooling", "flood", nom, duration * 0.81, params) == 1.0
    assert curve("comms_cooling", "flood", nom, duration, params) == 1.0

    th = _THRESHOLDS["flood"]
    assert th.extra["immediate_critical_above"] == 0
    # a flood value of 1.0 is above 0 -> immediate critical, bypassing warning


def test_panel_overheat_crosses_warn_then_critical():
    th = _THRESHOLDS["panel_temp"]
    assert th.warning == 60.0 and th.critical == 75.0
    t_warn = _crossing_time("panel_overheat", "panel_temp", th.warning)
    t_crit = _crossing_time("panel_overheat", "panel_temp", th.critical)
    assert 0 < t_warn < t_crit < STORYLINES["panel_overheat"].simulated_duration_s
    assert t_warn / DAY == pytest.approx(1.36, abs=0.02)
    assert t_crit / DAY == pytest.approx(2.73, abs=0.02)
    final = nominal("panel_temp") + curve(
        "panel_overheat", "panel_temp", nominal("panel_temp"),
        STORYLINES["panel_overheat"].simulated_duration_s, {},
    )
    assert final == pytest.approx(78.0, abs=1e-6)


def test_hvac_waste_forces_runtime_to_one_regardless_of_elapsed():
    """Delta targets `nominal + delta == 1.0` — correct against `nominal`, the
    only base value this pure curve can see. Composing against the *real*
    (hour-aware) base signal is a separate concern, covered below."""
    nom = nominal("hvac_runtime")
    duration = STORYLINES["hvac_waste"].simulated_duration_s
    for t in (0, 1, duration / 2, duration, duration * 2):
        delta = curve("hvac_waste", "hvac_runtime", nom, t, {})
        assert nom + delta == pytest.approx(1.0)


def test_hvac_waste_composed_with_real_signal_is_plausible_after_clamp():
    """Documents the composition contract this storyline hands to Task 2's
    overlay (see `storylines.py` module docstring's "Contract note for Task
    2" and `_hvac_waste_curve`'s docstring): the delta alone can't account for
    the healthy signal's business-hours bump, so composing
    `base + delta` on-hours overshoots 1.0 by a wide margin — the overlay
    MUST clamp the composed value to `[0, 1]` for the result to be a
    plausible runtime fraction. This test exercises the real
    `app.simulator.signal.value_at` base signal (not a synthetic stand-in) to
    keep the documented composition honest against the actual healthy-signal
    shape.
    """
    nom = nominal("hvac_runtime")
    delta = curve("hvac_waste", "hvac_runtime", nom, DAY, {})

    on_hours = datetime(2026, 1, 7, 11, 0, tzinfo=UTC)  # local 13:00 Wed
    off_hours = datetime(2026, 1, 7, 22, 0, tzinfo=UTC)  # local 00:00 Thu

    base_on = value_at(1, "hvac_runtime", nom, on_hours, seed=42)
    base_off = value_at(1, "hvac_runtime", nom, off_hours, seed=42)

    composed_on = base_on + delta
    composed_off = base_off + delta

    # Without a clamp, on-hours composition is implausible (a runtime
    # "fraction" well above 1.0) — this is exactly the defect the contract
    # note exists to prevent; asserting it here keeps the regression pinned.
    assert composed_on > 1.5

    # After the overlay applies the documented clamp, both are plausible
    # runtime fractions landing at (or just under, off-hours, by noise) 1.0.
    clamped_on = min(1.0, max(0.0, composed_on))
    clamped_off = min(1.0, max(0.0, composed_off))
    assert clamped_on == pytest.approx(1.0)
    assert clamped_off == pytest.approx(1.0, abs=0.05)
    assert 0.0 <= clamped_on <= 1.0
    assert 0.0 <= clamped_off <= 1.0


def test_gateway_outage_curve_always_zero_no_parameters():
    assert STORYLINES["gateway_outage"].affected_parameters == ()
    for param in ("vibration_rms", "panel_temp", "anything"):
        assert curve("gateway_outage", param, 0.0, 0, {}) == 0.0
        assert curve("gateway_outage", param, 0.0, 10 * DAY, {}) == 0.0


# --- recovery decay ----------------------------------------------------------


def test_recovery_delta_halves_at_half_life():
    start_delta = 4.9
    at_half_life = recovery_delta(
        "bearing_wear", "vibration_rms", 2.2, start_delta, RECOVERY_HALF_LIFE_S
    )
    assert at_half_life == pytest.approx(start_delta / 2, rel=1e-9)

    at_two_half_lives = recovery_delta(
        "bearing_wear", "vibration_rms", 2.2, start_delta, 2 * RECOVERY_HALF_LIFE_S
    )
    assert at_two_half_lives == pytest.approx(start_delta / 4, rel=1e-9)


def test_recovery_delta_starts_at_full_value_and_decays_toward_zero():
    start_delta = 30.0
    assert recovery_delta("panel_overheat", "panel_temp", 45.0, start_delta, 0) == pytest.approx(
        start_delta
    )
    far = recovery_delta(
        "panel_overheat", "panel_temp", 45.0, start_delta, 20 * RECOVERY_HALF_LIFE_S
    )
    assert far == pytest.approx(0.0, abs=1e-3)
    assert far >= 0.0


def test_recovery_delta_monotonic_decreasing():
    start_delta = 10.0
    samples = [0, 900, 1800, 3600, 7200, 14400]
    values = [
        recovery_delta("ups_aging", "ups_impedance", 8.0, start_delta, t) for t in samples
    ]
    assert values == sorted(values, reverse=True)


def test_recovery_delta_unknown_storyline_raises():
    with pytest.raises(KeyError):
        recovery_delta("does_not_exist", "vibration_rms", 2.2, 4.0, 0)
