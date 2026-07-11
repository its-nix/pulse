"""Storyline library: pure curve functions for the 7 demo scenarios (spec §10).

Determinism (Plan 7 Global Constraints): every curve is a pure function of
`(storyline_key, parameter, nominal, simulated_elapsed_s, params)` — no RNG,
no wall-clock reads. `simulated_elapsed_s` is computed by the caller (Task 2's
`app.simulator.overlay`) as `(now - started_at).total_seconds() * warp_factor`
— this module never touches a clock. `curve()` returns a *delta*: the caller
adds it on top of the healthy signal `app.simulator.signal.value_at` already
produces (nominal + noise + daily/weekly bump). It is additive for every
storyline, including `hvac_waste` — there is no signature-level way for a
pure `(parameter, nominal, elapsed_s, params)` function to see or replace the
instantaneous base signal, only the caller-supplied `nominal`.

**Contract note for Task 2 (`app.simulator.overlay`) — required, not
optional:** the overlay MUST clamp the composed `hvac_runtime` value to
`[0, 1]` after adding `hvac_waste`'s delta. This curve only ever sees
`nominal` (~0.1), not the healthy signal's business-hours bump (up to ~+0.8,
see `app.simulator.catalog.PARAMS["hvac_runtime"].daily_amp`), so it sizes its
delta to land exactly on `nominal + delta == 1.0` — correct off-hours, but
composed on top of the *actual* on-hours base value (nominal + bump) that sum
can reach ~1.7-1.8 before clamping. Every other storyline's delta is small
relative to its parameter's range and doesn't need this; `hvac_waste` is the
one exception because its whole intent is "runtime pinned at ~100%," which
only makes physical sense post-clamp. See `_hvac_waste_curve`'s docstring and
`tests/test_storylines.py::test_hvac_waste_composed_with_real_signal_is_plausible_after_clamp`
for the documented composition this contract note describes.

All catalog parameter keys referenced below (`app.simulator.catalog.PARAMS`)
and §9.2 threshold values (`app.engine.seed_thresholds.DEFAULT_THRESHOLDS`)
are frozen elsewhere — this module only orchestrates deltas against them, it
does not redefine them.

Every ramp is clamped at `simulated_elapsed_s >= simulated_duration_s`: the
delta plateaus at its final value rather than continuing to grow, so a run
left active past its nominal duration (e.g. because the presenter got
distracted) stays at a stable "fully degraded" plateau instead of drifting
into implausible values.

Recovery is storyline-agnostic by design (spec doesn't ask for tuned
per-storyline decay shapes): `recovery_delta` exponentially decays whatever
delta value the curve had reached at the moment recovery started, back
toward 0, with a fixed half-life of 1 *simulated* hour — halved every 3600s
of `simulated_recovery_elapsed_s` regardless of which storyline it is. This
keeps `app.engine.rules`' hysteresis-close behavior (Plan 5) working
unmodified: as the overlaid value decays back under the warning threshold,
the finding hysteresis-closes exactly as it would for a naturally recovering
real reading.

Measured crossing times at ×1 (no warp), computed from each curve's shape
against the frozen catalog nominal and §9.2 threshold (see this module's
`_frac`-based helpers below for the exact formulas):

    storyline       | parameter      | duration | warn cross | crit cross | end value
    ----------------|----------------|----------|------------|------------|----------
    bearing_wear     | vibration_rms  | 14 d     | 6.70 d     | 11.98 d    | 8.2 (nom 2.2 +6.0)
    phase_overload   | phase_load_l2  | 7 d      | 4.67 d     | 6.22 d     | 100 (nom 55 +45)
    ups_aging        | ups_impedance  | 60 d     | 30.0 d     | 50.0 d     | 10.4 (nom 8.0 +30%)
    comms_cooling     | comms_temp     | 2 d      | 0.83 d     | 1.67 d     | 34 (nom 22 +12)
                      | comms_humidity | 2 d      | 0.80 d     | 1.60 d     | 80 (nom 55 +25)
                      | flood(variant) | 2 d      | step @1.6 d (immediate critical)
    panel_overheat    | panel_temp     | 3 d      | 1.36 d     | 2.73 d     | 78 (nom 45 +33)
    hvac_waste        | hvac_runtime   | 3 d      | n/a (info) | n/a        | 1.0 pre-clamp
    gateway_outage    | (none)         | infinite | n/a — branch-level outage, not a curve

"phase_overload"'s warn/crit crossings above are `phase_load_l2` crossing its
own §9.2 85/95 thresholds directly; the `phase_imbalance` spread(>20%) rule
also fires earlier, at 3.11 d, since l1/l3 hold at nominal while l2 climbs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.models.fleet import BuildingSystem

SECONDS_PER_DAY = 86400
RECOVERY_HALF_LIFE_S = 3600.0  # 1 simulated hour (spec default decay)


@dataclass(frozen=True)
class Storyline:
    key: str
    name_he: str
    system: BuildingSystem | None
    affected_parameters: tuple[str, ...]
    simulated_duration_s: int
    expected_sequence: str
    is_outage: bool = False


STORYLINES: dict[str, Storyline] = {
    "bearing_wear": Storyline(
        key="bearing_wear",
        name_he="שחיקת מיסב מדחס",
        system=BuildingSystem.HVAC,
        affected_parameters=("vibration_rms",),
        simulated_duration_s=14 * SECONDS_PER_DAY,
        expected_sequence=(
            "warning (vibration_rms > 4.5 mm/s, ~day 6.7) -> critical (> 7.1 mm/s, "
            "~day 12.0) -> trend forecast finding as the ramp continues toward its plateau"
        ),
    ),
    "phase_overload": Storyline(
        key="phase_overload",
        name_he="עומס יתר ואי-איזון פאזות",
        system=BuildingSystem.ELECTRICAL,
        affected_parameters=("phase_load_l2",),
        simulated_duration_s=7 * SECONDS_PER_DAY,
        expected_sequence=(
            "phase_imbalance spread > 20% (~day 3.1) -> warning (phase_load_l2 > 85%, "
            "~day 4.7) -> critical (phase_load_l2 > 95%, ~day 6.2); l1/l3 stay at nominal"
        ),
    ),
    "ups_aging": Storyline(
        key="ups_aging",
        name_he="הזדקנות סוללות UPS",
        system=BuildingSystem.UPS,
        affected_parameters=("ups_impedance",),
        simulated_duration_s=60 * SECONDS_PER_DAY,
        expected_sequence=(
            "warning (impedance +15% over baseline, ~day 30) -> critical "
            "(+25% over baseline, ~day 50, with the ramp continuing to +30% by "
            "day 60 — real margin past critical, not a knife-edge at the run's "
            "last instant)"
        ),
    ),
    "comms_cooling": Storyline(
        key="comms_cooling",
        name_he="כשל קירור חדר תקשורת",
        system=BuildingSystem.ENVIRONMENT,
        affected_parameters=("comms_temp", "comms_humidity", "flood"),
        simulated_duration_s=2 * SECONDS_PER_DAY,
        expected_sequence=(
            "warning (comms_humidity > 65%, ~day 0.8, or comms_temp > 27C, ~day 0.83) -> "
            "critical (comms_humidity > 75%, ~day 1.6, or comms_temp > 32C, ~day 1.67); "
            "flood variant (params={'flood': true}) additionally steps flood 0->1 at 80% "
            "duration (~day 1.6) -> immediate critical, bypassing warning entirely"
        ),
    ),
    "panel_overheat": Storyline(
        key="panel_overheat",
        name_he="התחממות לוח חשמל",
        system=BuildingSystem.ELECTRICAL,
        affected_parameters=("panel_temp",),
        simulated_duration_s=3 * SECONDS_PER_DAY,
        expected_sequence=(
            "warning (panel_temp > 60C, ~day 1.36) -> critical (> 75C, ~day 2.73)"
        ),
    ),
    "hvac_waste": Storyline(
        key="hvac_waste",
        name_he="בזבוז מיזוג בשעות לא פעילות",
        system=BuildingSystem.HVAC,
        affected_parameters=("hvac_runtime",),
        simulated_duration_s=3 * SECONDS_PER_DAY,
        expected_sequence=(
            "hvac_runtime forced toward 1.0 regardless of hour (overlay clamps to "
            "[0, 1], see module docstring's Task 2 contract note) -> off-hours "
            "runtime > 1h threshold breach -> info finding (energy waste, no "
            "severity escalation)"
        ),
    ),
    "gateway_outage": Storyline(
        key="gateway_outage",
        name_he="נפילת תקשורת סניף",
        system=None,
        affected_parameters=(),
        simulated_duration_s=0,  # sentinel: indefinite, lasts until abort
        expected_sequence=(
            "branch.gateway_online -> false (Task 2), readings stop, overview KPI "
            "200->199, branch shows stale badge; restore on recovery flips it back true"
        ),
        is_outage=True,
    ),
}


def get_storyline(key: str) -> Storyline:
    """Look up a storyline by key. Raises `KeyError` if unknown."""
    return STORYLINES[key]


def _frac(elapsed_s: float, duration_s: int) -> float:
    """Elapsed time as a [0, 1] fraction of the storyline's duration, clamped."""
    if duration_s <= 0:
        return 0.0
    return max(0.0, min(1.0, elapsed_s / duration_s))


