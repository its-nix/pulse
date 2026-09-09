"""Leaf + mywork feed tests (Plan 10 Task 3).

Uses the `db` fixture directly with local `make_*` factories (mirrors
`test_situation_scope.py`/`test_alerts_api.py`), not the HTTP client — this
tests the feed builder in isolation, not the endpoint (that's Task 6).
"""

from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4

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
from app.situation.feed_leaf import branch_top_issue, build_leaf_feed
from app.situation.scope import Scope, ScopeLevel

# --- local factories -----------------------------------------------------------


async def make_branch(db, region: Region = Region.CENTER) -> Branch:
    branch = Branch(
        name=f"branch-{uuid4()}-{region}", region=region, size=BranchSize.SMALL, address="x"
    )
    db.add(branch)
    await db.flush()
    return branch


async def make_equipment(
    db, branch: Branch, system: BuildingSystem = BuildingSystem.HVAC, label: str = "מדחס 1"
) -> Equipment:
    eq = Equipment(branch_id=branch.id, system=system, kind="compressor", label=label, baseline={})
    db.add(eq)
    await db.flush()
    return eq


async def make_user(db, role: Role, region: str | None = None, username: str | None = None) -> User:
    user = User(
        username=username or f"user-{uuid4()}",
        password_hash=hash_password("x"),
        totp_secret=new_totp_secret(),
        role=role,
        region=region,
        display_name="בדיקה",
    )
    db.add(user)
    await db.flush()
    return user


async def make_alert(
    db,
    branch: Branch,
    equipment: Equipment,
    *,
    severity: AlertSeverity = AlertSeverity.WARNING,
    status: AlertStatus = AlertStatus.OPEN,
    title: str = "עליית רעידות במדחס — חריגה מסף",
    explanation: str | None = "הרעידות חצו את הסף התקין.",
    recommended_action: str | None = "בדוק את המיסבים.",
) -> Alert:
    point = MonitoringPoint(
        equipment_id=equipment.id, parameter="vibration_rms", unit="mm/s", nominal=1.0
    )
    db.add(point)
    await db.flush()
    finding = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.RULE,
        severity=FindingSeverity.WARNING,
        details={"rule": "vibration_rms", "parameter": "vibration_rms"},
    )
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id,
        branch_id=branch.id,
        equipment_id=equipment.id,
        severity=severity,
        status=status,
        title=title,
        explanation=explanation,
        recommended_action=recommended_action,
        narration_source="template",
        repeat_count=1,
    )
    db.add(alert)
    await db.flush()
    return alert


async def make_trend_finding(
    db,
    equipment: Equipment,
    *,
    parameter: str = "vibration_rms",
    eta_iso: str | None = None,
    eta_simulated_iso: str | None = None,
    slope_per_hour: float = 0.05,
    confidence: float | None = 0.9,
) -> Finding:
    point = MonitoringPoint(
        equipment_id=equipment.id, parameter=parameter, unit="mm/s", nominal=1.0
    )
    db.add(point)
    await db.flush()
    details: dict = {
        "rule": "trend",
        "parameter": parameter,
        "slope_per_hour": slope_per_hour,
        "eta_iso": eta_iso or (datetime.now(UTC) + timedelta(days=9)).isoformat(),
        "threshold": 10.0,
    }
    if confidence is not None:
        details["confidence"] = confidence
    if eta_simulated_iso is not None:
        details["eta_simulated_iso"] = eta_simulated_iso
    finding = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.TREND,
        severity=FindingSeverity.TREND,
        details=details,
    )
    db.add(finding)
    await db.flush()
    return finding


async def make_assignee(db, *, user: User, regions: list[Region] | None = None) -> Assignee:
    a = Assignee(
        name=f"assignee-{uuid4()}",
        kind=AssigneeKind.TECHNICIAN,
        disciplines=[Discipline.HVAC.value],
        regions=[r.value for r in (regions or [Region.CENTER])],
        user_id=user.id,
    )
    db.add(a)
    await db.flush()
    return a


async def make_work_order(
    db,
    branch: Branch,
    assignee: Assignee,
    *,
    status: WorkOrderStatus = WorkOrderStatus.PLANNED,
    window_start: time = time(9, 0),
    window_end: time = time(11, 0),
    created_by: int,
) -> WorkOrder:
    wo = WorkOrder(
        branch_id=branch.id,
        day=date.today(),
        discipline=Discipline.HVAC,
        type=WorkOrderType.PREVENTIVE,
        status=status,
        window_start=window_start,
        window_end=window_end,
        duration_est_min=60,
        assignee_id=assignee.id,
        created_by=created_by,
    )
    db.add(wo)
    await db.flush()
    return wo


