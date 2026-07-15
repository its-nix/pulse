"""`GET /api/situation` — the recursive situation view composition endpoint
(Plan 10 Task 6).

Pure read-only composition over Task 1-5's building blocks: parse the raw
`?scope=` grammar, resolve it to a region-scoped branch id set (the SINGLE
identical-404 chokepoint — every later lookup depends on this having already
gated out-of-scope/nonexistent targets), then fan out to the verdict
summarizer, the level-appropriate feed builder (leaf vs. aggregate), the
secondary rail, and the breadcrumb. No AuditLog, no mutation, no commit — the
endpoint never writes.

**Critical ordering (binding, Codex-reviewed elsewhere in this plan):**
`resolve_branch_ids` MUST run before every other lookup. `build_breadcrumb`
is independently self-guarded (its own `_scoped_branch`/`_scoped_equipment_
branch_id` calls 404 identically for out-of-scope targets), but this endpoint
does not rely on that redundancy — `resolve_branch_ids` is called first and
alone decides whether the request proceeds at all.
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.api.situation_models import ScopeLevel, ScopeOut, SituationOut
from app.core.db import get_db
from app.situation.feed_aggregate import build_aggregate_feed
from app.situation.feed_leaf import build_leaf_feed
from app.situation.rail import build_rail
from app.situation.scope import Scope, build_breadcrumb, parse_scope, resolve_branch_ids
from app.situation.snapshot import build_branch_tiles, build_snapshot
from app.situation.verdict import build_verdict

router = APIRouter(prefix="/api")

_LEAF_LEVELS = {ScopeLevel.BRANCH, ScopeLevel.EQUIPMENT, ScopeLevel.MYWORK}


def _resolved_scope_id(scope: Scope) -> str:
    """The canonical raw `?scope=` string for the resolved scope — echoed
    back in `ScopeOut.id` so the frontend always has the concrete scope it
    landed on, even when the request omitted `?scope=` and fell through to
    the caller's role default.
    """
    if scope.level is ScopeLevel.NATIONAL:
        return "national"
    if scope.level is ScopeLevel.REGION:
        return f"region:{scope.region}"
    if scope.level is ScopeLevel.BRANCH:
        return f"branch:{scope.branch_id}"
    if scope.level is ScopeLevel.EQUIPMENT:
        return f"equipment:{scope.equipment_id}"
    return "mywork"


@router.get("/situation", response_model=SituationOut)
async def get_situation(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    scope: str | None = None,
) -> SituationOut:
    s = parse_scope(scope, user)
    # The single identical-404 chokepoint — MUST run before any other
    # lookup below (breadcrumb/verdict/feed/rail all trust branch_ids).
    branch_ids = await resolve_branch_ids(db, s, user)

    if s.level in _LEAF_LEVELS:
        feed = await build_leaf_feed(db, s, branch_ids, user)
        snapshot = None
        branches = []
    else:
        feed = await build_aggregate_feed(db, s, branch_ids, user)
        snapshot = await build_snapshot(db, s, branch_ids, user)
        # Same scoped source (branch_ids) backs both the picker and the grid.
        branches = await build_branch_tiles(db, s, branch_ids)

    return SituationOut(
        scope=ScopeOut(level=s.level.value, id=_resolved_scope_id(s)),
        breadcrumb=await build_breadcrumb(db, s, user),
        verdict=await build_verdict(db, s, branch_ids, user),
        feed=feed,
        rail=await build_rail(db, s, branch_ids, user),
        snapshot=snapshot,
        branches=branches,
    )
