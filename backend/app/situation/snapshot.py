"""Aggregate-scope "fleet snapshot" — the density win for healthy states.

`build_snapshot` composes a compact situational overview for national/region
scopes: how the in-scope branches distribute across the three health bands, a
structural breakdown (by region at national scope, by building system at
region scope), the most-recent notable alerts, and coverage totals. It is the
counterweight to an empty action feed — a healthy fleet still gets a rich,
scannable card instead of a blank column.

**Anti-leak (binding, mirrors `app.situation.rail`'s contract):** every query
here is filtered by `WHERE branch_id IN (branch_ids)` and NOTHING else. The
`branch_ids` list is produced upstream by `app.situation.scope
.resolve_branch_ids`, which already ANDs `region_filter(user)` onto every
level. This module NEVER re-queries `region_filter` or the whole fleet — a
regional manager's snapshot therefore counts, breaks down, and lists activity
only over their own region's branches. Re-deriving the region predicate here
would be a second source of truth to drift from the first.
"""

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.situation_models import (
    ActivityItemOut,
    BandDistributionOut,
    BranchTileOut,
    BreakdownRowOut,
    CoverageOut,
    SnapshotOut,
)
from app.models.alert import Alert, AlertSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.user import User
from app.scoring.health import band as score_band
from app.scoring.health import branch_scores, national_score
from app.situation.rail import SYSTEM_LABEL_HE
from app.situation.scope import Scope, ScopeLevel

_AGGREGATE_LEVELS = {ScopeLevel.NATIONAL, ScopeLevel.REGION}

_BREAKDOWN_TITLE_REGION = "פירוק לפי אזור"
_BREAKDOWN_TITLE_SYSTEM = "פירוק לפי מערכת"

_SEVERITY_LABEL_HE: dict[AlertSeverity, str] = {
    AlertSeverity.CRITICAL: "קריטי",
    AlertSeverity.WARNING: "אזהרה",
    AlertSeverity.INFO: "מידע",
}

_RECENT_ACTIVITY_LIMIT = 6

# Worst-first ordering for the traffic-light grid, so red/orange branches
# surface above the green mass a national manager rarely needs to act on.
_BAND_ORDER = {"red": 0, "orange": 1, "green": 2}


