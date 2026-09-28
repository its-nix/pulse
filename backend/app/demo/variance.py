"""Deterministic fleet health-variance seeder.

**Why this exists.** The demo fleet is ~200 branches, but the curated
`app.demo.autopopulate` storylines open findings on only ~11 of them. The
other ~189 stay perfectly green (score 100), so the traffic-light grid /
region breakdown reads as "everything is 100%" — which looks fake to a
client. This seeder spreads open `Finding` rows of VARYING severity across a
deterministic slice of the *other* branches so the fleet's score distribution
looks realistic: a healthy majority, a meaningful orange band, and a red tail.

**Tuned for a well-run fleet (not "everything is on fire").** An earlier cut
of this seeder targeted ~60/25/15 green/orange/red and opened findings on
~40% of branches — on a 200-branch fleet that materialized into ~235 extra
alerts (459 open alerts total with autopopulate + drift on top), which reads
as a broken operation, not a healthy one. The distribution below is
right-sized to a HEALTHY fleet: ~88% green / ~8% orange / ~4% red, and each
non-green branch is deliberately shaped to materialize into exactly ONE open
alert (see "One alert per non-green branch" below) so the alert feed stays a
short, scannable list of watch items (~30-35 findings from this seeder), not
a wall of red. (Aside: a strict ~14/6 orange/red split is mathematically
incompatible with a ~25-50-alert feed at 200 branches — 14% orange alone is
28 alerting branches — so the alert budget, which is the thing a viewer
actually reacts to, wins over the exact band percentage.)

**How scoring turns findings into a band** (`app.scoring.health`): a system's
score is `100 - 30*crit - 12*warn - 8*trend` (floored at 0), and the branch
score is the weighted sum across the four systems (HVAC .35 / ELECTRICAL .25
/ UPS .25 / ENVIRONMENT .15). Band: >=85 green, >=70 orange, else red. Because
every weight is < 1, a *single* light finding barely moves the needle (a lone
trend on HVAC -> 97.2, still green); a *single* finding can never even reach
orange (the heaviest possible single hit, one critical on HVAC, only drops the
branch to 89.5). Note ENVIRONMENT's .15 weight means even zeroing that whole
system floors the branch at 85 — so red is reachable single-system only via
HVAC (.35 -> 65 when zeroed), which is why the red recipes concentrate there.
The recipes below were sized against that math (see the module test) so each
lands squarely in its target band with margin from the boundaries.

**One alert per non-green branch.** `app.engine.alerts` dedups new alerts on
`(equipment, details["rule"], mapped-severity)` within a 1h window; these
seeded findings carry NO `"rule"` key (rule == "") and every same-system group
in a recipe is placed on ONE point of that system (see `seed_fleet_variance`),
so the whole group collapses to a single OPEN alert (the rest are born-closed
`repeat_count` bumps) even on a real branch that has several units of that
system. The branch score still reflects the FULL finding count (scoring counts
findings, not alerts), so a red branch can read 65 off three critical findings
while contributing just one alert to the feed. TREND and WARNING both map to
the "warning" alert severity, so a recipe keeps to a single severity per system
to stay at one alert.

**Deterministic assignment.** A branch's band is a pure function of its id
(`_recipe_for`): `branch.id % 25` buckets it — 21/25 perfect green, 1/25 light
green (one trend, ~97-99 so greens aren't a suspicious flat 100), 2/25 orange,
1/25 red -> ~88/8/4 green/orange/red. Because the assignment keys off the id
alone (never off which other branches happen to be eligible), it is stable
across runs and independent of the auto-populate scenario set. Consecutive
branch ids cycle through all 25 residues, so the split holds over any
contiguous fleet regardless of the starting id, and the varied systems in each
recipe spread the deductions across regions (regions are assigned in branch
order upstream) and systems, so the region breakdown varies too. Non-green
residues sit low in the wheel (21-24) so even a small fleet still spans all
three bands.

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
from app.models.fleet import Branch, BuildingSystem, Equipment, MonitoringPoint, PointSource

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

# Light-green: a single low-impact TREND finding so the branch reads ~97-99
# instead of a suspicious flat 100 (still firmly green). One warning-severity
# alert. Varied system so region/system breakdowns move.
_LIGHT_GREEN: list[Recipe] = [
    [(_HVAC, _TREND)],        # 97.2
    [(_ELEC, _TREND)],        # 98.0
    [(_UPS, _TREND)],         # 98.0
    [(_ENV, _TREND)],         # 98.8
]

# Orange (70-85): the minimum to land a single system in the band while
# keeping to ONE severity per system (one alert per recipe — see module
# docstring "One alert per non-green branch"). Systems vary across recipes so
# the fleet's problems aren't all HVAC. One recipe is warnings-only (a softer
# "watch" item in the feed). Each verified in [70, 85) with margin (see
# test_fleet_variance).
_ORANGE: list[Recipe] = [
    [(_HVAC, _CRIT), (_HVAC, _CRIT)],                             # 79.0  (1 critical alert)
    [(_ELEC, _CRIT), (_ELEC, _CRIT), (_ELEC, _CRIT)],            # 77.5  (1 critical alert)
    [(_UPS, _CRIT), (_UPS, _CRIT), (_UPS, _CRIT)],               # 77.5  (1 critical alert)
    [(_HVAC, _WARN), (_HVAC, _WARN), (_HVAC, _WARN), (_HVAC, _WARN)],  # 83.2 (1 warning alert)
]

# Red (<70): concentrated HVAC criticals — HVAC's .35 weight is the only single
# system heavy enough to drive a branch red on its own while still collapsing
# to ONE alert (a cross-system red would cost a second alert; see module
# docstring). Red is deliberately the rarest band.
_RED: list[Recipe] = [
    [(_HVAC, _CRIT), (_HVAC, _CRIT), (_HVAC, _CRIT)],             # 68.5  (1 critical alert)
    [(_HVAC, _CRIT), (_HVAC, _CRIT), (_HVAC, _CRIT), (_HVAC, _CRIT)],  # 65.0 (1 critical alert)
]


def _recipe_for(branch_id: int) -> Recipe | None:
    """The variance recipe for a branch, purely from its id. None means leave
    the branch perfectly green (no findings). 25 buckets: 21 perfect green,
    1 light green, 2 orange, 1 red -> ~88/8/4 green/orange/red. Non-green
    residues sit at 21-24 (low in the wheel) so a small fleet still spans all
    three bands."""
    bucket = branch_id % 25
    if bucket <= 20:
        return None
    if bucket == 24:
        return _LIGHT_GREEN[branch_id % len(_LIGHT_GREEN)]
    if bucket in (21, 22):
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


async def _branches_with_ingest_points(db: AsyncSession) -> set[int]:
    """Branches with at least one non-`sim` point: never seeded."""
    rows = (
        await db.execute(
            select(Equipment.branch_id)
            .join(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
            .where(MonitoringPoint.source != PointSource.SIM.value)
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
    # Synthetic findings exist only where the simulator writes. With it off (a
    # pilot instance) or on a branch with any replay/device point, a seeded
    # finding would read as real evidence (ingestion spec §5).
    if not settings.demo_variance or not settings.simulator_enabled:
        return 0

    branch_ids = (await db.execute(select(Branch.id).order_by(Branch.id))).scalars().all()
    if not branch_ids:
        return 0

    skip = await _branches_with_open_findings(db) | await _branches_with_ingest_points(db)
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
        # Place ALL of a system's findings on the SAME (first) point of that
        # system, so the same-severity group collapses to ONE open alert via
        # the engine's (equipment, rule="", severity) dedup — even on a real
        # branch with several units of that system (whose points would
        # otherwise land on distinct equipment -> distinct alerts). The branch
        # score still deducts per finding (scoring counts findings, not
        # alerts), so concentration changes the alert count, not the band.
        for system, severity in recipe:
            sys_points = points.get(branch_id, {}).get(system)
            if not sys_points:
                continue
            point_id = sys_points[0]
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
