"""Aggregate (`region`/`national`) hybrid feed: worst-branch scope-items
interleaved with AI-derived insight pattern-items (Plan 10 Task 4).

As opposed to Task 3's leaf feed (concrete alert/forecast/work items on a
single branch or a technician's `mywork` set), this module rolls whole
branches up into `kind="scope"` items — drilling IN (`target_scope`) is the
only action, there's nothing to acknowledge at this altitude — and mixes in
`kind="pattern"` items straight from `InsightCard` (Task 8's AI-insights
screen model), the same cross-fleet cards `app.api.insights.list_insights`
serves, filtered to still-actionable ones (not dismissed, not yet converted
to a `WorkOrder`).

**Region scoping (binding):** neither item kind re-derives `region_filter`
here — both are filtered against the caller's ALREADY region-resolved
`branch_ids` (`app.situation.scope.resolve_branch_ids`'s output, the single
identical-404 chokepoint upstream of this module). Scope-items are simply
the worst of `branch_ids`. Pattern-items are `InsightCard.branch_id IS NULL`
(fleet-wide — always visible, at region AND national scope alike) OR
`InsightCard.branch_id IN branch_ids` (a branch-specific card, visible only
when its branch is in the caller's resolved scope) — this is the same
`or_(InsightCard.branch_id.is_(None), scope)` shape
`app.api.insights._scoped_insight`/`list_insights` use, just keyed off the
already-resolved id list instead of re-applying `region_filter(user)`
independently (the two are equivalent for `national`/`region` scope, since
`resolve_branch_ids` built `branch_ids` FROM `region_filter` in the first
place — reusing it here means a region scope can never drift out of sync
with what `resolve_branch_ids` decided was in-region).

**Deterministic interleave rule (binding, documented per Task 4 brief):**
three ordinal tiers, ascending urgency-to-attention-first:
  0. critical scope-items (red band) — ascending score (worse first).
  1. warning scope-items (orange band) merged with "high-value" pattern-
     items (`value_ils >= _HIGH_VALUE_ILS`), ranked together by one shared
     `urgency` float so the two item kinds interleave rather than block-
     concatenate: a warning branch's urgency is `100 - score` (a branch at
     70 -> 30, at 84 -> 16); a pattern-item's urgency is `value_ils / 1000`
     (thousands of shekels). Both are small positive numbers at this
     project's demo data scale, so ranking them on one axis is a reasonable,
     fully deterministic proxy for "which is more worth surfacing first" —
     not a claim that ₪ and score points are literally commensurable units.
  2. everything else — low/no-value pattern-items ("info last").
Every tier sorts DESCENDING by its ordering key (worst/highest first) with
a stable `id` string tiebreak, so two calls against unchanged data always
produce byte-identical ordering (no randomness, no dict-iteration-order
reliance).
"""

from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.situation_models import ActionRef, FeedItemOut
from app.models.fleet import Branch
from app.models.insight import INSIGHT_LABELS, InsightCard, InsightCategory
from app.models.user import Role, User
from app.scoring.health import branch_scores
from app.situation.feed_leaf import branch_top_issue
from app.situation.rollup import priority_branch_ids
from app.situation.scope import Scope

# Scope-items are branches "needing attention" only (band != green) — a
# fully-green fleet/region yields few or zero scope-items, per Task 4 brief.
_SCOPE_ITEM_LIMIT = 6

# Body preview length for a pattern-item's `context` line (mirrors how leaf
# feed items keep `context` a single glance-able line).
_BODY_TRIM = 96

# Tier-1 threshold: a pattern-item's `value_ils` at/above this counts as
# "high-₪" for the merged warning/pattern tier (see module docstring).
_HIGH_VALUE_ILS = 20_000

_BAND_SEVERITY: dict[str, str] = {"red": "critical", "orange": "warning", "green": "info"}

_TIER_CRITICAL = 0
_TIER_MERGED = 1
_TIER_INFO_LAST = 2


def _scope_item(branch: Branch, score: float, band: str, top_issue: str | None) -> FeedItemOut:
    return FeedItemOut(
        id=f"branch:{branch.id}",
        kind="scope",
        severity=_BAND_SEVERITY[band],
        title=branch.name,
        context=f"{top_issue or 'תקין'} · {branch.region.value}",
        narration=None,
        recommended_action=None,
        eta_label=None,
        value_ils=None,
        score=score,
        band=band,
        target_scope=f"branch:{branch.id}",
        evidence=None,
        primary_action=None,
    )