# --- branch/equipment leaf feed -------------------------------------------------


@pytest.mark.asyncio
async def test_branch_feed_orders_critical_forecast_warning(db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    warning = await make_alert(db, branch, eq, severity=AlertSeverity.WARNING)
    critical = await make_alert(db, branch, eq, severity=AlertSeverity.CRITICAL)
    forecast = await make_trend_finding(db, eq)
    await db.commit()

    scope = Scope(level=ScopeLevel.BRANCH, branch_id=branch.id)
    items = await build_leaf_feed(db, scope, [branch.id], user)

    assert [i.id for i in items] == [
        f"alert:{critical.id}",
        f"forecast:{forecast.id}",
        f"alert:{warning.id}",
    ]

    forecast_item = items[1]
    assert forecast_item.kind == "forecast"
    assert forecast_item.eta_label == "בעוד ~9 ימים"
    assert forecast_item.evidence is not None
    assert forecast_item.evidence.branch_id == branch.id
    assert forecast_item.evidence.system == BuildingSystem.HVAC.value


@pytest.mark.asyncio
async def test_forecast_eta_uses_simulated_iso_when_present(db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    now = datetime.now(UTC)
    real_eta = (now + timedelta(days=2)).isoformat()
    simulated_eta = (now + timedelta(days=20)).isoformat()
    finding = await make_trend_finding(
        db, eq, eta_iso=real_eta, eta_simulated_iso=simulated_eta
    )
    await db.commit()

    scope = Scope(level=ScopeLevel.BRANCH, branch_id=branch.id)
    items = await build_leaf_feed(db, scope, [branch.id], user)

    assert len(items) == 1
    assert items[0].id == f"forecast:{finding.id}"
    assert items[0].eta_label == "בעוד ~20 ימים"


@pytest.mark.asyncio
async def test_alert_item_action_present_when_open_none_when_service_call_created(db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    open_alert = await make_alert(
        db, branch, eq, severity=AlertSeverity.CRITICAL, status=AlertStatus.OPEN,
        recommended_action="בדוק את המיסבים.",
    )
    handled_alert = await make_alert(
        db, branch, eq, severity=AlertSeverity.WARNING, status=AlertStatus.SERVICE_CALL_CREATED,
        recommended_action="החלף פילטר.",
    )
    await db.commit()

    scope = Scope(level=ScopeLevel.BRANCH, branch_id=branch.id)
    items = await build_leaf_feed(db, scope, [branch.id], user)
    by_id = {i.id: i for i in items}

    open_item = by_id[f"alert:{open_alert.id}"]
    assert open_item.recommended_action == "בדוק את המיסבים."
    assert open_item.primary_action is not None
    assert open_item.primary_action.kind == "service_call"
    assert open_item.primary_action.alert_id == open_alert.id

    handled_item = by_id[f"alert:{handled_alert.id}"]
    assert handled_item.recommended_action == "החלף פילטר."
    assert handled_item.primary_action is None


@pytest.mark.asyncio
async def test_equipment_scope_filters_to_that_equipment_only(db):
    branch = await make_branch(db)
    eq1 = await make_equipment(db, branch, label="מדחס 1")
    eq2 = await make_equipment(db, branch, label="מדחס 2")
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    target_alert = await make_alert(db, branch, eq1, severity=AlertSeverity.CRITICAL)
    await make_alert(db, branch, eq2, severity=AlertSeverity.CRITICAL)
    target_forecast = await make_trend_finding(db, eq1)
    await make_trend_finding(db, eq2)
    await db.commit()

    items = await build_leaf_feed(
        db, Scope(level=ScopeLevel.EQUIPMENT, equipment_id=eq1.id), [branch.id], user
    )

    assert {i.id for i in items} == {f"alert:{target_alert.id}", f"forecast:{target_forecast.id}"}


@pytest.mark.asyncio
async def test_executive_gets_no_primary_action_on_any_item(db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    executive = await make_user(db, Role.EXECUTIVE)
    await db.commit()

    await make_alert(db, branch, eq, severity=AlertSeverity.CRITICAL, status=AlertStatus.OPEN)
    await make_trend_finding(db, eq)
    await db.commit()

    items = await build_leaf_feed(
        db, Scope(level=ScopeLevel.BRANCH, branch_id=branch.id), [branch.id], executive
    )

    assert len(items) == 2
    assert all(i.primary_action is None for i in items)


# --- mywork feed -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_mywork_lists_own_work_orders_and_critical_alerts_excludes_others(db):
    my_branch = await make_branch(db, Region.CENTER)
    other_branch = await make_branch(db, Region.CENTER)
    tech = await make_user(db, Role.TECHNICIAN, region="מרכז", username=f"tech-mine-{uuid4()}")
    other_tech = await make_user(
        db, Role.TECHNICIAN, region="מרכז", username=f"tech-other-{uuid4()}"
    )
    my_assignee = await make_assignee(db, user=tech)
    other_assignee = await make_assignee(db, user=other_tech)
    await db.commit()

    my_wo = await make_work_order(
        db, my_branch, my_assignee, window_start=time(9, 0), created_by=tech.id
    )
    # Another technician's open work order on the SAME branch -> must NOT appear.
    await make_work_order(
        db, my_branch, other_assignee, window_start=time(8, 0), created_by=other_tech.id
    )
    eq = await make_equipment(db, my_branch)
    critical = await make_alert(db, my_branch, eq, severity=AlertSeverity.CRITICAL)
    await make_alert(db, my_branch, eq, severity=AlertSeverity.WARNING)
    await db.commit()

    # branch_ids as resolve_branch_ids(mywork) would produce for `tech`.
    items = await build_leaf_feed(db, Scope(level=ScopeLevel.MYWORK), [my_branch.id], tech)

    assert [i.id for i in items] == [f"alert:{critical.id}", f"work:{my_wo.id}"]
    assert other_branch.id  # sanity: fixture created, unused branch stays out of scope


# --- branch_top_issue --------------------------------------------------------------


@pytest.mark.asyncio
async def test_branch_top_issue_prefers_critical_alert(db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    await db.commit()

    await make_alert(db, branch, eq, severity=AlertSeverity.WARNING, title="אזהרה כלשהי")
    await make_alert(db, branch, eq, severity=AlertSeverity.CRITICAL, title="כשל קריטי במדחס")
    await db.commit()

    assert await branch_top_issue(db, branch.id) == "כשל קריטי במדחס"


@pytest.mark.asyncio
async def test_branch_top_issue_falls_back_to_forecast_phrase(db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch, label="מדחס 2")
    await db.commit()

    await make_trend_finding(
        db, eq, eta_iso=(datetime.now(UTC) + timedelta(days=9)).isoformat()
    )
    await db.commit()

    phrase = await branch_top_issue(db, branch.id)
    assert phrase == "עליית מגמה במדחס 2 — בעוד ~9 ימים"


@pytest.mark.asyncio
async def test_branch_top_issue_none_for_healthy_branch(db):
    branch = await make_branch(db)
    await db.commit()

    assert await branch_top_issue(db, branch.id) is None


# --- forecast confidence (ICP review 2026-09-08) ------------------------------
#
# The forecaster has always stored its fit R² in the finding's details and the
# API dropped it on the floor. The operations buyer asked for the horizon AND
# its accuracy on the alert itself rather than in the pitch, so the field is
# now carried through.


@pytest.mark.asyncio
async def test_forecast_item_carries_fit_confidence(db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()
    await make_trend_finding(db, eq, confidence=0.87)
    await db.commit()

    scope = Scope(level=ScopeLevel.BRANCH, branch_id=branch.id)
    items = await build_leaf_feed(db, scope, [branch.id], user)

    assert items[0].kind == "forecast"
    assert items[0].confidence == pytest.approx(0.87)


@pytest.mark.asyncio
async def test_forecast_confidence_is_none_when_finding_has_no_fit(db):
    """An older finding written before the forecaster stored a confidence must
    render without one rather than inventing a number."""
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()
    await make_trend_finding(db, eq, confidence=None)
    await db.commit()

    scope = Scope(level=ScopeLevel.BRANCH, branch_id=branch.id)
    items = await build_leaf_feed(db, scope, [branch.id], user)

    assert items[0].confidence is None


@pytest.mark.asyncio
async def test_forecast_confidence_is_clamped_to_unit_range(db):
    """The value reaches the UI as a percentage, so an out-of-range stored
    float must clamp rather than render as nonsense."""
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()
    await make_trend_finding(db, eq, confidence=1.4)
    await db.commit()

    scope = Scope(level=ScopeLevel.BRANCH, branch_id=branch.id)
    items = await build_leaf_feed(db, scope, [branch.id], user)

    assert items[0].confidence == 1.0


@pytest.mark.asyncio
async def test_alert_items_carry_no_confidence(db):
    """Confidence is a property of a regression fit. A threshold-breach alert
    has no fit, so the field must stay null rather than defaulting to
    something that would read as certainty."""
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()
    await make_alert(db, branch, eq, severity=AlertSeverity.CRITICAL)
    await db.commit()

    scope = Scope(level=ScopeLevel.BRANCH, branch_id=branch.id)
    items = await build_leaf_feed(db, scope, [branch.id], user)

    assert items[0].kind == "alert"
    assert items[0].confidence is None