def _bearing_wear_curve(
    parameter: str, nominal: float, elapsed_s: float, params: dict[str, Any]
) -> float:
    if parameter != "vibration_rms":
        return 0.0
    frac = _frac(elapsed_s, STORYLINES["bearing_wear"].simulated_duration_s)
    # Slight acceleration (exponent > 1): slow start, faster growth later.
    return 6.0 * frac**1.3


def _phase_overload_curve(
    parameter: str, nominal: float, elapsed_s: float, params: dict[str, Any]
) -> float:
    if parameter != "phase_load_l2":
        return 0.0  # l1/l3 stay at nominal — that's what makes the spread emerge
    frac = _frac(elapsed_s, STORYLINES["phase_overload"].simulated_duration_s)
    return 45.0 * frac


def _ups_aging_curve(
    parameter: str, nominal: float, elapsed_s: float, params: dict[str, Any]
) -> float:
    if parameter != "ups_impedance":
        return 0.0
    frac = _frac(elapsed_s, STORYLINES["ups_aging"].simulated_duration_s)
    # Ramps to +30% of nominal (baseline) impedance at frac=1.0 — deliberately
    # overshoots the +25% critical threshold (crossed at frac=5/6≈0.833, day
    # 50 of 60) with the same real margin every other ramp storyline carries
    # past its own critical threshold before plateauing (see module docstring
    # table). A flat +25% cap would cross critical exactly at frac==1.0, the
    # literal last instant of the run, giving a live demo zero buffer.
    return nominal * 0.30 * frac


