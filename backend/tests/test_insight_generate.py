"""Insight generator tests (Plan 8 Task 1): grounded derivations, idempotency,
converted/dismissed-card survival, empty-fleet zero cards.
"""

from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.energy import model as energy_model
from app.engine.rules import _is_off_hours
from app.insights.generate import (
    _PER_BRANCH_CONSOLIDATION_ILS,
    _PER_FINDING_BUDGET_ILS,
    _PER_TREND_BRANCH_ILS,
    regenerate,
)
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.insight import InsightCard, InsightCategory
from app.models.reading import Reading
from app.models.user import Role, User
from app.models.workorder import (
    Assignee,
    AssigneeKind,
    Discipline,
    WorkOrder,
    WorkOrderStatus,
    WorkOrderType,
)
from app.simulator.backfill import _refresh_caggs
from app.simulator.build import persist_fleet
from tests.helpers import login_as

IL_TZ = ZoneInfo("Asia/Jerusalem")
NOW = datetime(2026, 7, 11, 9, 0, tzinfo=UTC)


async def make_branch(db, region: Region = Region.CENTER) -> Branch:
    branch = Branch(name=f"branch-{uuid4()}", region=region, size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.flush()
    return branch


async def make_point(
    db,
    branch: Branch,
    system: BuildingSystem = BuildingSystem.HVAC,
    parameter: str = "vibration_rms",
) -> MonitoringPoint:
    eq = Equipment(branch_id=branch.id, system=system, kind="unit", label="ל", baseline={})
    db.add(eq)
    await db.flush()
    point = MonitoringPoint(equipment_id=eq.id, parameter=parameter, unit="u", nominal=1.0)
    db.add(point)
    await db.flush()
    return point


async def make_trend_finding(
    db, point: MonitoringPoint, parameter: str, *, eta_iso: str | None = None
) -> Finding:
    details = {"rule": "trend", "parameter": parameter, "confidence": 0.9}
    if eta_iso is not None:
        details["eta_iso"] = eta_iso
    f = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.TREND,
        severity=FindingSeverity.TREND,
        details=details,
        opened_at=NOW,
    )
    db.add(f)
    await db.flush()
    return f


async def make_off_hours_finding(db, point: MonitoringPoint) -> Finding:
    f = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.RULE,
        severity=FindingSeverity.INFO,
        details={"rule": "off_hours_hvac", "parameter": "hvac_runtime", "accumulated_h": 1.5},
        opened_at=NOW,
    )
    db.add(f)
    await db.flush()
    return f


async def make_user(db) -> User:
    user = User(
        username=f"user-{uuid4()}", password_hash="x", totp_secret="s",
        role=Role.NATIONAL_MANAGER, display_name="בדיקה",
    )
    db.add(user)
    await db.flush()
    return user


async def make_assignee(db, name: str = "קבלן א") -> Assignee:
    a = Assignee(name=name, kind=AssigneeKind.CONTRACTOR, disciplines=[], regions=[])
    db.add(a)
    await db.flush()
    return a


async def make_work_order(
    db,
    branch: Branch,
    assignee: Assignee,
    user: User,
    *,
    day: date,
    window_start: time,
    window_end: time,
    status: WorkOrderStatus,
    closed_at: datetime | None = None,
    discipline: Discipline = Discipline.HVAC,
    wo_type: WorkOrderType = WorkOrderType.PREVENTIVE,
) -> WorkOrder:
    wo = WorkOrder(
        branch_id=branch.id,
        day=day,
        discipline=discipline,
        type=wo_type,
        status=status,
        window_start=window_start,
        window_end=window_end,
        duration_est_min=60,
        assignee_id=assignee.id,
        closed_at=closed_at,
        created_by=user.id,
    )
    db.add(wo)
    await db.flush()
    return wo


# --- fleet_trend --------------------------------------------------------