def _relative_when(ts: datetime, now: datetime) -> str:
    """Coarse Hebrew relative-time label (never a raw timestamp, per Global
    Constraints). Buckets: הרגע / לפני N דק׳ / לפני N שעות / לפני N ימים."""
    seconds = (now - ts).total_seconds()
    if seconds < 60:
        return "הרגע"
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"לפני {minutes} דק׳"
    hours = int(minutes // 60)
    if hours < 24:
        return f"לפני {hours} שעות"
    days = int(hours // 24)
    return f"לפני {days} ימים"


async def _band_distribution(db: AsyncSession, branch_ids: list[int]) -> BandDistributionOut:
    if not branch_ids:
        return BandDistributionOut()
    scores = await branch_scores(db, branch_ids)
    dist = {"green": 0, "orange": 0, "red": 0}
    for bs in scores.values():
        dist[bs.band] = dist.get(bs.band, 0) + 1
    return BandDistributionOut(green=dist["green"], orange=dist["orange"], red=dist["red"])


async def _region_breakdown(db: AsyncSession, branch_ids: list[int]) -> list[BreakdownRowOut]:
    """National scope: one row per region present in `branch_ids`, size-
    weighted score (same roll as `app.situation.rail._national_children`),
    `count` = that region's branch count."""
    branches = (
        (await db.execute(select(Branch).where(Branch.id.in_(branch_ids)))).scalars().all()
    )
    scores = await branch_scores(db, branch_ids)
    sizes: dict[int, BranchSize] = {b.id: b.size for b in branches}

    by_region: dict[Region, list[Branch]] = {}
    for b in branches:
        by_region.setdefault(b.region, []).append(b)

    rows: list[BreakdownRowOut] = []
    for region in Region:
        region_branches = by_region.get(region)
        if not region_branches:
            continue
        region_ids = [b.id for b in region_branches]
        region_scores = {bid: scores[bid] for bid in region_ids}
        region_sizes = {bid: sizes[bid] for bid in region_ids}
        score = national_score(region_scores, region_sizes)
        rows.append(
            BreakdownRowOut(
                label=region.value,
                score=score,
                band=score_band(score),
                count=len(region_branches),
            )
        )
    return rows


async def _system_breakdown(db: AsyncSession, branch_ids: list[int]) -> list[BreakdownRowOut]:
    """Region scope: one row per building system, mean system score across the
    in-scope branches, `count` = open criticals+warnings in that system across
    the region."""
    if not branch_ids:
        return []
    scores = await branch_scores(db, branch_ids)
    rows: list[BreakdownRowOut] = []
    for system in BuildingSystem:
        sys_scores = [bs.systems[system.value] for bs in scores.values()]
        if not sys_scores:
            continue
        mean = round(sum(s.score for s in sys_scores) / len(sys_scores), 1)
        open_issues = sum(s.open_critical + s.open_warning for s in sys_scores)
        rows.append(
            BreakdownRowOut(
                label=SYSTEM_LABEL_HE[system],
                score=mean,
                band=score_band(mean),
                count=open_issues,
            )
        )
    return rows


async def _recent_activity(
    db: AsyncSession, branch_ids: list[int], now: datetime
) -> list[ActivityItemOut]:
    """The most recently opened alerts scoped to `branch_ids` (never the whole
    fleet) — the "what just happened" strip. Newest first, capped."""
    if not branch_ids:
        return []
    stmt = (
        select(Alert.title, Alert.severity, Alert.opened_at, Branch.name)
        .join(Branch, Alert.branch_id == Branch.id)
        .where(Alert.branch_id.in_(branch_ids))
        .order_by(Alert.opened_at.desc())
        .limit(_RECENT_ACTIVITY_LIMIT)
    )
    rows = (await db.execute(stmt)).all()
    return [
        ActivityItemOut(
            title=title,
            branch_name=branch_name,
            when_label=_relative_when(opened_at, now),
            kind=_SEVERITY_LABEL_HE.get(severity, severity.value),
        )
        for title, severity, opened_at, branch_name in rows
    ]


async def _coverage(db: AsyncSession, branch_ids: list[int]) -> CoverageOut:
    if not branch_ids:
        return CoverageOut()
    points = (
        await db.execute(
            select(func.count(MonitoringPoint.id))
            .select_from(MonitoringPoint)
            .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
            .where(Equipment.branch_id.in_(branch_ids))
        )
    ).scalar_one()
    gateways_online = (
        await db.execute(
            select(func.count(Branch.id)).where(
                Branch.id.in_(branch_ids), Branch.gateway_online.is_(True)
            )
        )
    ).scalar_one()
    return CoverageOut(
        branches=len(branch_ids),
        monitoring_points=points,
        gateways_online=gateways_online,
    )


async def build_branch_tiles(
    db: AsyncSession, scope: Scope, branch_ids: list[int]
) -> list[BranchTileOut]:
    """The scoped branch list backing the situation view's branch picker and
    traffic-light grid (רמזור סניפים). Aggregate scopes only (national/
    region); empty at leaf/mywork.

    Computed ENTIRELY over `branch_ids` (already region-scoped upstream by
    `resolve_branch_ids`) — the module's anti-leak contract applies verbatim:
    a regional manager's list contains only their own region's branches, never
    the whole fleet. Sorted worst-first (red → orange → green, ties by name)
    so problem branches surface for the grid; the picker re-sorts by name
    client-side.
    """
    if scope.level not in _AGGREGATE_LEVELS or not branch_ids:
        return []
    branches = (
        (await db.execute(select(Branch).where(Branch.id.in_(branch_ids)))).scalars().all()
    )
    scores = await branch_scores(db, branch_ids)
    tiles = [
        BranchTileOut(
            branch_id=b.id,
            name=b.name,
            region=b.region.value,
            score=scores[b.id].score,
            band=scores[b.id].band,
        )
        for b in branches
    ]
    tiles.sort(key=lambda t: (_BAND_ORDER.get(t.band, 3), t.name))
    return tiles


async def build_snapshot(
    db: AsyncSession, scope: Scope, branch_ids: list[int], user: User
) -> SnapshotOut | None:
    """The aggregate-scope fleet snapshot, or `None` at leaf/mywork scopes.

    Computed ENTIRELY over `branch_ids` (already region-scoped upstream) — see
    module docstring's anti-leak contract. National scope breaks down by
    region; region scope by building system.
    """
    if scope.level not in _AGGREGATE_LEVELS:
        return None

    if scope.level is ScopeLevel.NATIONAL:
        breakdown_title = _BREAKDOWN_TITLE_REGION
        breakdown = await _region_breakdown(db, branch_ids)
    else:
        breakdown_title = _BREAKDOWN_TITLE_SYSTEM
        breakdown = await _system_breakdown(db, branch_ids)

    return SnapshotOut(
        band_distribution=await _band_distribution(db, branch_ids),
        breakdown_title=breakdown_title,
        breakdown=breakdown,
        recent_activity=await _recent_activity(db, branch_ids, datetime.now(UTC)),
        coverage=await _coverage(db, branch_ids),
    )
