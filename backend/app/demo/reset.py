"""Surgical demo-state reset — clear the demo's *generated* state so a live
deploy can be re-seeded from a clean baseline (reset -> autopopulate ->
variance -> ~25-50-alert baseline).

**What this is (and is NOT).** This is the coarse "wipe the demo mess"
operation the re-seed workflow needs on the VPS: it deletes EVERY demo-derived
`Finding`, `Alert`, and `ScenarioRun` row fleet-wide, so the two seeders'
idempotency guards (`autopopulate_demo._already_populated` short-circuits on
any ACTIVE/RECOVERING run or any open finding; `seed_fleet_variance` skips
branches that already have an open finding) both see a blank slate and
repopulate fully. It is intentionally SIMPLER and BROADER than
`app.api.demo.perform_reset` (the window-scoped, threshold-restoring,
CAgg-refreshing "logical reset between demo sessions"): this one is a
re-seed primitive, not a session reset — it does not touch thresholds or
readings at all.

**Deletion scope (exact) — only the demo's generated artifacts:**
  * every `Alert` row (cascades to its `NotificationDelivery`, `OutboxMessage`,
    and service-call `WorkOrder` children — all `ON DELETE CASCADE` on
    `alert_id`, see those models);
  * every `Finding` row (open or closed — cascades to any `Alert` still
    pointing at it, already covered above);
  * every `ScenarioRun` row.

**MUST NOT touch (and does not):** `users`, `approved_emails`, the fleet
(`branches` / `equipment` / `monitoring_points`), `readings`, sessions, the
signup allowlist, or `threshold_configs`. Those are either real
identity/fleet data or (readings/thresholds) regenerated/kept by other means;
a re-seed only needs the finding/alert/scenario layer cleared.

**Note on residual scenario state.** A `gateway_outage` run leaves
`Branch.gateway_online = False`, and an active equipment run leaves a
`baseline["warp"]` tag on its `Equipment` — both live on `branches`/`equipment`
rows this function deliberately does not modify (fleet is off-limits). The
re-seed's `autopopulate_demo` does not open outages and re-tags warp on the
equipment it re-triggers, so this is a non-issue for the reset -> re-seed
flow; use `app.api.demo.perform_reset` if a full session teardown (outage
restore, warp untag, threshold restore) is what you actually want.

**Safe & idempotent.** Bulk `DELETE`s in one transaction; a second run finds
nothing left to delete and is a clean no-op (returns all-zero counts). Not
config-gated — it is an explicit operator action, not part of the boot path.

**Standalone.** `python -m app.demo.reset` runs it against the configured DB.
"""

from __future__ import annotations

import asyncio
import logging
from typing import cast

from sqlalchemy import delete
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import Base
from app.demo.autopopulate import autopopulate_demo
from app.demo.variance import seed_fleet_variance
from app.models.alert import Alert
from app.models.finding import Finding
from app.models.scenario import ScenarioRun

logger = logging.getLogger(__name__)


async def _delete_all(db: AsyncSession, model: type[Base]) -> int:
    """`db.execute(delete(model))` -> rowcount, typed via the same
    `cast(CursorResult, ...)` pattern `app.api.demo` / `app.simulator.tick`
    use (a bare `Result[Any]` has no statically-known `.rowcount`)."""
    result = cast(CursorResult, await db.execute(delete(model)))
    return result.rowcount or 0


async def reset_demo_state(db: AsyncSession) -> dict[str, int]:
    """Delete all demo-generated `Alert`, `Finding`, and `ScenarioRun` rows so
    the fleet can be re-seeded from scratch. See the module docstring for the
    exact scope and the (deliberate) things it leaves untouched.

    Returns a `{alerts_deleted, findings_deleted, scenario_runs_deleted}` count
    dict (all zero on a second, no-op run). One transaction; safe to re-run.
    """
    # Alerts first (cascades deliveries/outbox/work-orders via their
    # ON DELETE CASCADE alert_id FKs), then findings (any alert still pointing
    # at one was already removed above), then scenario runs (nothing FKs to
    # them). Deleting alerts before findings also means the finding delete
    # never has to cascade, keeping the DELETE plans simple.
    alerts_deleted = await _delete_all(db, Alert)
    findings_deleted = await _delete_all(db, Finding)
    scenario_runs_deleted = await _delete_all(db, ScenarioRun)
    await db.commit()

    counts = {
        "alerts_deleted": alerts_deleted,
        "findings_deleted": findings_deleted,
        "scenario_runs_deleted": scenario_runs_deleted,
    }
    logger.info(
        "demo reset: cleared %d alerts, %d findings, %d scenario runs",
        alerts_deleted,
        findings_deleted,
        scenario_runs_deleted,
    )
    return counts


async def reseed_demo(db: AsyncSession) -> dict[str, int]:
    """The documented re-seed workflow as one call: `reset_demo_state` ->
    `autopopulate_demo` -> `seed_fleet_variance`. Used by the public demo
    instance's periodic job (`app.main`, `settings.public_demo`) so the fleet
    always shows a fresh, populated baseline. Both seeders keep their own
    config flags (`demo_autopopulate`, `demo_variance`).
    """
    counts = await reset_demo_state(db)
    counts["scenarios_triggered"] = await autopopulate_demo(db)
    counts["variance_findings_seeded"] = await seed_fleet_variance(db)
    return counts


async def main() -> None:
    """Clear the demo's generated state against the configured database
    standalone — e.g. `python -m app.demo.reset` on a live deploy, before
    re-running `python -m app.demo.autopopulate` and `python -m
    app.demo.variance` for a clean baseline."""
    from app.core.db import SessionLocal

    async with SessionLocal() as db:
        counts = await reset_demo_state(db)
    print(
        "demo reset: cleared "
        f"{counts['alerts_deleted']} alerts, "
        f"{counts['findings_deleted']} findings, "
        f"{counts['scenario_runs_deleted']} scenario runs"
    )


if __name__ == "__main__":
    asyncio.run(main())
