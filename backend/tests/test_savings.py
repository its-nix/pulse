"""Realized-savings scoring tests (Plan 6 Task 4): formula per severity
class, Israel-calendar-month boundary, branch scoping, zero-when-none.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from app.core.security import hash_password, new_totp_secret
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.user import Role, User
from app.models.workorder import (
    Assignee,
    AssigneeKind,
    Discipline,
    WorkOrder,
    WorkOrderStatus,
    WorkOrderType,
)
from app.scoring.savings import (
    SAVINGS_ILS,
    monthly_savings,
    monthly_savings_breakdown,
    order_savings,
)

IL_TZ = ZoneInfo("Asia/Jerusalem")
# Fixed "now" for every test in this file (Israel Daylight Time, UTC+3):
# 2026-07-15 10:00 UTC = 2026-07-15 13:00 Israel.
NOW = datetime(2026, 7, 15, 10, 0, tzinfo=UTC)


# --- formula: order_savings ---------------------------------------------------


def test_order_savings_critical_sums_all_classes():
    expected = sum(SAVINGS_ILS["critical"].values())
    assert expected > 0
    assert order_savings(AlertSeverity.CRITICAL) == expected


def test_order_savings_warning_sums_all_classes():
    expected = sum(SAVINGS_ILS["warning"].values())
    assert expected > 0
    assert order_savings(AlertSeverity.WARNING) == expected


def test_order_savings_info_is_zero():
    assert order_savings(AlertSeverity.INFO) == 0


def test_order_savings_critical_greater_than_warning():
    # Sanity on the constants themselves: a critical closure must be worth
    # more than a warning one, or the "explainable to a client" story breaks.
    assert order_savings(AlertSeverity.CRITICAL) > order_savings(AlertSeverity.WARNING)


def test_order_savings_accepts_plain_string():
    assert order_savings("critical") == order_savings(AlertSeverity.CRITICAL)


# --- fixtures ------------------------------------------------------------------


async def _make_branch(db, region: Region = Region.CENTER) -> Branch:
    branch = Branch(
        name=f"branch-{uuid4()}", region=region, size=BranchSize.SMALL, address="x"
    )
    db.add(branch)
    await db.flush()
    return branch


async def _make_equipment(db, branch: Branch) -> Equipment:
    eq = Equipment(
        branch_id=branch.id, system=BuildingSystem.HVAC, kind="panel", label="מדחס 1",
        baseline={},
    )
    db.add(eq)
    await db.flush()
    return eq


async def _make_assignee(db, region: Region) -> Assignee:
    a = Assignee(
        name="קבלן", kind=AssigneeKind.CONTRACTOR,
        disciplines=[Discipline.HVAC.value], regions=[region.value],
    )
    db.add(a)
    await db.flush()
    return a


async def _make_user(db) -> int:
    user = User(
        username=f"creator-{uuid4()}", password_hash=hash_password("x"),
        totp_secret=new_totp_secret(), role=Role.NATIONAL_MANAGER, region=None,
        display_name="יוצר",
    )
    db.add(user)
    await db.flush()
    return user.id


async def _make_alert(
    db, branch: Branch, equipment: Equipment, *, severity: AlertSeverity
) -> Alert:
    point = MonitoringPoint(
        equipment_id=equipment.id, parameter="vibration_rms", unit="mm/s", nominal=1.0
    )
    db.add(point)
    await db.flush()
    finding = Finding(
        monitoring_point_id=point.id, kind=FindingKind.RULE,
        severity=FindingSeverity.CRITICAL if severity == AlertSeverity.CRITICAL
        else FindingSeverity.WARNING,
        details={"rule": "vibration_rms", "parameter": "vibration_rms"}, opened_at=NOW,
    )
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id, branch_id=branch.id, equipment_id=equipment.id,
        severity=severity, status=AlertStatus.CLOSED, title="עליית רעידות במדחס",
        narration_source="template", repeat_count=1, opened_at=NOW, last_seen_at=NOW,
        closed_at=NOW, closed_reason="work_order",
    )
    db.add(alert)
    await db.flush()
    return alert


async def _make_work_order(
    db, branch: Branch, assignee: Assignee, alert: Alert | None, user_id: int, *,
    type: WorkOrderType = WorkOrderType.AI,  # noqa: A002
    status: WorkOrderStatus = WorkOrderStatus.DONE,
    closed_at: datetime | None,
) -> WorkOrder:
    wo = WorkOrder(
        branch_id=branch.id, day=NOW.date(), discipline=Discipline.HVAC, type=type,
        status=status, window_start=NOW.time(), window_end=NOW.time(), duration_est_min=120,
        assignee_id=assignee.id, alert_id=alert.id if alert else None, created_by=user_id,
        closed_at=closed_at,
    )
    db.add(wo)
    await db.flush()
    return wo


# --- monthly_savings -------------------------------------------------------


@pytest.mark.asyncio
async def test_monthly_savings_zero_when_no_closures(db):
    assert await monthly_savings(db, branch_ids=None, now=NOW) == 0


@pytest.mark.asyncio
async def test_monthly_savings_sums_closed_ai_orders_this_month(db):
    branch = await _make_branch(db)
    eq = await _make_equipment(db, branch)
    assignee = await _make_assignee(db, branch.region)
    user_id = await _make_user(db)

    critical_alert = await _make_alert(db, branch, eq, severity=AlertSeverity.CRITICAL)
    warning_alert = await _make_alert(db, branch, eq, severity=AlertSeverity.WARNING)
    await _make_work_order(db, branch, assignee, critical_alert, user_id, closed_at=NOW)
    await _make_work_order(
        db, branch, assignee, warning_alert, user_id, closed_at=NOW - timedelta(hours=1)
    )
    await db.commit()

    expected = order_savings(AlertSeverity.CRITICAL) + order_savings(AlertSeverity.WARNING)
    assert await monthly_savings(db, branch_ids=None, now=NOW) == expected


@pytest.mark.asyncio
async def test_monthly_savings_excludes_non_ai_orders(db):
    branch = await _make_branch(db)
    eq = await _make_equipment(db, branch)
    assignee = await _make_assignee(db, branch.region)
    user_id = await _make_user(db)
    alert = await _make_alert(db, branch, eq, severity=AlertSeverity.CRITICAL)
    await _make_work_order(
        db, branch, assignee, alert, user_id, type=WorkOrderType.PREVENTIVE, closed_at=NOW
    )
    await db.commit()

    assert await monthly_savings(db, branch_ids=None, now=NOW) == 0


@pytest.mark.asyncio
async def test_monthly_savings_excludes_not_done_orders(db):
    branch = await _make_branch(db)
    eq = await _make_equipment(db, branch)
    assignee = await _make_assignee(db, branch.region)
    user_id = await _make_user(db)
    alert = await _make_alert(db, branch, eq, severity=AlertSeverity.CRITICAL)
    await _make_work_order(
        db, branch, assignee, alert, user_id, status=WorkOrderStatus.IN_PROGRESS, closed_at=None
    )
    await db.commit()

    assert await monthly_savings(db, branch_ids=None, now=NOW) == 0


@pytest.mark.asyncio
async def test_monthly_savings_excludes_last_month_closure(db):
    branch = await _make_branch(db)
    eq = await _make_equipment(db, branch)
    assignee = await _make_assignee(db, branch.region)
    user_id = await _make_user(db)
    alert = await _make_alert(db, branch, eq, severity=AlertSeverity.CRITICAL)
    # last day of June, Israel time, converted to UTC for storage.
    last_month_close = datetime(2026, 6, 30, 20, 0, tzinfo=UTC)
    await _make_work_order(db, branch, assignee, alert, user_id, closed_at=last_month_close)
    await db.commit()

    assert await monthly_savings(db, branch_ids=None, now=NOW) == 0


@pytest.mark.asyncio
async def test_monthly_savings_israel_month_boundary_not_utc(db):
    """A work order closed 00:30 Israel time on the 1st of the month is
    2026-06-30 21:30 UTC (Israel Daylight Time, UTC+3) -- it belongs to
    JULY's Israel-calendar count, not June's, even though its UTC timestamp
    is still in June. This is the documented tz choice in
    `app.scoring.savings._month_bounds_il`.
    """
    branch = await _make_branch(db)
    eq = await _make_equipment(db, branch)
    assignee = await _make_assignee(db, branch.region)
    user_id = await _make_user(db)
    alert = await _make_alert(db, branch, eq, severity=AlertSeverity.WARNING)
    # 2026-07-01 00:30 Israel == 2026-06-30 21:30 UTC.
    just_after_il_month_start = datetime(2026, 6, 30, 21, 30, tzinfo=UTC)
    await _make_work_order(
        db, branch, assignee, alert, user_id, closed_at=just_after_il_month_start
    )
    await db.commit()

    assert await monthly_savings(db, branch_ids=None, now=NOW) == order_savings(
        AlertSeverity.WARNING
    )


@pytest.mark.asyncio
async def test_monthly_savings_scoped_to_branch_ids(db):
    branch_a = await _make_branch(db, Region.NORTH)
    branch_b = await _make_branch(db, Region.CENTER)
    eq_a = await _make_equipment(db, branch_a)
    eq_b = await _make_equipment(db, branch_b)
    assignee_a = await _make_assignee(db, Region.NORTH)
    assignee_b = await _make_assignee(db, Region.CENTER)
    user_id = await _make_user(db)

    alert_a = await _make_alert(db, branch_a, eq_a, severity=AlertSeverity.CRITICAL)
    alert_b = await _make_alert(db, branch_b, eq_b, severity=AlertSeverity.CRITICAL)
    await _make_work_order(db, branch_a, assignee_a, alert_a, user_id, closed_at=NOW)
    await _make_work_order(db, branch_b, assignee_b, alert_b, user_id, closed_at=NOW)
    await db.commit()

    scoped = await monthly_savings(db, branch_ids=[branch_a.id], now=NOW)
    assert scoped == order_savings(AlertSeverity.CRITICAL)

    unrestricted = await monthly_savings(db, branch_ids=None, now=NOW)
    assert unrestricted == 2 * order_savings(AlertSeverity.CRITICAL)


@pytest.mark.asyncio
async def test_monthly_savings_empty_branch_ids_is_zero(db):
    branch = await _make_branch(db)
    eq = await _make_equipment(db, branch)
    assignee = await _make_assignee(db, branch.region)
    user_id = await _make_user(db)
    alert = await _make_alert(db, branch, eq, severity=AlertSeverity.CRITICAL)
    await _make_work_order(db, branch, assignee, alert, user_id, closed_at=NOW)
    await db.commit()

    assert await monthly_savings(db, branch_ids=[], now=NOW) == 0


@pytest.mark.asyncio
async def test_insight_converted_ai_work_order_excluded_from_monthly_savings(db):
    """Plan 9 F3: `convert_insight`'s `mode="service_call"` path creates
    `type=AI, alert_id=None` work orders (no originating Alert -- the order
    came from an InsightCard, not a service-call-from-alert flow). The
    documented exclusion (see `monthly_savings`'s docstring) means such a
    closed order contributes ₪0 here -- its value is realized once, on the
    insights screen via `InsightCard.value_ils`, not double-counted into
    this alert-driven KPI too.
    """
    branch = await _make_branch(db)
    assignee = await _make_assignee(db, branch.region)
    user_id = await _make_user(db)
    # alert=None mirrors convert_insight's service_call path: type=AI,
    # status=DONE, closed this month, but no linked Alert at all.
    await _make_work_order(db, branch, assignee, None, user_id, closed_at=NOW)
    await db.commit()

    assert await monthly_savings(db, branch_ids=None, now=NOW) == 0


@pytest.mark.asyncio
async def test_insight_converted_ai_work_order_does_not_inflate_alert_driven_total(db):
    """A mix of one real alert-driven closure and one insight-converted
    (alert_id=None) closure in the same month must sum to ONLY the
    alert-driven order's savings -- the insight-converted order neither
    contributes nor errors out the inner join.
    """
    branch = await _make_branch(db)
    eq = await _make_equipment(db, branch)
    assignee = await _make_assignee(db, branch.region)
    user_id = await _make_user(db)
    alert = await _make_alert(db, branch, eq, severity=AlertSeverity.CRITICAL)
    await _make_work_order(db, branch, assignee, alert, user_id, closed_at=NOW)
    await _make_work_order(
        db, branch, assignee, None, user_id, closed_at=NOW - timedelta(hours=1)
    )
    await db.commit()

    assert await monthly_savings(db, branch_ids=None, now=NOW) == order_savings(
        AlertSeverity.CRITICAL
    )


# --- breakdown by incident class (ICP review 2026-09-08) ----------------------
#
# The additive model's whole justification is that the number is *explained* by
# naming its components, but nothing exposed the components until now. The
# economic buyer's first question is how the figure was computed.


@pytest.mark.asyncio
async def test_breakdown_sums_to_the_headline_total(db):
    """The invariant that makes the breakdown safe to show next to the number:
    if these two ever disagree, the screen is lying about its own arithmetic."""
    branch = await _make_branch(db)
    eq = await _make_equipment(db, branch)
    assignee = await _make_assignee(db, branch.region)
    user_id = await _make_user(db)
    for severity in (AlertSeverity.CRITICAL, AlertSeverity.WARNING, AlertSeverity.CRITICAL):
        alert = await _make_alert(db, branch, eq, severity=severity)
        await _make_work_order(db, branch, assignee, alert, user_id, closed_at=NOW)
    await db.commit()

    total = await monthly_savings(db, branch_ids=None, now=NOW)
    breakdown = await monthly_savings_breakdown(db, branch_ids=None, now=NOW)

    assert sum(breakdown.values()) == total
    assert total > 0


@pytest.mark.asyncio
async def test_breakdown_names_the_three_documented_classes(db):
    branch = await _make_branch(db)
    eq = await _make_equipment(db, branch)
    assignee = await _make_assignee(db, branch.region)
    user_id = await _make_user(db)
    alert = await _make_alert(db, branch, eq, severity=AlertSeverity.CRITICAL)
    await _make_work_order(db, branch, assignee, alert, user_id, closed_at=NOW)
    await db.commit()

    breakdown = await monthly_savings_breakdown(db, branch_ids=None, now=NOW)

    assert set(breakdown) == {"maintenance", "energy", "prevented_damage"}
    for cls, amount in SAVINGS_ILS[AlertSeverity.CRITICAL.value].items():
        assert breakdown[cls] == amount


@pytest.mark.asyncio
async def test_breakdown_is_all_zeros_when_nothing_realized(db):
    """Not an empty dict: the UI decides whether to show the method line, and
    it needs the shape to be stable to make that decision."""
    breakdown = await monthly_savings_breakdown(db, branch_ids=None, now=NOW)

    assert breakdown == {"maintenance": 0, "energy": 0, "prevented_damage": 0}


@pytest.mark.asyncio
async def test_breakdown_respects_branch_scope(db):
    """Same anti-leak contract as the headline figure — a regional manager's
    method line must not be computed over another region's work orders."""
    branch = await _make_branch(db)
    other = await _make_branch(db)
    eq = await _make_equipment(db, branch)
    assignee = await _make_assignee(db, branch.region)
    user_id = await _make_user(db)
    alert = await _make_alert(db, branch, eq, severity=AlertSeverity.CRITICAL)
    await _make_work_order(db, branch, assignee, alert, user_id, closed_at=NOW)
    await db.commit()

    assert sum((await monthly_savings_breakdown(db, branch_ids=[branch.id], now=NOW)).values()) > 0
    assert (await monthly_savings_breakdown(db, branch_ids=[other.id], now=NOW)) == {
        "maintenance": 0,
        "energy": 0,
        "prevented_damage": 0,
    }
