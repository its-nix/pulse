"""National overview aggregate API (Plan 3 Task 3, PRD §3.3; Plan 5 Task 4 alert feed;
Plan 6 Task 4 realized-savings KPI).
"""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.api.rbac import region_filter
from app.core.db import get_db
from app.models.alert import Alert, AlertStatus
from app.models.fleet import Branch, Region
from app.scoring.health import band, branch_scores, national_score
from app.scoring.savings import monthly_savings

router = APIRouter(prefix="/api")

# Latest N open alerts shown on the overview's alert feed (Task 4 brief).
_RECENT_ALERTS_LIMIT = 4

# Display order for regions (PRD §3.3); only regions visible to the caller are emitted.
_REGION_ORDER = [Region.NORTH, Region.CENTER, Region.SOUTH, Region.JERUSALEM]


class KPIsOut(BaseModel):
    national_score: float
    national_band: str
    open_critical: int
    open_warning: int
    gateways_online: int
    gateways_total: int
    realized_savings_ils: int


class RegionBranchOut(BaseModel):
    id: int
    name: str
    size: str
    score: float
    band: str
    gateway_online: bool


class RegionOut(BaseModel):
    region: str
    branches: list[RegionBranchOut]


class PriorityBranchOut(BaseModel):
    id: int
    name: str
    region: str
    size: str
    score: float
    band: str


class RecentAlertOut(BaseModel):
    id: int
    branch_name: str
    title: str
    severity: str
    opened_at: datetime


class OverviewOut(BaseModel):
    kpis: KPIsOut
    regions: list[RegionOut]
    priority_branches: list[PriorityBranchOut]
    recent_alerts: list[RecentAlertOut]


@router.get("/overview", response_model=OverviewOut)
async def get_overview(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> OverviewOut:
    branch_stmt = select(Branch)
    scope = region_filter(user)
    if scope is not None:
        branch_stmt = branch_stmt.where(Branch.region == scope)
    branches = (await db.execute(branch_stmt)).scalars().all()

    branch_ids = [b.id for b in branches]
    scores = await branch_scores(db, branch_ids=branch_ids)
    sizes = {b.id: b.size for b in branches}
    nat_score = national_score(scores, sizes)

    # Sum per-branch, per-system counters already computed by branch_scores;
    # avoids a second findings query over the scoped set.
    open_critical = 0
    open_warning = 0
    for branch_score in scores.values():
        for system_score in branch_score.systems.values():
            open_critical += system_score.open_critical
            open_warning += system_score.open_warning

    gateways_online = sum(1 for b in branches if b.gateway_online)
    gateways_total = len(branches)

    # Month-to-date, scoped to the same `branch_ids` list every other KPI
    # above already computed from `region_filter` (national/executive get
    # every branch's id here, not a `None` shortcut -- functionally
    # equivalent to `monthly_savings`'s `branch_ids=None` "unrestricted"
    # case at this fleet's scale, just expressed as an explicit `IN (...)`).
    realized_savings_ils = await monthly_savings(
        db, branch_ids=branch_ids, now=datetime.now(UTC)
    )

    kpis = KPIsOut(
        national_score=nat_score,
        national_band=band(nat_score),
        open_critical=open_critical,
        open_warning=open_warning,
        gateways_online=gateways_online,
        gateways_total=gateways_total,
        realized_savings_ils=realized_savings_ils,
    )

    by_region: dict[Region, list[Branch]] = {}
    for b in branches:
        by_region.setdefault(b.region, []).append(b)

    regions = [
        RegionOut(
            region=region.value,
            branches=[
                RegionBranchOut(
                    id=b.id,
                    name=b.name,
                    size=b.size.value,
                    score=scores[b.id].score,
                    band=scores[b.id].band,
                    gateway_online=b.gateway_online,
                )
                for b in sorted(by_region[region], key=lambda b: b.name)
            ],
        )
        for region in _REGION_ORDER
        if region in by_region
    ]

    branch_by_id = {b.id: b for b in branches}
    priority_ids = sorted(
        branch_ids, key=lambda bid: (scores[bid].score, branch_by_id[bid].name)
    )[:4]
    priority_branches = [
        PriorityBranchOut(
            id=bid,
            name=branch_by_id[bid].name,
            region=branch_by_id[bid].region.value,
            size=branch_by_id[bid].size.value,
            score=scores[bid].score,
            band=scores[bid].band,
        )
        for bid in priority_ids
    ]

    recent_stmt = (
        select(Alert, Branch.name)
        .join(Branch, Alert.branch_id == Branch.id)
        .where(Alert.status == AlertStatus.OPEN)
    )
    if scope is not None:
        recent_stmt = recent_stmt.where(Branch.region == scope)
    recent_stmt = recent_stmt.order_by(Alert.opened_at.desc()).limit(_RECENT_ALERTS_LIMIT)
    recent_rows = (await db.execute(recent_stmt)).all()
    recent_alerts = [
        RecentAlertOut(
            id=alert.id,
            branch_name=branch_name,
            title=alert.title,
            severity=alert.severity.value,
            opened_at=alert.opened_at,
        )
        for alert, branch_name in recent_rows
    ]

    return OverviewOut(
        kpis=kpis,
        regions=regions,
        priority_branches=priority_branches,
        recent_alerts=recent_alerts,
    )
