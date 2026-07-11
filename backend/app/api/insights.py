"""AI Insights screen API (PRD §7, Plan 8 Task 2): scoped card list +
weekly-summary, convert-to-action, dismiss, and the SLA-compliance chart
feed.

Scope-guard conventions mirror `app.api.alerts`/`app.api.workplan`: a single
query with a region predicate, identical 404 for a missing id and an
out-of-scope one. `InsightCard.branch_id` nullable means "fleet-wide" (see
`app.models.insight` docstring) — every scoped query here treats
`branch_id IS NULL` as always-visible (any region), in addition to whatever
the caller's own region contributes.

**Convert-to-action (RISKY: mutates by creating a WorkOrder) REUSES Plan 6's
work-order creation path verbatim** rather than reimplementing it: the same
`_pick_assignee` (deterministic first-match-by-id over discipline+region),
`_next_full_hour_window`/`_AI_DURATION_MIN` (next-full-hour, +2h, demo
default — insight-driven conversions carry no explicit day/window from the
caller, same as a service call), `_scoped_branch` (region scope-guard for the
target branch), and `_work_order_out`/`WorkOrderOut` (response shape) all
come straight from `app.api.workplan`. Only `WorkOrder.type` differs by
`mode`: `"planned"` -> `WorkOrderType.PREVENTIVE`, `"service_call"` ->
`WorkOrderType.AI` (mirrors `create_service_call`'s own type, since an
insight-driven "open a service call" action is conceptually the same
AI-triggered urgent visit, just triggered by a derived insight instead of an
alert — `alert_id` stays `None` either way, there is no alert here).

**Branch resolution (binding, per brief):** `target_branch_id =
card.branch_id if card.branch_id is not None else body.branch_id` — a
branch-specific card's own branch always wins (a body `branch_id` supplied
alongside one is silently ignored, not validated for a match: the card's
branch is authoritative). A fleet-wide card (`branch_id IS NULL`) requires
`body.branch_id`; omitting it on a fleet-wide card is a 422
(`branch_id_required`), never a 500/`None`-dereference. The resolved branch
is then scope-guarded via `_scoped_branch` exactly like `POST
/api/work-orders` — a regional caller naming a branch outside their region
gets the identical 404 (not a 422), independent of whether the *insight*
itself was fleet-wide or a match.

**Discipline derivation (binding, per brief, documented per category):**
`body.discipline`, if supplied, always wins (explicit override). Otherwise:
  - `fleet_trend` -> mapped from `figures["parameter"]` via
    `_TREND_PARAM_TO_DISCIPLINE` (the same three parameters
    `app.insights.generate._TREND_PARAM_LABELS` ever produces).
  - `bulk_procurement` -> `figures["discipline"]` directly (the card already
    carries one — it's the very key the branches were grouped by).
  - `energy` -> always `Discipline.HVAC` (the card's only trigger is an open
    `off_hours_hvac` finding — see `app.insights.generate._gen_energy`).
  - `contractor_management` / `budget_forecast` -> no reliable single
    discipline exists in `figures` (an assignee's SLA gap isn't tied to one
    discipline; a budget projection sums findings across parameters), so
    these categories REQUIRE `body.discipline` — 422 (`discipline_required`)
    if omitted.

**Bidirectional link (binding, per brief) — design note:** `InsightCard.
linked_work_order_id` is the insight -> work-order direction. The reverse
(work-order -> insight) direction does NOT need a mirrored column on
`WorkOrder`: `WorkOrder` has no free-form `details` JSONB column to begin
with (only `execution_notes`, a user-facing text field — adding a JSONB
column would be a `workorder.py` schema change outside this task's stated
scope, and squeezing the link into `execution_notes` would corrupt a
user-facing field), and the reverse lookup is already a single indexed query
away: `SELECT * FROM insight_cards WHERE linked_work_order_id = :wo_id`. One
FK column, two navigable directions — adding a second column would just
duplicate the same fact and risk the two going out of sync. This is a
deliberate, documented deviation from `app.models.insight`'s own docstring
speculation ("the WorkOrder side of that link lives in that order's own
`details`") — that line predates this task's actual endpoint design.

**`linked_branch_id` (Task 6 fold-in from the Task 4 frontend review):** the
frontend's fleet-wide-card work-plan link only resolved within the
converting session (`task-4-report.md` "Fleet-wide-card work-plan link"),
because `GET /api/insights` never surfaced the converted order's branch — a
reload or a different viewer lost the link entirely for a `branch_id IS
NULL` card. Fixed additively (no migration, no new column): every card
output now carries `linked_branch_id`, resolved via a LEFT JOIN from
`InsightCard.linked_work_order_id` to `WorkOrder.id` (`_scoped_insight` for
the single-card paths, an identical join inline in `list_insights` for the
list — one query, no N+1). `null` until converted; the target branch id
(same value the `convert` response's `work_order.branch_id` already carried
in-session) once it is.

**SLA grouping decision (binding, per brief — reconciled with Task 1's
`contractor_management` card):** grouped by contractor (`assignee_id`) only,
NOT region. PRD §7 ("לפי קבלן/אזור") allows either, but Task 1 already
committed to per-assignee grouping for the *identical* on-time-% metric (see
`app.insights.generate._gen_contractor_management`'s docstring: most
contractors in `SEED_ASSIGNEES` are national, so per-assignee is the
grouping that actually reflects who owns a compliance gap — a region
grouping would blur several national contractors together). This endpoint
reuses that module's own `_window_deadline_il`/`_SLA_TARGET_PCT` (imported,
not re-derived) so the "on time"/target definitions are LITERALLY the same
code as the card generator's — the SLA chart's bars and the
`contractor_management` card's `value_label` can never silently drift apart.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.api.rbac import region_filter, require_roles
from app.api.workplan import (
    _AI_DURATION_MIN,
    WorkOrderOut,
    _next_full_hour_window,
    _pick_assignee,
    _scoped_branch,
    _work_order_out,
)
from app.core.db import get_db
from app.insights.generate import _SLA_TARGET_PCT, _window_deadline_il
from app.models.audit import AuditLog
from app.models.fleet import Branch
from app.models.insight import INSIGHT_ICONS, INSIGHT_LABELS, InsightCard, InsightCategory
from app.models.user import Role, User
from app.models.workorder import Assignee, Discipline, WorkOrder, WorkOrderStatus, WorkOrderType

router = APIRouter(prefix="/api")

IL_TZ = ZoneInfo("Asia/Jerusalem")

_CONVERT_ROLES = (Role.NATIONAL_MANAGER, Role.REGIONAL_MANAGER)
_DISMISS_ROLES = (Role.NATIONAL_MANAGER, Role.REGIONAL_MANAGER)

# fleet_trend discipline derivation: the only three parameters
# app.insights.generate._TREND_PARAM_LABELS (and thus a fleet_trend card's
# figures["parameter"]) ever contains.
_TREND_PARAM_TO_DISCIPLINE: dict[str, Discipline] = {
    "vibration_rms": Discipline.HVAC,
    "ups_impedance": Discipline.UPS,
    "panel_temp": Discipline.ELECTRICAL,
}


# --- response/request models -----------------------------------------------


class InsightCardOut(BaseModel):
    id: int
    category: str
    category_label_he: str
    icon: str
    title: str
    body: str
    value_ils: int | None
    value_label: str | None
    figures: dict[str, Any]
    branch_id: int | None
    branch_name: str | None
    linked_work_order_id: int | None
    linked_branch_id: int | None
    generated_at: datetime


class WeeklySummaryOut(BaseModel):
    actionable_count: int
    total_potential_ils: int


class InsightsListOut(BaseModel):
    weekly_summary: WeeklySummaryOut
    cards: list[InsightCardOut]


class InsightConvertIn(BaseModel):
    mode: Literal["planned", "service_call"]
    branch_id: int | None = None
    discipline: Discipline | None = None


class InsightConvertOut(BaseModel):
    insight: InsightCardOut
    work_order: WorkOrderOut


class SlaGroupOut(BaseModel):
    key: int
    label: str
    on_time: int
    total: int
    pct: float
    meets_target: bool


# --- shared helpers -----------------------------------------------------


def _card_out(
    card: InsightCard, branch_name: str | None, linked_branch_id: int | None
) -> InsightCardOut:
    return InsightCardOut(
        id=card.id,
        category=card.category.value,
        category_label_he=INSIGHT_LABELS[card.category],
        icon=INSIGHT_ICONS[card.category],
        title=card.title,
        body=card.body,
        value_ils=card.value_ils,
        value_label=card.value_label,
        figures=card.figures,
        branch_id=card.branch_id,
        branch_name=branch_name,
        linked_work_order_id=card.linked_work_order_id,
        linked_branch_id=linked_branch_id,
        generated_at=card.generated_at,
    )


async def _scoped_insight(
    db: AsyncSession, insight_id: int, user: User, *, for_update: bool = False
) -> tuple[InsightCard, str | None, int | None]:
    """Fetch (InsightCard, branch_name, linked_branch_id) scoped to the
    caller's region.

    A fleet-wide card (`branch_id IS NULL`) is always visible. Otherwise
    identical 404 for a missing id and an out-of-region one — same
    convention every scoped fetch in this codebase uses.

    `linked_branch_id` (fold-in from the Task 4 review) is the branch the
    card's linked `WorkOrder` landed in (`NULL` when `linked_work_order_id`
    is `NULL`, or for the rare id that somehow points at a deleted order) —
    populated via a second LEFT JOIN to `WorkOrder` so a fleet-wide card's
    work-plan link survives reload/cross-session instead of only resolving
    from the in-session `convert` response body. See `InsightCardOut`'s
    field and `list_insights`' identical join.

    `for_update=True` (used by `convert_insight`, the one caller that
    mutates via a subsequent insert) locks the `InsightCard` row
    (`SELECT ... FOR UPDATE OF insight_cards`) for the rest of the calling
    transaction, closing the TOCTOU window a plain read-then-write would
    otherwise leave between this check and the caller's commit (see
    `.superpowers/sdd/task-2-rereview.md`, HIGH finding: two concurrent
    converts of the same card could otherwise both pass the
    `linked_work_order_id is None` check and each create their own
    `WorkOrder`). `of=InsightCard` scopes the lock to the required side of
    the outer joins — Postgres rejects `FOR UPDATE` on the nullable side of
    a `LEFT JOIN` (here, `Branch` and `WorkOrder`), and we don't want to
    lock those rows anyway. `dismiss_insight` doesn't create anything, so
    its call stays unlocked (a lost-update race there just means
    idempotent-flag writes race harmlessly, not a duplicate side effect).
    """
    stmt = (
        select(InsightCard, Branch.name, WorkOrder.branch_id)
        .outerjoin(Branch, InsightCard.branch_id == Branch.id)
        .outerjoin(WorkOrder, InsightCard.linked_work_order_id == WorkOrder.id)
        .where(InsightCard.id == insight_id)
    )
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(or_(InsightCard.branch_id.is_(None), Branch.region == scope))
    if for_update:
        stmt = stmt.with_for_update(of=InsightCard)
    row = (await db.execute(stmt)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="not_found")
    return row[0], row[1], row[2]


def _derive_discipline(card: InsightCard) -> Discipline | None:
    """See module docstring "Discipline derivation" for the per-category rule."""
    if card.category == InsightCategory.FLEET_TREND:
        parameter = card.figures.get("parameter")
        if not isinstance(parameter, str):
            return None
        return _TREND_PARAM_TO_DISCIPLINE.get(parameter)
    if card.category == InsightCategory.BULK_PROCUREMENT:
        discipline_value = card.figures.get("discipline")
        if not discipline_value:
            return None
        try:
            return Discipline(discipline_value)
        except ValueError:
            return None
    if card.category == InsightCategory.ENERGY:
        return Discipline.HVAC
    return None  # contractor_management / budget_forecast: require body.discipline


# --- GET /api/insights -------------------------------------------------


@router.get("/insights", response_model=InsightsListOut)
async def list_insights(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> InsightsListOut:
    """Scoped card list + live weekly-summary (PRD §7).

    **Scope:** `branch_id IS NULL` (fleet-wide) OR `branch_id` in the
    caller's region; dismissed cards excluded; newest first
    (`generated_at desc`).

    **"Actionable" (documented, binding):** a card that is neither dismissed
    (already excluded by the base query) nor yet converted
    (`linked_work_order_id IS NULL`) — i.e. still something the viewer could
    act on. `total_potential_ils` sums `value_ils` over exactly that set
    (a `value_ils IS NULL` card, e.g. `contractor_management`'s
    percentage-only cards, contributes 0, not an error). Computed live on
    every request, never stored — `app.insights.generate.regenerate` never
    touches an already-converted/dismissed card, so this is always a cheap
    in-memory fold over the same rows already fetched for `cards`.

    **`linked_branch_id`** (fold-in from the Task 4 frontend review): a
    single LEFT JOIN to `WorkOrder` on `InsightCard.linked_work_order_id`
    resolves the converted order's branch for every card in one query (no
    N+1) — see `_scoped_insight`'s docstring for why this join exists.
    """
    stmt = (
        select(InsightCard, Branch.name, WorkOrder.branch_id)
        .outerjoin(Branch, InsightCard.branch_id == Branch.id)
        .outerjoin(WorkOrder, InsightCard.linked_work_order_id == WorkOrder.id)
        .where(InsightCard.dismissed_at.is_(None))
    )
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(or_(InsightCard.branch_id.is_(None), Branch.region == scope))
    stmt = stmt.order_by(InsightCard.generated_at.desc())
    rows = (await db.execute(stmt)).all()

    cards = [
        _card_out(card, branch_name, linked_branch_id)
        for card, branch_name, linked_branch_id in rows
    ]
    actionable = [c for c in cards if c.linked_work_order_id is None]
    weekly_summary = WeeklySummaryOut(
        actionable_count=len(actionable),
        total_potential_ils=sum(c.value_ils or 0 for c in actionable),
    )
    return InsightsListOut(weekly_summary=weekly_summary, cards=cards)


# --- POST /api/insights/{id}/convert ------------------------------------


@router.post(
    "/insights/{insight_id}/convert",
    response_model=InsightConvertOut,
    dependencies=[require_roles(*_CONVERT_ROLES)],
)
async def convert_insight(
    insight_id: int,
    body: InsightConvertIn,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> InsightConvertOut:
    # Locked read (see `_scoped_insight`'s docstring): a concurrent second
    # `convert` on the same insight blocks here until this transaction
    # commits or rolls back, then re-reads `linked_work_order_id` under its
    # own lock and finds it already set -> 409, same detail as the
    # unlocked pre-check below. No second `WorkOrder` is ever created for
    # the same card.
    card, card_branch_name, _prior_linked_branch_id = await _scoped_insight(
        db, insight_id, user, for_update=True
    )

    if card.linked_work_order_id is not None:
        raise HTTPException(status_code=409, detail="already_converted")

    target_branch_id = card.branch_id if card.branch_id is not None else body.branch_id
    if target_branch_id is None:
        raise HTTPException(status_code=422, detail="branch_id_required")

    # Region scope-guard for the TARGET branch (identical 404 pattern,
    # mirrors POST /api/work-orders) — independent of whether the insight
    # itself was fleet-wide or already branch-scoped.
    branch = await _scoped_branch(db, target_branch_id, user)

    discipline = body.discipline or _derive_discipline(card)
    if discipline is None:
        raise HTTPException(status_code=422, detail="discipline_required")

    assignee = await _pick_assignee(db, discipline, branch.region.value)
    if assignee is None:
        raise HTTPException(status_code=409, detail="no_assignee_available")

    now_il = datetime.now(UTC).astimezone(IL_TZ)
    window_start, window_end = _next_full_hour_window(now_il)
    wo_type = WorkOrderType.AI if body.mode == "service_call" else WorkOrderType.PREVENTIVE

    work_order = WorkOrder(
        branch_id=branch.id,
        day=now_il.date(),
        discipline=discipline,
        type=wo_type,
        status=WorkOrderStatus.PLANNED,
        window_start=window_start,
        window_end=window_end,
        duration_est_min=_AI_DURATION_MIN,
        assignee_id=assignee.id,
        supervisor=None,
        alert_id=None,
        created_by=user.id,
    )
    db.add(work_order)
    await db.flush()

    card.linked_work_order_id = work_order.id

    db.add(
        AuditLog(
            actor=user.username,
            action="insight_converted",
            entity="insight",
            details={
                "insight_id": card.id,
                "work_order_id": work_order.id,
                "mode": body.mode,
                "discipline": discipline.value,
                "branch_id": branch.id,
            },
        )
    )
    await db.commit()

    return InsightConvertOut(
        # `branch.id` here is the freshly-created order's own branch — no
        # need to re-derive it from a join, we already scoped/created it
        # above (see `_scoped_insight`'s docstring for why the GET-list path
        # needs the join instead).
        insight=_card_out(card, card_branch_name, branch.id),
        work_order=_work_order_out(work_order, assignee.name),
    )


# --- POST /api/insights/{id}/dismiss ------------------------------------


@router.post(
    "/insights/{insight_id}/dismiss",
    response_model=InsightCardOut,
    dependencies=[require_roles(*_DISMISS_ROLES)],
)
async def dismiss_insight(
    insight_id: int,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> InsightCardOut:
    """Idempotent (documented, binding, per brief): dismissing an
    already-dismissed card is a 200 no-op (no second audit row, `dismissed_at`
    unchanged), not a 409 — mirrors `app.api.alerts.ack_alert`'s own
    idempotent-200 convention for a repeat click of a one-way flag, rather
    than `create_service_call`'s 409 (which guards a mutually-exclusive
    state transition, not a simple repeatable flag).
    """
    card, branch_name, linked_branch_id = await _scoped_insight(db, insight_id, user)
    if card.dismissed_at is None:
        card.dismissed_at = datetime.now(UTC)
        db.add(
            AuditLog(
                actor=user.username,
                action="insight_dismissed",
                entity="insight",
                details={"insight_id": card.id},
            )
        )
    await db.commit()
    return _card_out(card, branch_name, linked_branch_id)


# --- GET /api/insights/sla -----------------------------------------------


@router.get("/insights/sla", response_model=list[SlaGroupOut])
async def insights_sla(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[SlaGroupOut]:
    """Per-contractor on-time-completion % feeding the SLA chart (PRD §7).

    See module docstring "SLA grouping decision" for why this groups by
    `assignee_id` (not region) and reuses
    `app.insights.generate`'s own on-time predicate/target constant
    verbatim. Unlike that module's `_gen_contractor_management` (which only
    emits assignees BELOW target, for the card), this returns every assignee
    with at least one done+overdue order — the chart needs the full bar set,
    both above and below the 90% line. Region-scoped like every other GET
    here: a regional caller's numbers are computed only over work orders in
    their own region (so a regional user's bars can legitimately differ from
    the national view of the same assignee). Empty fleet -> `[]`, never 500.
    """
    now_il = datetime.now(UTC).astimezone(IL_TZ)
    scope = region_filter(user)

    done_stmt = (
        select(WorkOrder.assignee_id, WorkOrder.day, WorkOrder.window_end, WorkOrder.closed_at)
        .join(Branch, WorkOrder.branch_id == Branch.id)
        .where(WorkOrder.status == WorkOrderStatus.DONE)
    )
    open_stmt = (
        select(WorkOrder.assignee_id, WorkOrder.day, WorkOrder.window_end)
        .join(Branch, WorkOrder.branch_id == Branch.id)
        .where(WorkOrder.status != WorkOrderStatus.DONE)
    )
    if scope is not None:
        done_stmt = done_stmt.where(Branch.region == scope)
        open_stmt = open_stmt.where(Branch.region == scope)

    done_by_assignee: dict[int, int] = {}
    on_time_by_assignee: dict[int, int] = {}
    for assignee_id, day, window_end, closed_at in (await db.execute(done_stmt)).all():
        done_by_assignee[assignee_id] = done_by_assignee.get(assignee_id, 0) + 1
        if closed_at is not None and closed_at.astimezone(IL_TZ) <= _window_deadline_il(
            day, window_end
        ):
            on_time_by_assignee[assignee_id] = on_time_by_assignee.get(assignee_id, 0) + 1

    overdue_by_assignee: dict[int, int] = {}
    for assignee_id, day, window_end in (await db.execute(open_stmt)).all():
        if _window_deadline_il(day, window_end) < now_il:
            overdue_by_assignee[assignee_id] = overdue_by_assignee.get(assignee_id, 0) + 1

    assignee_ids = set(done_by_assignee) | set(overdue_by_assignee)
    if not assignee_ids:
        return []

    assignees = (
        await db.execute(select(Assignee).where(Assignee.id.in_(assignee_ids)))
    ).scalars().all()
    name_by_id = {a.id: a.name for a in assignees}

    groups: list[SlaGroupOut] = []
    for assignee_id in sorted(assignee_ids):
        on_time = on_time_by_assignee.get(assignee_id, 0)
        done = done_by_assignee.get(assignee_id, 0)
        overdue = overdue_by_assignee.get(assignee_id, 0)
        total = done + overdue
        if total == 0:
            continue
        pct = round(on_time / total * 100, 1)
        groups.append(
            SlaGroupOut(
                key=assignee_id,
                label=name_by_id.get(assignee_id, f"קבלן #{assignee_id}"),
                on_time=on_time,
                total=total,
                pct=pct,
                meets_target=pct >= _SLA_TARGET_PCT,
            )
        )
    return groups