def _comms_cooling_curve(
    parameter: str, nominal: float, elapsed_s: float, params: dict[str, Any]
) -> float:
    duration = STORYLINES["comms_cooling"].simulated_duration_s
    frac = _frac(elapsed_s, duration)
    if parameter == "comms_temp":
        return 12.0 * frac
    if parameter == "comms_humidity":
        return 25.0 * frac
    if parameter == "flood":
        if not params.get("flood"):
            return 0.0
        return 1.0 if frac >= 0.8 else 0.0
    return 0.0


def _panel_overheat_curve(
    parameter: str, nominal: float, elapsed_s: float, params: dict[str, Any]
) -> float:
    if parameter != "panel_temp":
        return 0.0
    frac = _frac(elapsed_s, STORYLINES["panel_overheat"].simulated_duration_s)
    return 33.0 * frac


def _hvac_waste_curve(
    parameter: str, nominal: float, elapsed_s: float, params: dict[str, Any]
) -> float:
    """Targets `hvac_runtime` toward 1.0 regardless of hour (spec §10 #6).

    Not a ramp: this is a persistent misconfiguration ("someone left the AC
    schedule override on"), not a gradual degradation, so the delta is
    constant for the whole run rather than climbing from 0. The off-hours
    energy-waste rule (`app.engine.rules`) only counts off-hours minutes
    anyway, so the rule itself is correct regardless of what this curve does
    on-hours — it's the *displayed value*, not rule correctness, that's at
    stake here (see below).

    This is a pure `(parameter, nominal, elapsed_s, params)` function — it
    cannot see the instantaneous healthy-signal value
    (`app.simulator.signal.value_at`, which adds up to `daily_amp` (~0.8) on
    top of `nominal` (~0.1) during business hours), only the caller-supplied
    `nominal`. So the best this curve can do is size its delta so
    `nominal + delta == 1.0` (`max(0.0, 1.0 - nominal)`) — correct off-hours,
    where the healthy signal sits near `nominal` anyway, but on-hours the
    caller's *actual* base value already sits near `nominal + daily_amp`
    (~0.9), and `0.9 + 0.9 ≈ 1.8` composed is not a physically meaningful
    runtime fraction.

    **Required composition contract (see module docstring): Task 2's overlay
    MUST clamp the composed `hvac_runtime` reading to `[0, 1]` after adding
    this delta.** This curve cannot enforce that clamp itself — clamping the
    *delta* here would under-correct on-hours (since the delta doesn't know
    how much headroom the base value already used) and over-correct
    off-hours. Targeting `nominal + delta == 1.0` and requiring the overlay
    to clamp the final composed value is the least-bad pure option.
    """
    if parameter != "hvac_runtime":
        return 0.0
    return max(0.0, 1.0 - nominal)


