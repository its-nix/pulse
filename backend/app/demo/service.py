"""Demo scenario service: trigger/abort/recover a `ScenarioRun` lifecycle (Plan 7 Task 1).

Scope boundary (binding for Task 2/4, spelled out here since it's easy to
assume otherwise): this module only manages `ScenarioRun` rows,
`equipment.baseline["warp"]` tagging, and audit trail rows. It never writes
readings, findings, or alerts, and — notably for the `gateway_outage`
storyline — it never touches `Branch.gateway_online`. Flipping that flag
(and skipping/resuming tick generation for the branch) is Task 2's job,
driven by reading `active_runs()`/the partial index on `scenario_runs`, not
by anything this module does at trigger/abort time. A `gateway_outage` run
triggered here is inert until Task 2's tick loop notices it.

Error contract for Task 4 (API layer): `ScenarioValidationError` (a
`ValueError` subclass) covers every input-validation failure — unknown
storyline, missing/mismatched equipment, out-of-range `warp_factor` — and is
intended to map to HTTP 422. `ScenarioConflictError` is raised only for an
already-active/recovering run on the same equipment (or, for
`gateway_outage`, the same branch) and is intended to map to HTTP 409.

Audit actor contract: `trigger()` receives `created_by` (a `User.id`) and
resolves it to a username for the audit row's `actor` field — a real,
user-attributed action. `abort()`/`complete_recovery()` deliberately do NOT
take an actor/user argument (their signatures are fixed by this task's brief
as `(db, run, *, now)`): `complete_recovery` in particular is called both by
a human's earlier `abort()` (recovery finishing later) and by Task 2's own
auto-recovery tick post-hook (recovery triggered by a work-order close, no
HTTP request in the loop at all) — there is no single "acting user" to
attribute either call to. Both write their audit rows with `actor=None`. If
Task 4 wants a specific manager's name attached to an abort click, it should
write its own supplementary `AuditLog` row at the API layer with the
request's authenticated user, the same double-audit pattern
`app.api.workplan.create_service_call` already uses for `service_call_created`.

--- Plan 7 Task 2 additions (below `active_runs()`) ---

The scope boundary above ("this module never touches Branch.gateway_online")
was Task 1's; Task 2 owns that flag now, via the four functions at the
bottom of this file:

  - `ensure_outage_offline` / `abort_outage`: the outage lifecycle's
    gateway_online writes. Split pre-tick vs. on-demand rather than folded
    into `trigger`/`abort` themselves, because those two stay Task 1's
    validation-only API (trigger() still never touches gateway_online, per
    its own docstring above) — `app.main._run_tick_job` calls
    `ensure_outage_offline` itself, every tick, right after
    `overlay.load_active_runs` and before `run_tick` (see that module for
    why the ordering matters: `run_tick`'s own
    `WHERE gateway_online.is_(True)` filter is what actually skips the
    branch's readings, so the flag must already be False before `run_tick`
    runs, not after).
  - `abort_outage` is the DECISION from the Task 2 brief: "abort on an
    outage run -> complete_recovery immediately (no curve) +
    gateway_online=true". An outage has no decaying signal to visually
    recover from (no readings are ever overlaid for it — the whole run is
    "branch is offline or it isn't"), so unlike the generic `abort()` above
    (ACTIVE -> RECOVERING, decay, then a later `complete_recovery` call)
    this one is a single synchronous ACTIVE -> ABORTED transition that also
    restores connectivity in the same call. It intentionally does NOT reuse
    `abort()` + `complete_recovery()` in sequence (that would leave a
    RECOVERING window with `gateway_online` still False and no curve
    decaying anything during it — a pointless, presenter-visible stall).
  - `auto_recover_from_work_orders` / `complete_recovered_runs`: the P6
    mandate (d) post-tick hooks. Both run from `app.main._run_tick_job`
    right after `sync_alerts` (not before) because they read state
    `sync_alerts` itself just produced this same tick: a work order closed
    moments ago sets `Alert.closed_reason='work_order'` via
    `app.api.workplan`, but the *scenario* run only needs to notice that
    fact once, on whatever tick comes after — there is no correctness
    requirement to notice it mid-tick, and running after the alert/rule
    machinery keeps this module a pure consumer of already-committed state
    rather than racing it. Both are cheap: `auto_recover_from_work_orders`
    is a single indexed join query; `complete_recovered_runs` only ever
    iterates the handful of concurrently RECOVERING runs a live demo can
    have (`active_runs()` already documents this rarity), each incurring one
    small `MonitoringPoint` lookup to test its storyline's affected
    parameters for decay.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.demo.storylines import STORYLINES
from app.models.alert import Alert
from app.models.audit import AuditLog
from app.models.fleet import Branch, Equipment, MonitoringPoint
from app.models.scenario import ScenarioRun, ScenarioStatus
from app.models.user import User
from app.simulator import overlay

MIN_WARP_FACTOR = 1.0
MAX_WARP_FACTOR = 10000.0

# P6 mandate (d): a RECOVERING run is considered fully decayed — and gets
# `complete_recovery`d — once every affected parameter's overlay delta has
# fallen within this fraction of the parameter's nominal value. 1% (not 0%)
# because the exponential decay in `app.demo.storylines.recovery_delta` only
# asymptotes toward zero and never mathematically reaches it.
_RECOVERY_COMPLETE_FRACTION = 0.01


class ScenarioValidationError(ValueError):
    """Invalid trigger request. Task 4 maps this to HTTP 422."""


class ScenarioConflictError(Exception):
    """An ACTIVE/RECOVERING run already covers the same equipment/branch. Maps to HTTP 409."""


def _audit(db: AsyncSession, actor: str | None, action: str, **details: Any) -> None:
    db.add(AuditLog(actor=actor, action=action, entity="scenario_run", details=dict(details)))


async def _existing_conflict(
    db: AsyncSession, *, branch_id: int, equipment_id: int | None
) -> ScenarioRun | None:
    stmt = select(ScenarioRun).where(
        ScenarioRun.branch_id == branch_id,
        ScenarioRun.status.in_((ScenarioStatus.ACTIVE, ScenarioStatus.RECOVERING)),
    )
    if equipment_id is None:
        # Gateway outage: conflict scope is the whole branch. The model only
        # ever leaves equipment_id NULL for an outage run, so filtering on
        # that is exactly "another outage run on this branch".
        stmt = stmt.where(ScenarioRun.equipment_id.is_(None))
    else:
        stmt = stmt.where(ScenarioRun.equipment_id == equipment_id)
    return (await db.execute(stmt)).scalars().first()


async def trigger(
    db: AsyncSession,
    *,
    storyline_key: str,
    branch_id: int,
    equipment_id: int | None,
    warp_factor: float,
    created_by: int,
    now: datetime,
    params: dict[str, Any] | None = None,
) -> ScenarioRun:
    storyline = STORYLINES.get(storyline_key)
    if storyline is None:
        raise ScenarioValidationError(f"unknown_storyline:{storyline_key}")

    if not (MIN_WARP_FACTOR <= warp_factor <= MAX_WARP_FACTOR):
        raise ScenarioValidationError("warp_factor_out_of_range")

    branch = await db.get(Branch, branch_id)
    if branch is None:
        raise ScenarioValidationError("branch_not_found")

    equipment: Equipment | None = None
    if storyline.is_outage:
        if equipment_id is not None:
            raise ScenarioValidationError("outage_storyline_takes_no_equipment")
    else:
        if equipment_id is None:
            raise ScenarioValidationError("equipment_required")
        equipment = await db.get(Equipment, equipment_id)
        if equipment is None:
            raise ScenarioValidationError("equipment_not_found")
        if equipment.branch_id != branch_id:
            raise ScenarioValidationError("equipment_not_in_branch")
        if storyline.system is not None and equipment.system != storyline.system:
            raise ScenarioValidationError("equipment_system_mismatch")

    conflict = await _existing_conflict(db, branch_id=branch_id, equipment_id=equipment_id)
    if conflict is not None:
        raise ScenarioConflictError(f"active_run_exists:{conflict.id}")

    if equipment is not None:
        # Full-dict reassignment for the JSONB column — mutating the dict in
        # place doesn't register as a change (same convention as
        # `app.engine.rules`'s `ups_impedance_baseline` reads/writes).
        equipment.baseline = {**(equipment.baseline or {}), "warp": warp_factor}

    run = ScenarioRun(
        storyline=storyline_key,
        branch_id=branch_id,
        equipment_id=equipment_id,
        warp_factor=warp_factor,
        params=dict(params or {}),
        status=ScenarioStatus.ACTIVE,
        started_at=now,
        created_by=created_by,
    )
    db.add(run)
    await db.flush()

    creator = await db.get(User, created_by)
    _audit(
        db,
        creator.username if creator is not None else None,
        "scenario_triggered",
        scenario_run_id=run.id,
        storyline=storyline_key,
        branch_id=branch_id,
        equipment_id=equipment_id,
        warp_factor=warp_factor,
        params=dict(params or {}),
    )
    await db.commit()
    return run


async def abort(db: AsyncSession, run: ScenarioRun, *, now: datetime) -> ScenarioRun:
    """Manual "עצור" action: ACTIVE -> RECOVERING. Recovery itself does the cleanup."""
    if run.status != ScenarioStatus.ACTIVE:
        raise ScenarioValidationError("run_not_active")

    run.status = ScenarioStatus.RECOVERING
    run.recovery_at = now
    # Full-dict reassignment (JSONB mutation convention, see trigger() above).
    # `complete_recovery` reads this to decide COMPLETED vs ABORTED.
    run.params = {**run.params, "aborted": True}

    _audit(db, None, "scenario_aborted", scenario_run_id=run.id)
    await db.commit()
    return run


async def complete_recovery(db: AsyncSession, run: ScenarioRun, *, now: datetime) -> ScenarioRun:
    """RECOVERING -> COMPLETED (or ABORTED if `abort()` set it). Untags warp_factor."""
    if run.status != ScenarioStatus.RECOVERING:
        raise ScenarioValidationError("run_not_recovering")

    if run.equipment_id is not None:
        equipment = await db.get(Equipment, run.equipment_id)
        if equipment is not None and "warp" in (equipment.baseline or {}):
            equipment.baseline = {
                k: v for k, v in equipment.baseline.items() if k != "warp"
            }

    run.ended_at = now
    run.status = (
        ScenarioStatus.ABORTED if run.params.get("aborted") else ScenarioStatus.COMPLETED
    )

    _audit(
        db, None, "scenario_recovery_completed",
        scenario_run_id=run.id, status=run.status.value,
    )
    await db.commit()
    return run


async def active_runs(db: AsyncSession) -> list[ScenarioRun]:
    """All ACTIVE + RECOVERING runs, oldest first."""
    stmt = (
        select(ScenarioRun)
        .where(ScenarioRun.status.in_((ScenarioStatus.ACTIVE, ScenarioStatus.RECOVERING)))
        .order_by(ScenarioRun.started_at)
    )
    return list((await db.execute(stmt)).scalars().all())


# --- Plan 7 Task 2: outage lifecycle + auto-recovery post-hooks ------------


async def ensure_outage_offline(db: AsyncSession, branch_ids: set[int], *, now: datetime) -> int:
    """Idempotently sets `gateway_online=False` for every branch in `branch_ids`
    that isn't already offline.

    Called every tick's pre-hook (`app.main._run_tick_job`, right after
    `overlay.load_active_runs`, before `run_tick`) with that call's
    `outage_branch_ids` — covers both "a `gateway_outage` run was just
    triggered and `trigger()` itself never touched this flag" (see module
    docstring) and "the flag somehow drifted back to True while the run is
    still ACTIVE/RECOVERING" (defensive). A no-op call (every branch already
    offline, or an empty set) does not commit — keeps a no-outage tick from
    taking an unnecessary write lock.
    """
    if not branch_ids:
        return 0
    stmt = select(Branch).where(Branch.id.in_(branch_ids), Branch.gateway_online.is_(True))
    rows = (await db.execute(stmt)).scalars().all()
    for branch in rows:
        branch.gateway_online = False
    if rows:
        await db.commit()
    return len(rows)


async def abort_outage(db: AsyncSession, run: ScenarioRun, *, now: datetime) -> ScenarioRun:
    """Manual "עצור" action for a `gateway_outage` run: ACTIVE -> ABORTED in one
    synchronous call, restoring `gateway_online=True` immediately.

    See the module docstring's "Plan 7 Task 2 additions" section for why this
    does not reuse `abort()` + `complete_recovery()`: an outage has no curve
    to decay, so there is nothing for a RECOVERING interval to visually
    accomplish — the branch is either offline or it isn't.
    """
    if run.status != ScenarioStatus.ACTIVE:
        raise ScenarioValidationError("run_not_active")
    if run.equipment_id is not None:
        raise ScenarioValidationError("not_an_outage_run")

    run.ended_at = now
    # Always ABORTED (never COMPLETED): unlike an equipment run's natural
    # curve-decays-to-nominal completion, an outage run only ever ends via a
    # deliberate stop — there is no "it decayed on its own" path for a flag
    # that's simply True or False.
    run.status = ScenarioStatus.ABORTED

    branch = await db.get(Branch, run.branch_id)
    if branch is not None:
        branch.gateway_online = True

    _audit(
        db, None, "scenario_recovery_completed",
        scenario_run_id=run.id, status=run.status.value,
    )
    await db.commit()
    return run


async def auto_recover_from_work_orders(db: AsyncSession, *, now: datetime) -> int:
    """P6 mandate (d): ACTIVE (equipment) runs whose equipment has an Alert
    closed via a work order since the run started transition to RECOVERING.

    "Since the run started" (`Alert.closed_at >= ScenarioRun.started_at`) is
    the join predicate that keeps this from matching a stale, unrelated
    work-order closure from a previous, already-completed run on the same
    equipment — only a closure that happened *during* this run's own
    ACTIVE window counts as "the presenter fixed this scenario's problem".
    Outage runs are excluded (`equipment_id IS NOT NULL`) — they have no
    linked equipment/alert to close a work order against; their abort path
    is `abort_outage` instead.
    """
    stmt = (
        select(ScenarioRun)
        .join(Alert, Alert.equipment_id == ScenarioRun.equipment_id)
        .where(
            ScenarioRun.status == ScenarioStatus.ACTIVE,
            ScenarioRun.equipment_id.is_not(None),
            Alert.closed_reason == "work_order",
            Alert.closed_at.is_not(None),
            Alert.closed_at >= ScenarioRun.started_at,
        )
        .distinct()
    )
    runs = (await db.execute(stmt)).scalars().all()
    for run in runs:
        run.status = ScenarioStatus.RECOVERING
        run.recovery_at = now
        _audit(db, None, "scenario_auto_recovery", scenario_run_id=run.id)
    if runs:
        await db.commit()
    return len(runs)


async def _fully_recovered(db: AsyncSession, run: ScenarioRun, *, now: datetime) -> bool:
    """True once every parameter the run's storyline affects has decayed to
    within `_RECOVERY_COMPLETE_FRACTION` of its nominal value.

    Reuses `overlay.recovery_progress` (the exact same curve arithmetic
    `scenario_value` composes into readings/frames) so "when does this close"
    can never drift from "what value the presenter is actually seeing decay".
    """
    storyline = STORYLINES[run.storyline]
    if not storyline.affected_parameters:
        return True
    points = (
        await db.execute(
            select(MonitoringPoint.parameter, MonitoringPoint.nominal).where(
                MonitoringPoint.equipment_id == run.equipment_id,
                MonitoringPoint.parameter.in_(storyline.affected_parameters),
            )
        )
    ).all()
    if not points:
        return True

    equipment = await db.get(Equipment, run.equipment_id)
    baseline = equipment.baseline if equipment is not None else None

    for parameter, nominal in points:
        delta = overlay.recovery_progress(run, parameter, nominal, now, equipment_baseline=baseline)
        # `nominal > 0` guard (P7 final review, mandate 7): the closeness
        # check below is a *percentage-of-nominal* test
        # (`abs(delta) > fraction * nominal`) — with `nominal == 0` that
        # threshold is always 0, so any nonzero decaying delta would forever
        # read as "not yet recovered enough" and the run would never
        # auto-complete. A parameter can only have `nominal == 0` in the
        # catalog for one that has no meaningful "percent of nominal"
        # concept to begin with (there is no such affected parameter today,
        # but nothing prevents one being added), so treating it as always
        # "recovered enough" here is the only sound reading of a threshold
        # that can't be computed — not a bug, a deliberate exemption.
        if nominal > 0 and abs(delta) > _RECOVERY_COMPLETE_FRACTION * nominal:
            return False
    return True


async def complete_recovered_runs(db: AsyncSession, *, now: datetime) -> int:
    """P6 mandate (d): RECOVERING runs whose overlay delta has decayed close
    enough to nominal (`_fully_recovered`) get `complete_recovery`d.

    Outage runs shouldn't normally reach RECOVERING at all (`abort_outage`
    completes them synchronously instead — see that function's docstring),
    but this stays defensive: a RECOVERING outage run here is treated as
    immediately complete (no curve to wait on) and its branch is restored to
    `gateway_online=True` in the same pass, via `complete_recovery` itself
    (which already no-ops the equipment-untag step when `equipment_id is
    None` — see that function above).
    """
    recovering = [r for r in await active_runs(db) if r.status == ScenarioStatus.RECOVERING]
    completed = 0
    for run in recovering:
        if run.equipment_id is None:
            await complete_recovery(db, run, now=now)
            branch = await db.get(Branch, run.branch_id)
            if branch is not None:
                branch.gateway_online = True
                await db.commit()
            completed += 1
            continue

        if await _fully_recovered(db, run, now=now):
            await complete_recovery(db, run, now=now)
            completed += 1
    return completed