def _pattern_item(card: InsightCard) -> FeedItemOut:
    body = card.body.strip()
    trimmed = body if len(body) <= _BODY_TRIM else body[:_BODY_TRIM].rstrip() + "…"
    return FeedItemOut(
        id=f"insight:{card.id}",
        kind="pattern",
        severity="info",
        title=card.title,
        context=f"{trimmed} · {INSIGHT_LABELS[card.category]}",
        narration=None,
        recommended_action=None,
        eta_label=None,
        value_ils=card.value_ils,
        score=None,
        band=None,
        target_scope=None,
        evidence=None,
        primary_action=ActionRef(
            kind="convert_insight", label="המר לתוכנית עבודה", insight_id=card.id
        ),
        # A.4 review follow-up: energy-category cards deep-link to the ENERGY lens, not Insights.
        lens="energy" if card.category == InsightCategory.ENERGY else "insights",
    )


async def _scope_items(db: AsyncSession, branch_ids: list[int]) -> list[FeedItemOut]:
    if not branch_ids:
        return []
    branches_stmt = select(Branch).where(Branch.id.in_(branch_ids))
    branches = {b.id: b for b in (await db.execute(branches_stmt)).scalars().all()}
    scores = await branch_scores(db, branch_ids=branch_ids)

    worst_first = priority_branch_ids(scores, branches, limit=len(branch_ids))
    needing_attention = [bid for bid in worst_first if scores[bid].band != "green"][
        :_SCOPE_ITEM_LIMIT
    ]

    items = []
    for bid in needing_attention:
        top_issue = await branch_top_issue(db, bid)
        items.append(_scope_item(branches[bid], scores[bid].score, scores[bid].band, top_issue))
    return items


async def _pattern_items(db: AsyncSession, branch_ids: list[int]) -> list[FeedItemOut]:
    stmt = select(InsightCard).where(
        InsightCard.dismissed_at.is_(None),
        InsightCard.linked_work_order_id.is_(None),
        or_(InsightCard.branch_id.is_(None), InsightCard.branch_id.in_(branch_ids)),
    )
    cards = (await db.execute(stmt)).scalars().all()
    return [_pattern_item(card) for card in cards]


def _tier_key(item: FeedItemOut) -> tuple[int, float, str]:
    """`(tier, -urgency, id)` — ascending sort on this key yields the
    documented critical-first / merged-warning-and-high-₪ / info-last order,
    with a stable id tiebreak (see module docstring).
    """
    if item.kind == "scope":
        assert item.score is not None and item.band is not None
        if item.band == "red":
            return (_TIER_CRITICAL, -(100.0 - item.score), item.id)
        return (_TIER_MERGED, -(100.0 - item.score), item.id)

    # pattern item
    value = item.value_ils or 0
    urgency = value / 1000.0
    if value >= _HIGH_VALUE_ILS:
        return (_TIER_MERGED, -urgency, item.id)
    return (_TIER_INFO_LAST, -urgency, item.id)


async def build_aggregate_feed(
    db: AsyncSession, scope: Scope, branch_ids: list[int], user: User
) -> list[FeedItemOut]:
    """The hybrid feed for `region`/`national` scope (Task 4).

    `scope` itself isn't branched on here — `branch_ids` already carries the
    fully-resolved, region-filtered id set for either level (national vs.
    region only differ upstream, in `resolve_branch_ids`) — kept as a
    parameter for interface symmetry with the leaf feed builder and for any
    future scope-level-specific rendering.

    Executive read-only (Global Constraints): every item's `primary_action`
    is cleared regardless of scope level, same final sweep
    `build_leaf_feed` performs — scope-items already carry `primary_action
    =None` (drilling in is not a mutating action), so this only ever
    affects pattern-items in practice.
    """
    del scope  # see docstring: branch_ids already encodes the scope level

    items = await _scope_items(db, branch_ids)
    items += await _pattern_items(db, branch_ids)
    items.sort(key=_tier_key)

    if user.role == Role.EXECUTIVE:
        items = [item.model_copy(update={"primary_action": None}) for item in items]
    return items