@pytest.mark.asyncio
async def test_fleet_trend_card_for_cross_branch_trend(db):
    branches = [await make_branch(db) for _ in range(3)]
    for b in branches:
        point = await make_point(db, b, parameter="vibration_rms")
        await make_trend_finding(db, point, "vibration_rms")
    await db.commit()

    count = await regenerate(db, now=NOW)
    assert count == 1

    card = (
        await db.execute(
            select(InsightCard).where(InsightCard.category == InsightCategory.FLEET_TREND)
        )
    ).scalar_one()
    assert card.figures["count"] == 3
    assert set(card.figures["branch_ids"]) == {b.id for b in branches}
    assert card.figures["parameter"] == "vibration_rms"
    assert card.figures["per_unit_ils"] == _PER_TREND_BRANCH_ILS
    assert card.value_ils == 3 * _PER_TREND_BRANCH_ILS
    assert "3 סניפים" in card.title


@pytest.mark.asyncio
async def test_fleet_trend_requires_at_least_two_branches(db):
    branch = await make_branch(db)
    point = await make_point(db, branch, parameter="panel_temp")
    await make_trend_finding(db, point, "panel_temp")
    await db.commit()

    count = await regenerate(db, now=NOW)
    assert count == 0


# --- contractor_management -----------------------------------------------


@pytest.mark.asyncio
async def test_contractor_management_card_below_target(db):
    branch = await make_branch(db)
    assignee = await make_assignee(db, "קבלן חלש")
    user = await make_user(db)
    day = date(2026, 7, 1)

    for _ in range(7):
        await make_work_order(
            db, branch, assignee, user,
            day=day, window_start=time(8, 0), window_end=time(10, 0),
            status=WorkOrderStatus.DONE,
            closed_at=datetime(2026, 7, 1, 9, 30, tzinfo=IL_TZ),
        )
    await make_work_order(
        db, branch, assignee, user,
        day=day, window_start=time(8, 0), window_end=time(10, 0),
        status=WorkOrderStatus.DONE,
        closed_at=datetime(2026, 7, 1, 11, 0, tzinfo=IL_TZ),  # late
    )
    for _ in range(2):
        await make_work_order(
            db, branch, assignee, user,
            day=day, window_start=time(8, 0), window_end=time(10, 0),
            status=WorkOrderStatus.PLANNED,  # overdue as of NOW (2026-07-11)
        )
    await db.commit()

    count = await regenerate(db, now=NOW)
    assert count == 1

    card = (
        await db.execute(
            select(InsightCard).where(
                InsightCard.category == InsightCategory.CONTRACTOR_MANAGEMENT
            )
        )
    ).scalar_one()
    assert card.figures == {
        "assignee_id": assignee.id, "on_time": 7, "total": 10, "pct": 70.0,
    }
    assert card.value_ils is None
    assert card.value_label == "70.0% עמידה ב-SLA"


@pytest.mark.asyncio
async def test_contractor_management_no_card_at_or_above_target(db):
    branch = await make_branch(db)
    assignee = await make_assignee(db, "קבלן חזק")
    user = await make_user(db)
    day = date(2026, 7, 1)

    for _ in range(9):
        await make_work_order(
            db, branch, assignee, user,
            day=day, window_start=time(8, 0), window_end=time(10, 0),
            status=WorkOrderStatus.DONE,
            closed_at=datetime(2026, 7, 1, 9, 30, tzinfo=IL_TZ),
        )
    await make_work_order(
        db, branch, assignee, user,
        day=day, window_start=time(8, 0), window_end=time(10, 0),
        status=WorkOrderStatus.PLANNED,
    )
    await db.commit()

    count = await regenerate(db, now=NOW)
    assert count == 0


# --- bulk_procurement ------------------------------------------------------


