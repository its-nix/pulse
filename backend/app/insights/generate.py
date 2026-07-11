"""Grounded insight-card generator (Plan 8 Task 1, PRD §7): `regenerate` is the
single entry point the daily scheduler job (`app.main._run_insights_job`)
and Task 2's manual-refresh path (if any) both call.

**Grounding (binding, per plan Global Constraints "Insights are grounded, not
faked").** Every card below is derived from one real query over current
`Finding`/`WorkOrder` state (or, for `energy`, real `readings_hourly` data
via `app.energy.model` — Plan 9 F1) — never a random or hardcoded number —
and every `figures` JSONB dict carries exactly the inputs (branch ids,
counts, kWh, the per-unit ₪ constant) needed to recompute `value_ils` by
hand. The remaining ₪/pct constants below are demo-scale, defensible round
numbers in the same spirit as `app.scoring.savings.SAVINGS_ILS` (not a
market study) — two of them (`_PER_TREND_BRANCH_ILS`,
`_PER_FINDING_BUDGET_ILS`) are literally REUSED from that module rather than
inventing parallel figures, per brief. `energy` carries no such constant
anymore — its ₪ is a measured kWh integral, not a per-unit estimate.

**Idempotency rule (binding).** `regenerate` DELETEs the entire *regenerable*
card set — every `InsightCard` with `linked_work_order_id IS NULL AND
dismissed_at IS NULL` — then re-derives it from scratch. A card the user has
already converted to a WorkOrder (`linked_work_order_id` set, Task 2) or
dismissed (`dismissed_at` set) has left the auto-derived lifecycle and is
NEVER touched here, regardless of whether the underlying condition that
originally produced it still holds. This makes two back-to-back calls with
the same underlying fleet state produce the identical card set (same rows,
same content) and makes a converted/dismissed card survive any number of
regenerations untouched.

**No synthetic empty-state card.** If zero categories fire, `regenerate`
inserts nothing and returns 0 — there is no "everything's fine" placeholder
row. Task 2's `GET /api/insights` weekly-summary is computed live from
whatever cards exist (`{actionable_count: 0, total_potential_ils: 0}` when
there are none), so an empty regenerate result is already fully represented
without a synthetic row.

**Category derivations**, each documented at its own function:
  - `fleet_trend` — cross-branch rising-trend clusters.
  - `contractor_management` — SLA compliance below target, per assignee.
  - `bulk_procurement` — same-discipline+type open work spanning branches.
  - `energy` — branches with both an open off-hours-HVAC finding AND a
    measured off-hours waste signal, valued from the real `app.energy.model`
    kWh integral (Plan 9 F1: no more flat placeholder — see that function's
    docstring).
  - `budget_forecast` — near-term (90d) projected maintenance spend from
    open trend findings' ETAs.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.energy.model import (
    ENERGY_TARIFF_ILS_PER_KWH,
    off_hours_excess_by_branch,
    waste_branch_ids,
)
from app.models.alert import AlertSeverity
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, Equipment, MonitoringPoint
from app.models.insight import InsightCard, InsightCategory
from app.models.workorder import (
    DISCIPLINE_LABELS,
    Assignee,
    Discipline,
    WorkOrder,
    WorkOrderStatus,
    WorkOrderType,
)
from app.scoring.savings import SAVINGS_ILS, order_savings

IL_TZ = ZoneInfo("Asia/Jerusalem")

# fleet_trend: reuse the FULL avoided-cost model for a critical AI work order
# (app.scoring.savings.order_savings) as the per-branch figure — a rising
# trend left unaddressed across branches is exactly the incident class that
# model prices (emergency call-out + degraded-equipment overconsumption +
# consequential damage), not just the maintenance-visit slice of it.
_PER_TREND_BRANCH_ILS = order_savings(AlertSeverity.CRITICAL)

# budget_forecast: reuse ONLY the "planned daytime visit" maintenance slice
# (SAVINGS_ILS["critical"]["maintenance"]) — this card projects the SPEND a
# proactive visit for each near-term finding will cost, not the value of
# avoiding an incident (that's fleet_trend's framing above).
_PER_FINDING_BUDGET_ILS = SAVINGS_ILS["critical"]["maintenance"]

# bulk_procurement: a documented, demo-scale round number for the
# coordination/negotiation overhead saved per branch when ≥3 branches'
# same-discipline open work is consolidated into one purchase/contractor
# engagement, rather than each branch procuring independently. Not derived
# from `app.scoring.savings` — there is no existing "procurement overhead"
# figure in that model to reuse.
_PER_BRANCH_CONSOLIDATION_ILS = 1500

# energy: NO placeholder constant here (Plan 9 F1 fix) — `_gen_energy` now
# values the card from the REAL `app.energy.model` off-hours-excess model
# (the same one `app.api.energy`'s `correction_potential_ils_year` KPI
# uses), annualized at `ENERGY_TARIFF_ILS_PER_KWH`, so the two screens can
# never disagree for the same branch set. The former flat
# `_PER_BRANCH_ENERGY_YEAR_ILS = 6000` placeholder is gone.

# contractor_management: PRD §7's SLA target line.
_SLA_TARGET_PCT = 90.0

# budget_forecast: PRD §7 "next quarter" horizon.
_BUDGET_WINDOW_DAYS = 90

# Hebrew short-noun labels for the three degradation parameters that ever
# open a TREND finding (app.engine.forecast._DEGRADATION_PARAMS) — distinct
# from app.engine.alerts._TITLES, which holds full alert-title *sentences*,
# not standalone nouns fit for "N סניפים מציגים מגמת עלייה ב<...>".
_TREND_PARAM_LABELS: dict[str, str] = {
    "vibration_rms": "רעידות מדחסים",
    "ups_impedance": "עכבת סוללות UPS",
    "panel_temp": "טמפרטורת לוחות חשמל",
}


async def regenerate(db: AsyncSession, *, now: datetime) -> int:
    """Replace the regenerable InsightCard set; return the number of cards created.

    See module docstring for the idempotency rule and grounding constraints.
    Single commit at the end, mirroring `app.engine.forecast.run_forecast`.
    """
    await db.execute(
        delete(InsightCard).where(
            InsightCard.linked_work_order_id.is_(None),
            InsightCard.dismissed_at.is_(None),
        )
    )

    created = 0
    created += await _gen_fleet_trend(db)
    created += await _gen_contractor_management(db, now=now)
    created += await _gen_bulk_procurement(db)
    created += await _gen_energy(db, now=now)
    created += await _gen_budget_forecast(db, now=now)

    await db.commit()
    return created


async def _gen_fleet_trend(db: AsyncSession) -> int:
    """Open TREND findings grouped by `details->>'parameter'`; a parameter
    trending in >=2 distinct branches at once becomes one fleet-wide card.
    """
    stmt = (
        select(Finding.details, Branch.id)
        .select_from(Finding)
        .join(MonitoringPoint, Finding.monitoring_point_id == MonitoringPoint.id)
        .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
        .join(Branch, Equipment.branch_id == Branch.id)
        .where(Finding.kind == FindingKind.TREND, Finding.closed_at.is_(None))
    )
    branches_by_param: dict[str, set[int]] = {}
    for details, branch_id in (await db.execute(stmt)).all():
        parameter = details.get("parameter") if details else None
        if not parameter:
            continue
        branches_by_param.setdefault(parameter, set()).add(branch_id)

    created = 0
    for parameter, branch_ids in branches_by_param.items():
        if len(branch_ids) < 2:
            continue
        sorted_ids = sorted(branch_ids)
        n = len(sorted_ids)
        label = _TREND_PARAM_LABELS.get(parameter, parameter)
        value_ils = n * _PER_TREND_BRANCH_ILS
        db.add(
            InsightCard(
                category=InsightCategory.FLEET_TREND,
                title=f"{n} סניפים מציגים מגמת עלייה ב{label}",
                body=(
                    f"{n} סניפים מציגים בו-זמנית מגמת עלייה פעילה ב{label}, "
                    "המצביעה על סיכון תחזוקתי חוצה-סניפים ולא על תקלה מקומית "
                    "בודדת. טיפול מתואם עכשיו חוסך את עלות התגובה הדחופה "
                    "שכל סניף היה נדרש לה בנפרד."
                ),
                value_ils=value_ils,
                value_label=None,
                figures={
                    "parameter": parameter,
                    "branch_ids": sorted_ids,
                    "count": n,
                    "per_unit_ils": _PER_TREND_BRANCH_ILS,
                },
                branch_id=None,
            )
        )
        created += 1
    return created


def _window_deadline_il(day, window_end) -> datetime:
    return datetime.combine(day, window_end, tzinfo=IL_TZ)


async def _gen_contractor_management(db: AsyncSession, *, now: datetime) -> int:
    """Per-assignee on-time completion rate; a card fires when it's below
    `_SLA_TARGET_PCT`.

    **"On time" (documented, binding):** a `done` WorkOrder whose
    `closed_at` (always tz-aware UTC — see `app.api.workplan`) falls at or
    before its own `day`+`window_end` combined as an Israel-local instant
    (work-plan windows are always Israel-local times, per
    `app.api.workplan.create_service_call`). **Total (documented):** done +
    overdue, where "overdue" is a non-`done` order (`planned`/`in_progress`)
    whose `day`+`window_end` deadline has already passed as of `now` — a
    WorkOrder still inside its window doesn't yet count either way.
    Grouped by `assignee_id` (not region): most contractors in this fleet
    are national (`SEED_ASSIGNEES`, `regions=_ALL_REGIONS`), so per-assignee
    is the grouping that actually reflects who owns the compliance gap.
    """
    now_il = now.astimezone(IL_TZ)

    done_stmt = select(
        WorkOrder.assignee_id, WorkOrder.day, WorkOrder.window_end, WorkOrder.closed_at
    ).where(WorkOrder.status == WorkOrderStatus.DONE)
    open_stmt = select(WorkOrder.assignee_id, WorkOrder.day, WorkOrder.window_end).where(
        WorkOrder.status != WorkOrderStatus.DONE
    )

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
        return 0

    assignees = (
        await db.execute(select(Assignee).where(Assignee.id.in_(assignee_ids)))
    ).scalars().all()
    name_by_id = {a.id: a.name for a in assignees}

    created = 0
    for assignee_id in sorted(assignee_ids):
        on_time = on_time_by_assignee.get(assignee_id, 0)
        done = done_by_assignee.get(assignee_id, 0)
        overdue = overdue_by_assignee.get(assignee_id, 0)
        total = done + overdue
        if total == 0:
            continue
        pct = round(on_time / total * 100, 1)
        if pct >= _SLA_TARGET_PCT:
            continue
        name = name_by_id.get(assignee_id, f"קבלן #{assignee_id}")
        db.add(
            InsightCard(
                category=InsightCategory.CONTRACTOR_MANAGEMENT,
                title=f"{name}: עמידה בזמנים מתחת ליעד",
                body=(
                    f"{name} עמד/ה בזמן ב-{on_time} מתוך {total} עבודות "
                    f"(הושלמו + באיחור), מתחת ליעד ה-SLA של "
                    f"{_SLA_TARGET_PCT:.0f}%."
                ),
                value_ils=None,
                value_label=f"{pct}% עמידה ב-SLA",
                figures={
                    "assignee_id": assignee_id,
                    "on_time": on_time,
                    "total": total,
                    "pct": pct,
                },
                branch_id=None,
            )
        )
        created += 1
    return created


async def _gen_bulk_procurement(db: AsyncSession) -> int:
    """OPEN (non-`done`) work orders grouped by `(discipline, type)`; a
    combination spanning >=3 distinct branches becomes one consolidation card.
    """
    stmt = (
        select(WorkOrder.discipline, WorkOrder.type, WorkOrder.branch_id)
        .where(WorkOrder.status != WorkOrderStatus.DONE)
        .distinct()
    )
    branches_by_key: dict[tuple[Discipline, WorkOrderType], set[int]] = {}
    for discipline, wo_type, branch_id in (await db.execute(stmt)).all():
        branches_by_key.setdefault((discipline, wo_type), set()).add(branch_id)

    created = 0
    for (discipline, wo_type), branch_ids in branches_by_key.items():
        if len(branch_ids) < 3:
            continue
        sorted_ids = sorted(branch_ids)
        n = len(sorted_ids)
        value_ils = n * _PER_BRANCH_CONSOLIDATION_ILS
        disc_label = DISCIPLINE_LABELS[discipline]
        db.add(
            InsightCard(
                category=InsightCategory.BULK_PROCUREMENT,
                title=f"רכש מרוכז ל{disc_label} ב-{n} סניפים",
                body=(
                    f"{n} סניפים מחזיקים עבודות פתוחות מסוג {wo_type.value} "
                    f"בתחום {disc_label} — ריכוז הרכש/ההתקשרות עם קבלן אחד "
                    "לכל הסניפים חוסך את עלות התיאום הנפרד לכל סניף."
                ),
                value_ils=value_ils,
                value_label=None,
                figures={
                    "discipline": discipline.value,
                    "type": wo_type.value,
                    "branch_ids": sorted_ids,
                    "count": n,
                    "per_branch_ils": _PER_BRANCH_CONSOLIDATION_ILS,
                },
                branch_id=None,
            )
        )
        created += 1
    return created


async def _gen_energy(db: AsyncSession, *, now: datetime) -> int:
    """Branches with an OPEN `rule=off_hours_hvac` INFO finding
    (`app.engine.rules._evaluate_hvac_offhours`) AND a measured off-hours
    waste signal become one fleet-wide card, valued from REAL readings.

    **F1 fix (Plan 9, was a placeholder):** the branch-selection trigger — a
    real open `off_hours_hvac` finding — stays the right grounding signal,
    but it's now narrowed to branches `app.energy.model.waste_branch_ids`
    (the SAME helper `app.api.energy`'s `waste_branch_count`/
    `correction_potential_ils_year` KPIs use) also flags as waste on their
    most recently completed Israel calendar day, and each such branch's ₪ is
    `off_hours_excess_by_branch(...) × 365 × ENERGY_TARIFF_ILS_PER_KWH` —
    bit-for-bit the same per-branch formula the energy screen's correction-
    potential KPI sums. For a branch set that's both finding-triggered and
    KPI-waste-flagged (the expected demo case — the same simulated
    `hvac_waste` scenario drives both signals), this card's total ₪
    reproduces exactly what the אנרגיה tab shows for those branches — no
    more contradictory numbers on adjacent tabs. There is no flat per-branch
    placeholder constant anymore.
    """
    stmt = (
        select(Branch.id)
        .select_from(Finding)
        .join(MonitoringPoint, Finding.monitoring_point_id == MonitoringPoint.id)
        .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
        .join(Branch, Equipment.branch_id == Branch.id)
        .where(
            Finding.kind == FindingKind.RULE,
            Finding.severity == FindingSeverity.INFO,
            Finding.closed_at.is_(None),
            Finding.details["rule"].astext == "off_hours_hvac",
        )
        .distinct()
    )
    triggered_ids = sorted((await db.execute(stmt)).scalars().all())
    if not triggered_ids:
        return 0

    waste_ids = sorted(await waste_branch_ids(db, triggered_ids, now=now))
    if not waste_ids:
        return 0

    recent_day = (now.astimezone(IL_TZ) - timedelta(days=1)).date()
    excess_by_branch = await off_hours_excess_by_branch(db, waste_ids, recent_day)

    n = len(waste_ids)
    total_excess_kwh = sum(excess_by_branch.get(bid, 0.0) for bid in waste_ids)
    value_ils = round(total_excess_kwh * 365 * ENERGY_TARIFF_ILS_PER_KWH)
    db.add(
        InsightCard(
            category=InsightCategory.ENERGY,
            title=f"פוטנציאל חיסכון אנרגיה ב-{n} סניפים",
            body=(
                f"{n} סניפים מציגים הפעלת מיזוג מחוץ לשעות הפעילות מעבר לסף "
                "היומי המותר, עם חריגת צריכה נמדדת מעל הבסיס הצפוי — "
                "פוטנציאל חיסכון שנתי מתוקנן, ללא צורך בהשקעה, מבוסס על "
                "קריאות אנרגיה בפועל (מודל §8)."
            ),
            value_ils=value_ils,
            value_label=None,
            figures={
                "branch_ids": waste_ids,
                "count": n,
                "off_hours_excess_kwh_by_branch": {
                    str(bid): round(excess_by_branch.get(bid, 0.0), 4) for bid in waste_ids
                },
                "total_off_hours_excess_kwh": round(total_excess_kwh, 4),
                "annualization_days": 365,
                "tariff_ils_per_kwh": ENERGY_TARIFF_ILS_PER_KWH,
            },
            branch_id=None,
        )
    )
    return 1


async def _gen_budget_forecast(db: AsyncSession, *, now: datetime) -> int:
    """Open TREND findings whose `eta_iso` falls within the next 90 days sum
    to one fleet-wide projected-spend card.
    """
    stmt = select(Finding.details).where(
        Finding.kind == FindingKind.TREND, Finding.closed_at.is_(None)
    )
    horizon = now + timedelta(days=_BUDGET_WINDOW_DAYS)

    count = 0
    for details in (await db.execute(stmt)).scalars().all():
        eta_iso = (details or {}).get("eta_iso")
        if not eta_iso:
            continue
        eta = datetime.fromisoformat(eta_iso)
        if now <= eta <= horizon:
            count += 1

    if count == 0:
        return 0

    value_ils = count * _PER_FINDING_BUDGET_ILS
    db.add(
        InsightCard(
            category=InsightCategory.BUDGET_FORECAST,
            title=f"{count} ממצאי מגמה פתוחים ברבעון הקרוב",
            body="תחזית הוצאת אחזקה לרבעון הקרוב",
            value_ils=value_ils,
            value_label=None,
            figures={
                "finding_count": count,
                "eta_within_days": _BUDGET_WINDOW_DAYS,
                "per_finding_ils": _PER_FINDING_BUDGET_ILS,
                "total_ils": value_ils,
            },
            branch_id=None,
        )
    )
    return 1
