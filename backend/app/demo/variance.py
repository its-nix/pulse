"""Deterministic fleet health-variance seeder.

**Why this exists.** The demo fleet is ~200 branches, but the curated
`app.demo.autopopulate` storylines open findings on only ~11 of them. The
other ~189 stay perfectly green (score 100), so the traffic-light grid /
region breakdown reads as "everything is 100%" — which looks fake to a
client. This seeder spreads open `Finding` rows of VARYING severity across a
deterministic slice of the *other* branches so the fleet's score distribution
looks realistic: a healthy majority, a meaningful orange band, and a red tail.

**How scoring turns findings into a band** (`app.scoring.health`): a system's
score is `100 - 30*crit - 12*warn - 8*trend` (floored at 0), and the branch
score is the weighted sum across the four systems (HVAC .35 / ELECTRICAL .25
/ UPS .25 / ENVIRONMENT .15). Band: >=85 green, >=70 orange, else red. Because
every weight is < 1, a *single* light finding barely moves the needle (a lone
trend on HVAC -> 97.2, still green); pushing a branch into orange takes a
critical plus another hit, and red takes several. The recipes below were
sized against that math (see the module test) so each lands squarely in its
target band with margin from the boundaries.

**Deterministic assignment.** A branch's band is a pure function of its id
(`_recipe_for`): `branch.id % 20` buckets it — 12/20 green (9 perfect + 3 with
one light finding), 5/20 orange, 3/20 red. Because the assignment keys off the
id alone (never off which other branches happen to be eligible), it is stable
across runs and independent of the auto-populate scenario set. Consecutive
branch ids cycle through all 20 residues, so the ~60/25/15 split holds over
any contiguous fleet regardless of the starting id, and the varied systems in
each recipe spread the deductions across regions (regions are assigned in
branch order upstream) and systems, so the region breakdown varies too.

**Additive & idempotent.** Only branches that currently have NO open finding
get seeded, so this composes with `autopopulate_demo`'s ~11 scenario branches
(they are skipped) and a re-run adds nothing (the branches it seeded now have
open findings). Returns the number of `Finding` rows created.

**Standalone.** `python -m app.demo.variance` (or `main()`) applies it against
a live deploy's DB without a reboot — e.g. after the fleet is already up.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BuildingSystem, Equipment, MonitoringPoint

logger = logging.getLogger(__name__)

_CRIT = FindingSeverity.CRITICAL
_WARN = FindingSeverity.WARNING
_TREND = FindingSeverity.TREND
_HVAC = BuildingSystem.HVAC
_ELEC = BuildingSystem.ELECTRICAL
_UPS = BuildingSystem.UPS
_ENV = BuildingSystem.ENVIRONMENT

# A recipe is the set of open findings to seed on one branch, as
# (system, severity) pairs. kind is derived: TREND severity -> trend kind,
# everything else -> rule kind (mirrors the real engine's kinds).
Recipe = list[tuple[BuildingSystem, FindingSeverity]]

# Light-green: a single low-impact finding so the branch reads ~92-99 instead
# of a suspicious flat 100. Varied system so region/system breakdowns move.
_LIGHT_GREEN: list[Recipe] = [
    [(_HVAC, _TREND)],        # 97.2
    [(_ELEC, _TREND)],        # 98.0
    [(_UPS, _TREND)],         # 98.0
    [(_ENV, _TREND)],         # 98.8
]

# Orange (70-85): a critical plus another hit, or a couple of warnings with a
# critical. Each verified in [70, 85) with margin (see test_fleet_variance).
_ORANGE: list[Recipe] = [
    [(_HVAC, _CRIT), (_ELEC, _CRIT)],                    # 82.0
    [(_HVAC, _CRIT), (_UPS, _WARN), (_UPS, _WARN)],      # 83.5
    [(_HVAC, _WARN), (_HVAC, _WARN), (_ELEC, _CRIT)],    # 84.1
    [(_HVAC, _CRIT), (_ENV, _CRIT), (_UPS, _WARN)],      # 82.0
    [(_ELEC, _CRIT), (_UPS, _CRIT), (_HVAC, _WARN)],     # 80.8
]

# Red (<70): several criticals, concentrated or spread across systems.
_RED: list[Recipe] = [
    [(_HVAC, _CRIT), (_HVAC, _CRIT), (_HVAC, _CRIT)],    # 68.5
    [(_HVAC, _CRIT), (_ELEC, _CRIT), (_UPS, _CRIT), (_HVAC, _WARN), (_HVAC, _WARN)],  # 66.1
    [(_HVAC, _CRIT), (_ELEC, _CRIT), (_UPS, _CRIT), (_ENV, _CRIT), (_HVAC, _WARN)],   # 65.8
]


def _recipe_for(branch_id: int) -> Recipe | None:
    """The variance recipe for a branch, purely from its id. None means leave
    the branch perfectly green (no findings). 20 buckets: 9 perfect green,
    3 light green, 5 orange, 3 red -> ~60/25/15 green/orange/red."""
    bucket = branch_id % 20
    if bucket < 9:
        return None
    if bucket < 12:
        return _LIGHT_GREEN[branch_id % len(_LIGHT_GREEN)]
    if bucket < 17:
        return _ORANGE[branch_id % len(_ORANGE)]
    return _RED[branch_id % len(_RED)]


async def _branches_with_open_findings(db: AsyncSession) -> set[int]:
    """Branch ids that currently have at least one open finding — the set this
    seeder must NOT touch (the auto-populate scenario branches, or a prior
    variance run)."""
    rows = (
        await db.execute(
            select(Equipment.branch_id)
            .select_from(Finding)
            .join(MonitoringPoint, Finding.monitoring_point_id == MonitoringPoint.id)
            .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
            .where(Finding.closed_at.is_(None))
            .distinct()
        )
    ).scalars().all()
    return set(rows)


async def seed_fleet_variance(db: AsyncSession) -> int:
    """Seed open `Finding` rows of varying severity across a deterministic
    spread of branches so the fleet score distribution looks realistic.

    Config-gated (`settings.demo_variance`), additive and idempotent: only
    branches with no open finding are seeded (so it composes with
    `autopopulate_demo` and a re-run is a no-op). Returns the number of
    findings created.
    """
    if not settings.demo_variance:
        return 0

    branch_ids = (await db.execute(select(Branch.id).order_by(Branch.id))).scalars().all()
    if not branch_ids:
        return 0

    skip = await _branches_with_open_findings(db)
    eligible = [b for b in branch_ids if b not in skip]
    if not eligible:
        return 0

    # Preload the monitoring points of each eligible branch, grouped by system,
    # so a recipe can pick a real point for every (system, severity) it needs
    # without a per-finding round-trip.
    point_rows = (
        await db.execute(
            select(Equipment.branch_id, Equipment.system, MonitoringPoint.id)
            .join(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
            .where(Equipment.branch_id.in_(eligible))
            .order_by(Equipment.branch_id, Equipment.system, MonitoringPoint.id)
        )
    ).all()
    points: dict[int, dict[BuildingSystem, list[int]]] = {}
    for branch_id, system, point_id in point_rows:
        points.setdefault(branch_id, {}).setdefault(system, []).append(point_id)

    # Backdate a few hours so these read as established conditions, not a burst
    # that all opened this instant.
    opened_at = datetime.now(UTC) - timedelta(hours=6)

    created = 0
    for branch_id in eligible:
        recipe = _recipe_for(branch_id)
        if recipe is None:
            continue
        # Spread same-system findings across that system's points (cycling if
        # there are fewer points than findings — duplicates on a point still
        # count per the severity group-by in `branch_scores`).
        used: dict[BuildingSystem, int] = {}
        for system, severity in recipe:
            sys_points = points.get(branch_id, {}).get(system)
            if not sys_points:
                continue
            i = used.get(system, 0)
            point_id = sys_points[i % len(sys_points)]
            used[system] = i + 1
            kind = FindingKind.TREND if severity == _TREND else FindingKind.RULE
            db.add(
                Finding(
                    monitoring_point_id=point_id,
                    kind=kind,
                    severity=severity,
                    opened_at=opened_at,
                    closed_at=None,
                    details={"source": "fleet_variance", "seeded": True},
                )
            )
            created += 1

    if created:
        await db.commit()
    logger.info("fleet variance: seeded %d findings across eligible branches", created)
    return created


async def main() -> None:
    """Apply the variance seeder against the configured database standalone —
    e.g. `python -m app.demo.variance` on an already-running deploy."""
    from app.core.db import SessionLocal

    async with SessionLocal() as db:
        created = await seed_fleet_variance(db)
    print(f"fleet variance: seeded {created} findings")


if __name__ == "__main__":
    asyncio.run(main())