@pytest.mark.asyncio
async def test_bulk_procurement_card_for_three_branches(db):
    user = await make_user(db)
    assignee = await make_assignee(db)
    branches = [await make_branch(db) for _ in range(3)]
    for b in branches:
        await make_work_order(
            db, b, assignee, user,
            day=date(2026, 7, 15), window_start=time(9, 0), window_end=time(11, 0),
            status=WorkOrderStatus.PLANNED,
            discipline=Discipline.HVAC, wo_type=WorkOrderType.PREVENTIVE,
        )
    await db.commit()

    count = await regenerate(db, now=NOW)
    assert count == 1

    card = (
        await db.execute(
            select(InsightCard).where(InsightCard.category == InsightCategory.BULK_PROCUREMENT)
        )
    ).scalar_one()
    assert card.figures["count"] == 3
    assert set(card.figures["branch_ids"]) == {b.id for b in branches}
    assert card.figures["discipline"] == Discipline.HVAC.value
    assert card.figures["type"] == WorkOrderType.PREVENTIVE.value
    assert card.figures["per_branch_ils"] == _PER_BRANCH_CONSOLIDATION_ILS
    assert card.value_ils == 3 * _PER_BRANCH_CONSOLIDATION_ILS


@pytest.mark.asyncio
async def test_bulk_procurement_requires_three_branches(db):
    user = await make_user(db)
    assignee = await make_assignee(db)
    for _ in range(2):
        b = await make_branch(db)
        await make_work_order(
            db, b, assignee, user,
            day=date(2026, 7, 15), window_start=time(9, 0), window_end=time(11, 0),
            status=WorkOrderStatus.PLANNED,
        )
    await db.commit()

    count = await regenerate(db, now=NOW)
    assert count == 0


@pytest.mark.asyncio
async def test_bulk_procurement_ignores_done_work_orders(db):
    user = await make_user(db)
    assignee = await make_assignee(db)
    for _ in range(3):
        b = await make_branch(db)
        await make_work_order(
            db, b, assignee, user,
            day=date(2026, 7, 15), window_start=time(9, 0), window_end=time(11, 0),
            status=WorkOrderStatus.DONE, closed_at=NOW,
        )
    await db.commit()

    count = await regenerate(db, now=NOW)
    assert count == 0


# --- energy (Plan 9 F1: real off-hours-excess valuation) -----------------


async def _real_branch_points(db, branch_id: int) -> dict[str, MonitoringPoint]:
    rows = (
        await db.execute(
            select(MonitoringPoint)
            .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
            .where(
                Equipment.branch_id == branch_id,
                MonitoringPoint.parameter.in_(["hvac_runtime", "energy_kw", "lighting_kw"]),
            )
        )
    ).scalars().all()
    return {p.parameter: p for p in rows}


async def _seed_elevated_off_hours_readings(
    db, energy_points: dict[str, MonitoringPoint], day: date
) -> None:
    """Real off-hours energy_kw/lighting_kw readings, well above nominal
    (mirrors `test_energy.py`'s `_seed_off_hours_readings(elevated=True)`) --
    a genuine measured off-hours waste signal, not just a finding trigger."""
    window_start, window_end = energy_model.day_bounds_utc(day)
    ts = window_start
    while ts < window_end:
        if _is_off_hours(ts.astimezone(IL_TZ).time()):
            for parameter in ("energy_kw", "lighting_kw"):
                point = energy_points[parameter]
                db.add(Reading(ts=ts, point_id=point.id, value=point.nominal * 4, quality=0))
        ts += timedelta(hours=1)
    await db.commit()
    await _refresh_caggs(db)


@pytest.mark.asyncio
async def test_energy_no_open_finding_no_card(db):
    branch = await make_branch(db)
    point = await make_point(db, branch, parameter="hvac_runtime")
    finding = await make_off_hours_finding(db, point)
    finding.closed_at = NOW
    await db.commit()

    count = await regenerate(db, now=NOW)
    assert count == 0


@pytest.mark.asyncio
async def test_energy_finding_trigger_without_measured_waste_no_card(db):
    """A real open off_hours_hvac finding alone is no longer enough (F1) --
    without a matching measured off-hours-excess signal
    (`app.energy.model.waste_branch_ids`), no card is produced."""
    branch = await make_branch(db)
    point = await make_point(db, branch, parameter="hvac_runtime")
    await make_off_hours_finding(db, point)
    await db.commit()

    count = await regenerate(db, now=NOW)
    assert count == 0


