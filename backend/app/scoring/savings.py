"""Realized-savings counter (Plan 6 Task 4, spec §4.3): a transparent,
additive avoided-cost model over closed AI-originated work orders.

**Model.** Each closed `type=ai` `WorkOrder` (an alert-triggered service call
that reached `status=done`) contributes a fixed avoided-cost estimate, keyed
by its linked alert's severity, summed across three incident classes:

  * `maintenance` — the cost difference between reacting to a failure
    (emergency contractor call-out, after-hours rate) versus a planned
    daytime visit the AI-driven early warning made possible.
  * `energy` — avoided overconsumption from equipment running in a degraded
    state (e.g. a failing compressor drawing more current, an unbalanced
    phase load) for the period until the alert would otherwise have been
    noticed and fixed.
  * `prevented_damage` — avoided consequential/cascading failure: a seized
    bearing that would have destroyed a compressor, a UPS fleet casualty
    from an undetected battery fault, water damage from an undetected leak.

These are demo-scale, defensible round numbers (not a market study) — the
point of the additive model per spec §4.3 is that the number is *explained*
by naming its components, not that it is empirically calibrated. Only
`critical`/`warning` alerts realistically generate AI work orders (the
service-call flow, `app.api.workplan.create_service_call`, is available for
any open alert regardless of severity, so `info` is handled for completeness
and defensiveness, not because it's expected to occur) — its avoided-cost is
zero across all three classes: an `info` finding is informational, there is
nothing yet to avoid.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alert import Alert, AlertSeverity
from app.models.workorder import WorkOrder, WorkOrderStatus, WorkOrderType

IL_TZ = ZoneInfo("Asia/Jerusalem")

SAVINGS_ILS: dict[str, dict[str, int]] = {
    "critical": {
        "maintenance": 3500,  # avoided emergency contractor call-out vs. a planned daytime visit
        "energy": 800,  # avoided a month of degraded-equipment overconsumption
        "prevented_damage": 12000,  # avoided consequential failure (bearing seizure, UPS fleet
        # damage, water damage)
    },
    "warning": {
        "maintenance": 1200,  # avoided a reactive repair visit vs. a proactive scheduled one
        "energy": 300,  # avoided a partial-month efficiency loss before the trend would surface
        "prevented_damage": 2500,  # avoided escalation from a warning-grade deviation to a
        # critical, damage-causing one
    },
    "info": {
        "maintenance": 0,  # informational only, nothing yet to avoid
        "energy": 0,
        "prevented_damage": 0,
    },
}


def order_savings(severity: AlertSeverity | str) -> int:
    """The avoided-cost estimate (ILS) for one closed AI work order of this
    alert severity — the sum of every incident-class constant for that
    severity (spec §4.3: "documented avoided-cost estimate by incident
    class").
    """
    key = severity.value if isinstance(severity, AlertSeverity) else severity
    return sum(SAVINGS_ILS.get(key, {}).values())


def _month_bounds_il(now: datetime) -> tuple[datetime, datetime]:
    """[month_start, month_end) for `now`'s Israel calendar month, as
    tz-aware Israel-zoned instants.

    **Timezone choice (documented):** the calendar month boundary is
    Israel-local, not UTC — a work order closed at 00:30 Israel time on the
    1st (21:30 UTC the previous day, during Israel Daylight Time) belongs to
    the new month's count, not the old one. `WorkOrder.closed_at` is stored
    tz-aware (see `app.api.workplan.update_work_order`, always written as
    `datetime.now(UTC)`); comparing it against these Israel-zoned bounds is
    an ordinary tz-aware instant comparison — no conversion of the stored
    column itself is needed, only of the boundaries computed here.
    """
    now_il = now.astimezone(IL_TZ)
    month_start = datetime(now_il.year, now_il.month, 1, tzinfo=IL_TZ)
    if now_il.month == 12:
        month_end = datetime(now_il.year + 1, 1, 1, tzinfo=IL_TZ)
    else:
        month_end = datetime(now_il.year, now_il.month + 1, 1, tzinfo=IL_TZ)
    return month_start, month_end


async def monthly_savings_breakdown(
    db: AsyncSession, *, branch_ids: list[int] | None, now: datetime
) -> dict[str, int]:
    """`monthly_savings` split into its three incident classes.

    Same query, same scope, same month bounds — the only difference is that
    each severity contributes its per-class constants separately instead of
    being summed to one number. `sum(monthly_savings_breakdown(...).values())`
    equals `monthly_savings(...)` by construction, and a test asserts it.

    Added per the ICP review 2026-09-08. The model's own docstring above
    already says the point of the additive model is that the number is
    *explained* by naming its components; until now nothing exposed the
    components, so the explanation existed only in this file. The economic
    buyer's first question is how the figure was computed, and a number whose
    method is one hop away is a different object from one that arrives bare.
    """
    month_start, month_end = _month_bounds_il(now)

    stmt = (
        select(Alert.severity)
        .select_from(WorkOrder)
        .join(Alert, WorkOrder.alert_id == Alert.id)
        .where(
            WorkOrder.type == WorkOrderType.AI,
            WorkOrder.status == WorkOrderStatus.DONE,
            WorkOrder.closed_at.is_not(None),
            WorkOrder.closed_at >= month_start,
            WorkOrder.closed_at < month_end,
        )
    )
    if branch_ids is not None:
        stmt = stmt.where(WorkOrder.branch_id.in_(branch_ids))

    severities = (await db.execute(stmt)).scalars().all()

    totals = {"maintenance": 0, "energy": 0, "prevented_damage": 0}
    for sev in severities:
        key = sev.value if isinstance(sev, AlertSeverity) else sev
        for cls, amount in SAVINGS_ILS.get(key, {}).items():
            totals[cls] = totals.get(cls, 0) + amount
    return totals


async def monthly_savings(
    db: AsyncSession, *, branch_ids: list[int] | None, now: datetime
) -> int:
    """Month-to-date realized savings (ILS) over closed AI work orders,
    scoped like every other overview KPI (`app.api.rbac.region_filter`'s
    caller passes the scoped branch id set; `None` = unrestricted/national).

    Computed on read every call — no new table, no scheduler job (documented
    demo-scale choice, per brief): one query sums `type=ai, status=done`
    work orders closed within `now`'s Israel calendar month, joined to
    their `Alert` for severity, and sums each row's `order_savings`.

    **Scope (documented, binding — Plan 9 F3):** the `Alert` join is an
    INNER join, so this counts ONLY ALERT-originated AI work orders
    (`alert_id IS NOT NULL`, created by `app.api.workplan.create_service_call`
    from an open alert). It is no longer true that "an ai WorkOrder always
    carries a non-null alert_id" — `app.api.insights.convert_insight`'s
    `mode="service_call"` path also creates `type=AI, alert_id=None` work
    orders from a converted `InsightCard`. Those insight-originated orders
    are deliberately EXCLUDED here (the inner join silently drops them, by
    design, not by accident): they're a separate value stream, already
    valued once via `InsightCard.value_ils` on the insights screen (PRD §7)
    — folding them into this alert-driven maintenance-savings KPI too would
    double-narrate the same value under two different screens. An
    insight-converted order can therefore never inflate `monthly_savings`;
    it simply isn't this KPI's concern. See `test_savings.py`'s
    `test_insight_converted_ai_work_order_excluded_from_monthly_savings`.
    """
    month_start, month_end = _month_bounds_il(now)

    stmt = (
        select(Alert.severity)
        .select_from(WorkOrder)
        .join(Alert, WorkOrder.alert_id == Alert.id)
        .where(
            WorkOrder.type == WorkOrderType.AI,
            WorkOrder.status == WorkOrderStatus.DONE,
            WorkOrder.closed_at.is_not(None),
            WorkOrder.closed_at >= month_start,
            WorkOrder.closed_at < month_end,
        )
    )
    if branch_ids is not None:
        stmt = stmt.where(WorkOrder.branch_id.in_(branch_ids))

    severities = (await db.execute(stmt)).scalars().all()
    return sum(order_savings(s) for s in severities)
