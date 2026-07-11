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
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.demo.storylines import STORYLINES
from app.models.audit import AuditLog
from app.models.fleet import Branch, Equipment
from app.models.scenario import ScenarioRun, ScenarioStatus
from app.models.user import User

MIN_WARP_FACTOR = 1.0
MAX_WARP_FACTOR = 10000.0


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