@pytest.mark.asyncio
async def test_energy_card_valued_from_real_off_hours_excess(db):
    """F1: no flat per-branch placeholder anymore -- the card's ₪ is the
    real `off_hours_excess_by_branch(...) x 365 x ENERGY_TARIFF_ILS_PER_KWH`
    integral, for a branch that's both finding-triggered AND measured-waste.
    """
    await persist_fleet(db, seed=1)
    branch = (await db.execute(select(Branch).order_by(Branch.id).limit(1))).scalar_one()
    points = await _real_branch_points(db, branch.id)
    await make_off_hours_finding(db, points["hvac_runtime"])

    now = datetime.now(UTC)
    day = (now.astimezone(IL_TZ) - timedelta(days=1)).date()
    await _seed_elevated_off_hours_readings(db, points, day)

    count = await regenerate(db, now=now)
    assert count == 1

    card = (
        await db.execute(
            select(InsightCard).where(InsightCard.category == InsightCategory.ENERGY)
        )
    ).scalar_one()
    assert card.figures["branch_ids"] == [branch.id]
    assert card.figures["count"] == 1
    assert card.figures["tariff_ils_per_kwh"] == energy_model.ENERGY_TARIFF_ILS_PER_KWH
    assert card.figures["annualization_days"] == 365

    excess_kwh = card.figures["off_hours_excess_kwh_by_branch"][str(branch.id)]
    assert excess_kwh > 0
    expected_value_ils = round(
        excess_kwh * 365 * energy_model.ENERGY_TARIFF_ILS_PER_KWH
    )
    assert card.value_ils == expected_value_ils
    assert card.value_ils > 0
    assert "מודל האנרגיה המלא" not in card.body  # old "estimate will be replaced" language gone
    assert "ראשוני" not in card.body


@pytest.mark.asyncio
async def test_energy_card_ils_agrees_with_correction_potential_kpi(client, db):
    """F1's headline requirement: the insight card's ₪ and the energy
    screen's `correction_potential_ils_year` KPI (I1-fixed to waste-flagged
    branches only) must agree EXACTLY for the same waste branch -- no more
    contradictory numbers across the תובנות and אנרגיה tabs.
    """
    await persist_fleet(db, seed=1)
    branch = (await db.execute(select(Branch).order_by(Branch.id).limit(1))).scalar_one()
    points = await _real_branch_points(db, branch.id)
    await make_off_hours_finding(db, points["hvac_runtime"])

    now = datetime.now(UTC)
    day = (now.astimezone(IL_TZ) - timedelta(days=1)).date()
    await _seed_elevated_off_hours_readings(db, points, day)

    count = await regenerate(db, now=now)
    assert count == 1
    card = (
        await db.execute(
            select(InsightCard).where(InsightCard.category == InsightCategory.ENERGY)
        )
    ).scalar_one()
    assert card.value_ils > 0

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get("/api/energy/overview")
    assert resp.status_code == 200
    body = resp.json()
    assert body["waste_branch_count"] == 1
    assert body["correction_potential_ils_year"] == card.value_ils


# --- budget_forecast -----------------------------------------------------


@pytest.mark.asyncio
async def test_budget_forecast_sums_near_term_findings(db):
    branch = await make_branch(db)
    p1 = await make_point(db, branch, parameter="vibration_rms")
    p2 = await make_point(db, branch, parameter="panel_temp")
    p3 = await make_point(db, branch, parameter="ups_impedance")

    within = (NOW + timedelta(days=30)).isoformat()
    also_within = (NOW + timedelta(days=89)).isoformat()
    outside = (NOW + timedelta(days=200)).isoformat()

    await make_trend_finding(db, p1, "vibration_rms", eta_iso=within)
    await make_trend_finding(db, p2, "panel_temp", eta_iso=also_within)
    await make_trend_finding(db, p3, "ups_impedance", eta_iso=outside)
    await db.commit()

    count = await regenerate(db, now=NOW)
    assert count == 1

    card = (
        await db.execute(
            select(InsightCard).where(InsightCard.category == InsightCategory.BUDGET_FORECAST)
        )
    ).scalar_one()
    assert card.figures["finding_count"] == 2
    assert card.figures["eta_within_days"] == 90
    assert card.figures["per_finding_ils"] == _PER_FINDING_BUDGET_ILS
    # value_ils is directly reconstructable from figures (count x per-unit),
    # like every sibling card.
    assert card.value_ils == card.figures["finding_count"] * card.figures["per_finding_ils"]
    assert card.figures["total_ils"] == 2 * _PER_FINDING_BUDGET_ILS
    assert card.body == "תחזית הוצאת אחזקה לרבעון הקרוב"


