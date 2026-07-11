"""Scenario overlay: the single composition point shared by the tick writer and the
live WebSocket streamer (Plan 7 Task 2, spec §4.1 "internally honest, externally
natural").

Both simulation tiers must show the identical elevated value for the same
`(equipment_id, parameter, now)` whenever a `ScenarioRun` is active or
recovering over that point — this module is where that invariant is
enforced, so `app.simulator.tick.run_tick` and `app.api.live.build_frame`
each call `scenario_value` on top of the same healthy `base_value` they
already compute via `app.simulator.signal` (`value_at`/`batch_values`,
unmodified — this module never touches that one).

`scenario_value` is a pure function: every timestamp it needs
(`run.started_at`, `run.recovery_at`, `now`) is supplied by the caller, never
read from the wall clock (Plan 7 Global Constraint — determinism). The two
DB-touching helpers (`load_active_runs`, `load_active_runs` alone — see
below) are the only I/O in this module, and each is a single `SELECT`.

Curve math delegation: `app.demo.storylines.curve`/`recovery_delta` are
unmodified Task 1 pure functions; this module's only original math is (a)
picking the right `nominal` to hand them (`_curve_nominal` — the `ups_aging`
special case flagged in Task 1's report: that storyline's delta is sized
against the equipment's tracked UPS baseline, not the point's catalog
nominal) and (b) composing `base_value + delta` and clamping where the
composed value would otherwise leave its physical range (`_CLAMP_PARAMS` —
currently only `hvac_runtime`, per the mandatory clamp contract in
`app.demo.storylines`'s module docstring: `hvac_waste`'s delta is sized
assuming the *nominal* off-hours base, so composed on top of the real
signal's on-hours bump it can exceed 1.0 pre-clamp).

RECOVERING math ("continuity at recovery_at+0"): the curve's own delta is
never persisted at the moment recovery starts (Task 1's report: "Task 2 must
recompute or cache it") — `_delta_at` below recomputes it deterministically
by re-evaluating `curve()` at the frozen `simulated_elapsed_s` the run had
accumulated as of `run.recovery_at`. Because that frozen elapsed value is
exactly what an ACTIVE run would have used one instant before recovery
started, `recovery_progress(...)` evaluated at `now == run.recovery_at`
(recovery elapsed == 0) reproduces the exact same delta the ACTIVE branch
would have produced there — no value jump at the transition instant.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.demo.storylines import curve, recovery_delta
from app.models.scenario import ScenarioRun, ScenarioStatus

# Mirrors app.engine.rules._DEFAULT_UPS_BASELINE / app.engine.forecast's own
# copy / app.api.branch_detail's own copy — same fallback for equipment whose
# `baseline` JSONB has no `ups_impedance_baseline` key yet (never set at
# fleet-build time; only ever written by a human/API tuning it).
_DEFAULT_UPS_BASELINE = 8.0

# Parameters whose COMPOSED value (base + delta) must be clamped to a
# physical range after overlay. Only `hvac_runtime` needs this today — see
# module docstring and `app.demo.storylines`'s mandatory clamp contract.
_CLAMP_PARAMS: dict[str, tuple[float, float]] = {"hvac_runtime": (0.0, 1.0)}

RunsByEquipment = dict[int, ScenarioRun]


def _curve_nominal(
    run: ScenarioRun,
    parameter: str,
    point_nominal: float,
    equipment_baseline: dict[str, Any] | None,
) -> float:
    """The `nominal` argument to hand `curve()`/`recovery_delta()`.

    Every storyline/parameter uses the monitoring point's own catalog
    nominal *except* `ups_aging` on `ups_impedance`, which sizes its delta
    against the equipment's tracked UPS baseline (Task 1 report's explicit
    contract for this module) — falling back to the same default every other
    reader of `ups_impedance_baseline` uses when the equipment has never had
    one tuned.
    """
    if run.storyline == "ups_aging" and parameter == "ups_impedance":
        return float(
            (equipment_baseline or {}).get("ups_impedance_baseline", _DEFAULT_UPS_BASELINE)
        )
    return point_nominal


def _simulated_elapsed_s(started_at: datetime, now: datetime, warp_factor: float) -> float:
    return max(0.0, (now - started_at).total_seconds()) * warp_factor


def recovery_progress(
    run: ScenarioRun,
    parameter: str,
    point_nominal: float,
    now: datetime,
    *,
    equipment_baseline: dict[str, Any] | None = None,
) -> float:
    """The current overlay delta for a RECOVERING run's `parameter` at `now`.

    0.0 for any run not currently RECOVERING (defensive — callers are
    expected to check `run.status` first, but this keeps the function total).
    Shared by `scenario_value`'s own RECOVERING branch and
    `app.demo.service.complete_recovered_runs`'s "has this decayed enough to
    close?" check, so both use identical curve arithmetic (no drift between
    "what value the presenter sees" and "when the run auto-completes").
    """
    if run.status != ScenarioStatus.RECOVERING or run.recovery_at is None:
        return 0.0
    curve_nominal = _curve_nominal(run, parameter, point_nominal, equipment_baseline)
    frozen_elapsed_s = _simulated_elapsed_s(run.started_at, run.recovery_at, run.warp_factor)
    delta_at_recovery_start = curve(
        run.storyline, parameter, curve_nominal, frozen_elapsed_s, run.params
    )
    recovery_elapsed_s = _simulated_elapsed_s(run.recovery_at, now, run.warp_factor)
    return recovery_delta(
        run.storyline, parameter, curve_nominal, delta_at_recovery_start, recovery_elapsed_s
    )


def scenario_value(
    equipment_id: int,
    parameter: str,
    base_value: float,
    point_nominal: float,
    now: datetime,
    runs_by_equipment: RunsByEquipment,
    *,
    equipment_baseline: dict[str, Any] | None = None,
) -> float:
    """The COMPOSED final value for one point at `now` — the one overlay both
    simulation tiers call.

    - No run covering `equipment_id`: `base_value` unchanged (pass-through).
    - ACTIVE run: `base_value + curve(simulated_elapsed = (now - started_at) *
      warp_factor)`.
    - RECOVERING run: `base_value + recovery_progress(...)` (delta frozen at
      `run.recovery_at`, decaying from there — see module docstring
      "continuity" note).
    - Any other status (COMPLETED/ABORTED can't appear in
      `runs_by_equipment` per `load_active_runs`, but defensively):
      `base_value` unchanged.

    Composed value is clamped per `_CLAMP_PARAMS` (currently `hvac_runtime`
    -> `[0, 1]`) — this is the ONLY place that clamp is applied, per
    `app.demo.storylines`'s mandatory contract note.
    """
    run = runs_by_equipment.get(equipment_id)
    if run is None:
        return base_value

    if run.status == ScenarioStatus.ACTIVE:
        curve_nominal = _curve_nominal(run, parameter, point_nominal, equipment_baseline)
        elapsed_s = _simulated_elapsed_s(run.started_at, now, run.warp_factor)
        delta = curve(run.storyline, parameter, curve_nominal, elapsed_s, run.params)
    elif run.status == ScenarioStatus.RECOVERING:
        delta = recovery_progress(
            run, parameter, point_nominal, now, equipment_baseline=equipment_baseline
        )
    else:
        return base_value

    composed = base_value + delta
    clamp = _CLAMP_PARAMS.get(parameter)
    if clamp is not None:
        composed = max(clamp[0], min(clamp[1], composed))
    return composed


async def load_active_runs(db: AsyncSession) -> tuple[RunsByEquipment, set[int]]:
    """One query: every ACTIVE + RECOVERING `ScenarioRun`, split into the two
    shapes both callers need.

    Returns `(runs_by_equipment, outage_branch_ids)`:
      - `runs_by_equipment`: `{equipment_id: ScenarioRun}` for every non-outage
        run (`equipment_id IS NOT NULL`) — the hot per-point overlay lookup
        `scenario_value` consumes. At most one ACTIVE-or-RECOVERING run per
        equipment at a time (enforced by `app.demo.service.trigger`'s
        conflict check), so this dict is unambiguous.
      - `outage_branch_ids`: branch ids with an ACTIVE-or-RECOVERING
        `gateway_outage` run (`equipment_id IS NULL`) — the branch should stay
        offline (no readings, `gateway_online=False`) for the run's entire
        ACTIVE+RECOVERING lifetime. In practice an outage run should never
        actually reach RECOVERING (`app.demo.service.abort_outage` completes
        it synchronously instead — see that function's docstring for why),
        but this stays inclusive of RECOVERING defensively rather than
        assuming that invariant holds forever.
    """
    stmt = select(ScenarioRun).where(
        ScenarioRun.status.in_((ScenarioStatus.ACTIVE, ScenarioStatus.RECOVERING))
    )
    runs = (await db.execute(stmt)).scalars().all()
    runs_by_equipment: RunsByEquipment = {}
    outage_branch_ids: set[int] = set()
    for run in runs:
        if run.equipment_id is not None:
            runs_by_equipment[run.equipment_id] = run
        else:
            outage_branch_ids.add(run.branch_id)
    return runs_by_equipment, outage_branch_ids