def _gateway_outage_curve(
    parameter: str, nominal: float, elapsed_s: float, params: dict[str, Any]
) -> float:
    # No signal curve — Task 2 handles the outage via branch.gateway_online
    # and skipped tick generation, not an overlaid delta.
    return 0.0


_CURVE_FUNCS = {
    "bearing_wear": _bearing_wear_curve,
    "phase_overload": _phase_overload_curve,
    "ups_aging": _ups_aging_curve,
    "comms_cooling": _comms_cooling_curve,
    "panel_overheat": _panel_overheat_curve,
    "hvac_waste": _hvac_waste_curve,
    "gateway_outage": _gateway_outage_curve,
}


def curve(
    storyline_key: str,
    parameter: str,
    nominal: float,
    simulated_elapsed_s: float,
    params: dict[str, Any] | None = None,
) -> float:
    """Delta to add on top of the healthy signal for `parameter` at this instant.

    Raises `KeyError` for an unknown `storyline_key` (mirrors `STORYLINES[key]`
    — callers that need a friendlier error validate the key against
    `STORYLINES`/`get_storyline` themselves, see `app.demo.service.trigger`).
    """
    fn = _CURVE_FUNCS[storyline_key]
    return fn(parameter, nominal, max(0.0, simulated_elapsed_s), dict(params or {}))


def recovery_delta(
    storyline_key: str,
    parameter: str,
    nominal: float,
    delta_at_recovery_start: float,
    simulated_recovery_elapsed_s: float,
) -> float:
    """Exponential decay of `delta_at_recovery_start` toward 0, half-life 1 simulated hour.

    Storyline-agnostic (see module docstring) — `storyline_key`/`parameter`/
    `nominal` are accepted for a uniform call signature (and to leave room
    for a future per-storyline override) but not used by this default.
    """
    if storyline_key not in STORYLINES:
        raise KeyError(storyline_key)
    elapsed = max(0.0, simulated_recovery_elapsed_s)
    return delta_at_recovery_start * (0.5 ** (elapsed / RECOVERY_HALF_LIFE_S))