# --- idempotency / survival / empty ---------------------------------------


@pytest.mark.asyncio
async def test_regenerate_is_idempotent(db):
    branches = [await make_branch(db) for _ in range(2)]
    for b in branches:
        point = await make_point(db, b, parameter="ups_impedance")
        await make_trend_finding(db, point, "ups_impedance")
    await db.commit()

    first = await regenerate(db, now=NOW)
    all_ids_1 = sorted(
        (await db.execute(select(InsightCard.id))).scalars().all()
    )
    second = await regenerate(db, now=NOW)
    all_ids_2 = sorted(
        (await db.execute(select(InsightCard.id))).scalars().all()
    )

    assert first == second == 1
    total_cards = (await db.execute(select(InsightCard))).scalars().all()
    assert len(total_cards) == 1
    # Regeneration replaces the row (new id), not an update-in-place — but
    # there must never be more than one live fleet_trend card either way.
    assert len(all_ids_1) == 1
    assert len(all_ids_2) == 1


@pytest.mark.asyncio
async def test_converted_card_survives_regeneration(db):
    branch = await make_branch(db)
    assignee = await make_assignee(db)
    user = await make_user(db)
    wo = await make_work_order(
        db, branch, assignee, user,
        day=date(2026, 7, 1), window_start=time(8, 0), window_end=time(10, 0),
        status=WorkOrderStatus.DONE, closed_at=datetime(2026, 7, 1, 9, 0, tzinfo=IL_TZ),
    )
    converted = InsightCard(
        category=InsightCategory.FLEET_TREND,
        title="הומר לעבודה",
        body="b",
        value_ils=1000,
        figures={"count": 1},
        linked_work_order_id=wo.id,
    )
    db.add(converted)
    await db.commit()
    converted_id = converted.id

    count = await regenerate(db, now=NOW)
    assert count == 0  # nothing else in the fixture generates a card

    remaining = (await db.execute(select(InsightCard))).scalars().all()
    assert len(remaining) == 1
    assert remaining[0].id == converted_id
    assert remaining[0].title == "הומר לעבודה"


@pytest.mark.asyncio
async def test_dismissed_card_survives_regeneration(db):
    dismissed = InsightCard(
        category=InsightCategory.ENERGY,
        title="נדחה",
        body="b",
        figures={},
        dismissed_at=NOW,
    )
    db.add(dismissed)
    await db.commit()
    dismissed_id = dismissed.id

    count = await regenerate(db, now=NOW)
    assert count == 0

    remaining = (await db.execute(select(InsightCard))).scalars().all()
    assert len(remaining) == 1
    assert remaining[0].id == dismissed_id


@pytest.mark.asyncio
async def test_regenerable_card_is_replaced_not_kept(db):
    stale = InsightCard(
        category=InsightCategory.FLEET_TREND,
        title="ישן",
        body="b",
        figures={},
    )
    db.add(stale)
    await db.commit()

    count = await regenerate(db, now=NOW)
    assert count == 0

    remaining = (await db.execute(select(InsightCard))).scalars().all()
    assert remaining == []


@pytest.mark.asyncio
async def test_empty_fleet_zero_cards(db):
    count = await regenerate(db, now=NOW)
    assert count == 0
    remaining = (await db.execute(select(InsightCard))).scalars().all()
    assert remaining == []
