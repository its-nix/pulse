"""Secondary rail: structural children tiles + "מה מתבצע" work status (Plan
10 Task 5).

The rail is the situation view's second column: a structural breakdown of
the current scope (`children`, drill/filter targets) plus a live snapshot of
what work is in flight (`work`). Both are pure rollups over EXISTING data
(`branch_scores`, `WorkOrder`) — no new tables.

`work_status` is the one genuinely NEW query this task adds: no fleet-wide
work-order aggregate existed before Plan 10 (`app.api.workplan`'s `chips` is
per-branch-per-day only, per Global Constraints). It is intentionally dumb —
a single grouped count over an already-scoped `branch_ids` list — because
`branch_ids` is always produced upstream by `app.situation.scope
.resolve_branch_ids`, which already ANDs `region_filter(user)` onto every
level (including `national`). Re-deriving the region predicate here would be
redundant (and a second source of truth for "is this branch in scope" to
drift from the first); the caller-supplied `branch_ids` list IS the scope.
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.situation_models import ChildTileOut, RailOut, WorkStatusOut
from app.models.fleet import Branch, BranchSize, BuildingSystem, Region
from app.models.user import User
from app.models.workorder import WorkOrder, WorkOrderStatus
from app.scoring.health import band as score_band
from app.scoring.health import branch_scores, national_score
from app.situation.scope import Scope, ScopeLevel

# The 4 building systems, Hebrew verbatim — matches
# `frontend/src/overview/band.ts`'s `SYSTEM_LABEL` (do not re-derive
# elsewhere; this is the backend's copy of the same verbatim strings).
SYSTEM_LABEL_HE: dict[BuildingSystem, str] = {
    BuildingSystem.HVAC: "מיזוג אוויר",
    BuildingSystem.ELECTRICAL: "לוח חשמל ואיכות רשת",
    BuildingSystem.UPS: "UPS וחשמל חירום",
    BuildingSystem.ENVIRONMENT: "סביבה, מים ותאורה",
}

_CHILDREN_TITLE_SYSTEM = "פירוק לפי מערכת"
_CHILDREN_TITLE_BRANCH = "פירוק לפי סניף"
_CHILDREN_TITLE_REGION = "פירוק לפי אזור"
_CHILDREN_TITLE_MYWORK = "העבודות שלי"


def _open_issue_count(open_critical: int, open_warning: int) -> int | None:
    """A tile's open-issue badge count: open criticals + warnings, or `None`
    when zero so the frontend only badges tiles that actually carry an issue
    (a "0 issues" badge on every healthy tile would be pure noise)."""
    total = open_critical + open_warning
    return total or None


async def work_status(db: AsyncSession, branch_ids: list[int]) -> WorkStatusOut:
    """Fleet-wide (or any multi-branch) work-order status aggregate.

    `SELECT status, count(*) FROM work_orders WHERE branch_id IN (branch_ids)
    GROUP BY status`, mapped `PLANNED -> open`. `branch_ids` is assumed
    already region-scoped by the caller (`resolve_branch_ids`) — no extra
    `Branch`/`region_filter` join here, per module docstring. Empty
    `branch_ids` short-circuits to all zeros without a query (an empty
    `IN ()` would otherwise still round-trip to the DB for nothing).
    """
    if not branch_ids:
        return WorkStatusOut(open=0, in_progress=0, done=0, mode="aggregate")

    stmt = (
        select(WorkOrder.status, func.count())
        .where(WorkOrder.branch_id.in_(branch_ids))
        .group_by(WorkOrder.status)
    )
    rows = (await db.execute(stmt)).all()
    counts = {status: count for status, count in rows}
    return WorkStatusOut(
        open=counts.get(WorkOrderStatus.PLANNED, 0),
        in_progress=counts.get(WorkOrderStatus.IN_PROGRESS, 0),
        done=counts.get(WorkOrderStatus.DONE, 0),
        mode="aggregate",
    )


async def _branch_work_status(db: AsyncSession, branch_id: int) -> WorkStatusOut:
    """Per-branch work-order status count, `mode="branch"` (all of that
    branch's work orders, not day-windowed — the rail's "מה מתבצע" wants the
    branch's overall in-flight picture, unlike the work-plan module's
    per-day chips).
    """
    stmt = (
        select(WorkOrder.status, func.count())
        .where(WorkOrder.branch_id == branch_id)
        .group_by(WorkOrder.status)
    )
    rows = (await db.execute(stmt)).all()
    counts = {status: count for status, count in rows}
    return WorkStatusOut(
        open=counts.get(WorkOrderStatus.PLANNED, 0),
        in_progress=counts.get(WorkOrderStatus.IN_PROGRESS, 0),
        done=counts.get(WorkOrderStatus.DONE, 0),
        mode="branch",
    )


async def _branch_children(db: AsyncSession, branch_id: int) -> RailOut:
    scores = await branch_scores(db, [branch_id])
    bs = scores[branch_id]
    children = [
        ChildTileOut(
            label=SYSTEM_LABEL_HE[system],
            score=bs.systems[system.value].score,
            band=bs.systems[system.value].band,
            target_scope=f"branch:{branch_id}",
            count=_open_issue_count(
                bs.systems[system.value].open_critical,
                bs.systems[system.value].open_warning,
            ),
        )
        for system in BuildingSystem
    ]
    work = await _branch_work_status(db, branch_id)
    return RailOut(children_title=_CHILDREN_TITLE_SYSTEM, children=children, work=work)


async def _region_children(db: AsyncSession, branch_ids: list[int]) -> RailOut:
    branches = (
        (await db.execute(select(Branch).where(Branch.id.in_(branch_ids)).order_by(Branch.name)))
        .scalars()
        .all()
    )
    scores = await branch_scores(db, branch_ids)
    children = [
        ChildTileOut(
            label=b.name,
            score=scores[b.id].score,
            band=scores[b.id].band,
            target_scope=f"branch:{b.id}",
            count=_open_issue_count(
                sum(s.open_critical for s in scores[b.id].systems.values()),
                sum(s.open_warning for s in scores[b.id].systems.values()),
            ),
        )
        for b in branches
    ]
    work = await work_status(db, branch_ids)
    return RailOut(children_title=_CHILDREN_TITLE_BRANCH, children=children, work=work)


async def _national_children(db: AsyncSession, branch_ids: list[int]) -> RailOut:
    branches = (
        (await db.execute(select(Branch).where(Branch.id.in_(branch_ids)))).scalars().all()
    )
    scores = await branch_scores(db, branch_ids)
    sizes: dict[int, BranchSize] = {b.id: b.size for b in branches}

    by_region: dict[Region, list[Branch]] = {}
    for b in branches:
        by_region.setdefault(b.region, []).append(b)

    children = []
    for region in Region:
        region_branches = by_region.get(region)
        if not region_branches:
            continue
        region_ids = [b.id for b in region_branches]
        region_scores = {bid: scores[bid] for bid in region_ids}
        region_sizes = {bid: sizes[bid] for bid in region_ids}
        score = national_score(region_scores, region_sizes)
        children.append(
            ChildTileOut(
                label=region.value,
                score=score,
                band=score_band(score),
                target_scope=f"region:{region.value}",
                count=len(region_branches),
            )
        )

    work = await work_status(db, branch_ids)
    return RailOut(children_title=_CHILDREN_TITLE_REGION, children=children, work=work)


async def build_rail(
    db: AsyncSession, scope: Scope, branch_ids: list[int], user: User
) -> RailOut:
    """Assemble the rail for `scope` — children breakdown + work status.

    `branch:`/`equipment:` (equipment treated like its branch, per Global
    Constraints — the caller already resolved `branch_ids` to the single
    owning branch) -> 4 system tiles. `region:` -> its branches. `national:`
    -> the regions present in `branch_ids`. `mywork:` -> no structural
    children (just the technician's aggregate work status).
    """
    if scope.level in (ScopeLevel.BRANCH, ScopeLevel.EQUIPMENT):
        branch_id = branch_ids[0] if branch_ids else scope.branch_id
        if branch_id is None:
            return RailOut(
                children_title=_CHILDREN_TITLE_SYSTEM,
                children=[],
                work=WorkStatusOut(open=0, in_progress=0, done=0, mode="branch"),
            )
        return await _branch_children(db, branch_id)

    if scope.level is ScopeLevel.REGION:
        return await _region_children(db, branch_ids)

    if scope.level is ScopeLevel.NATIONAL:
        return await _national_children(db, branch_ids)

    # ScopeLevel.MYWORK
    work = await work_status(db, branch_ids)
    return RailOut(children_title=_CHILDREN_TITLE_MYWORK, children=[], work=work)
