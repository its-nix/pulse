"""Aggregate hybrid feed tests (Plan 10 Task 4).

Uses the `db` fixture directly with local `make_*` factories (mirrors
`test_situation_scope.py`/`test_situation_feed_leaf.py`), not the HTTP
client — this tests the feed builder in isolation, not the endpoint (that's
Task 6).
"""

from datetime import UTC, date, datetime, time
from uuid import uuid4

import pytest

from app.core.security import hash_password, new_totp_secret
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, Equipment, MonitoringPoint, Region
from app.models.insight import InsightCard, InsightCategory
from app.models.user import Role, User
from app.models.workorder import (
    Assignee,
    AssigneeKind,
    Discipline,
    WorkOrder,
    WorkOrderStatus,
    WorkOrderType,
)
from app.scoring.health import branch_scores
from app.situation.feed_aggregate import build_aggregate_feed
from app.situation.rollup import priority_branch_ids
from app.situation.scope import Scope, ScopeLevel

# --- local factories -----------------------------------------------------------


async def make_branch(db, region: Region = Region.CENTER, name: str | None = None) -> Branch:
    branch = Branch(
        name=name or f"branch-{uuid4()}-{region}", region=region, size=BranchSize.SMALL, address="x"
    )
    db.add(branch)
    await db.flush()
    return branch


async def make_equipment(db, branch: Branch) -> Equipment:
    eq = Equipment(
        branch_id=branch.id, system="hvac", kind="compressor", label="מדחס 1", baseline={}
    )
    db.add(eq)
    await db.flush()
    return eq


async def make_user(db, role: Role, region: str | None = None) -> User:
    user = User(
        username=f"user-{uuid4()}",
        password_hash=hash_password("x"),
        totp_secret=new_totp_secret(),
        role=role,
        region=region,
        display_name="בדיקה",
    )
    db.add(user)
    await db.flush()
    return user


async def make_assignee(db, *, user: User) -> Assignee:
    a = Assignee(
        name=f"assignee-{uuid4()}",
        kind=AssigneeKind.TECHNICIAN,
        disciplines=[Discipline.HVAC.value],
        regions=[Region.CENTER.value],
        user_id=user.id,
    )
    db.add(a)
    await db.flush()
    return a


async def make_work_order(db, branch: Branch, assignee: Assignee, *, created_by: int) -> WorkOrder:
    wo = WorkOrder(
        branch_id=branch.id,
        day=date.today(),
        discipline=Discipline.HVAC,
        type=WorkOrderType.PREVENTIVE,
        status=WorkOrderStatus.PLANNED,
        window_start=time(9, 0),
        window_end=time(11, 0),
        duration_est_min=60,
        assignee_id=assignee.id,
        created_by=created_by,
    )
    db.add(wo)
    await db.flush()
    return wo


async def _bare_critical_finding(db, equipment: Equipment) -> None:
    """An extra CRITICAL finding with no materialized `Alert` — just piles
    onto `branch_scores`' deduction for `equipment`'s system so a branch's
    OVERALL (weighted-across-4-systems) score actually crosses into
    orange/red, not merely that one system. `branch_top_issue`/leaf feeds
    only look at `Alert` rows, so this never shows up as a second issue.
    """
    point = MonitoringPoint(
        equipment_id=equipment.id, parameter="vibration_rms", unit="mm/s", nominal=1.0
    )
    db.add(point)
    await db.flush()
    db.add(
        Finding(
            monitoring_point_id=point.id,
            kind=FindingKind.RULE,
            severity=FindingSeverity.CRITICAL,
            details={"rule": "vibration_rms", "parameter": "vibration_rms"},
        )
    )
    await db.flush()


async def make_critical_alert(db, branch: Branch, equipment: Equipment, title: str) -> Alert:
    """One materialized CRITICAL `Alert` + 2 extra bare critical findings on
    the same equipment/system — enough deduction (raw 100-30*3=10 on that
    system) to push the branch's weighted overall score below the red band
    threshold (<70), not just that one system's own score.
    """
    await _bare_critical_finding(db, equipment)
    await _bare_critical_finding(db, equipment)

    point = MonitoringPoint(
        equipment_id=equipment.id, parameter="vibration_rms", unit="mm/s", nominal=1.0
    )
    db.add(point)
    await db.flush()
    finding = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.RULE,
        severity=FindingSeverity.CRITICAL,
        details={"rule": "vibration_rms", "parameter": "vibration_rms"},
    )
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id,
        branch_id=branch.id,
        equipment_id=equipment.id,
        severity=AlertSeverity.CRITICAL,
        status=AlertStatus.OPEN,
        title=title,
        explanation="חריגה קריטית.",
        recommended_action="בדוק מיידית.",
        narration_source="template",
        repeat_count=1,
    )
    db.add(alert)
    await db.flush()
    return alert


def make_card(
    db,
    *,
    category: InsightCategory = InsightCategory.FLEET_TREND,
    branch_id: int | None = None,
    value_ils: int | None = 10_000,
    title: str = "תובנה",
    body: str = "גוף התובנה עם פירוט מלא של הממצא.",
    dismissed: bool = False,
    linked_work_order_id: int | None = None,
) -> InsightCard:
    card = InsightCard(
        category=category,
        title=title,
        body=body,
        value_ils=value_ils,
        figures={},
        branch_id=branch_id,
        linked_work_order_id=linked_work_order_id,
        dismissed_at=datetime.now(UTC) if dismissed else None,
    )
    db.add(card)
    return card


# --- build_aggregate_feed: scope-items ------------------------------------


@pytest.mark.asyncio
async def test_national_feed_has_worst_first_scope_items_and_pattern_items(db):
    healthy = await make_branch(db, Region.NORTH, name=f"healthy-{uuid4()}")
    sick = await make_branch(db, Region.CENTER, name=f"sick-{uuid4()}")
    eq = await make_equipment(db, sick)
    await make_critical_alert(db, sick, eq, "כשל קריטי")
    make_card(db, branch_id=None, value_ils=5_000)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    branch_ids = [healthy.id, sick.id]
    scope = Scope(level=ScopeLevel.NATIONAL)
    items = await build_aggregate_feed(db, scope, branch_ids, user)

    scope_items = [i for i in items if i.kind == "scope"]
    pattern_items = [i for i in items if i.kind == "pattern"]

    # only the sick branch (band != green) surfaces as a scope-item
    assert [i.id for i in scope_items] == [f"branch:{sick.id}"]
    assert scope_items[0].target_scope == f"branch:{sick.id}"
    assert scope_items[0].score is not None
    assert scope_items[0].band == "red"
    assert "כשל קריטי" in scope_items[0].context
    assert "מרכז" in scope_items[0].context

    assert len(pattern_items) == 1
    assert pattern_items[0].value_ils == 5_000


@pytest.mark.asyncio
async def test_pattern_item_carries_value_and_convert_action_none_for_executive(db):
    branch = await make_branch(db)
    make_card(db, branch_id=None, value_ils=42_000, title="תובנת רכש")
    manager = await make_user(db, Role.NATIONAL_MANAGER)
    executive = await make_user(db, Role.EXECUTIVE)
    await db.commit()

    scope = Scope(level=ScopeLevel.NATIONAL)
    manager_items = await build_aggregate_feed(db, scope, [branch.id], manager)
    pattern = next(i for i in manager_items if i.kind == "pattern")
    assert pattern.value_ils == 42_000
    assert pattern.primary_action is not None
    assert pattern.primary_action.kind == "convert_insight"
    assert pattern.primary_action.insight_id is not None

    exec_items = await build_aggregate_feed(db, scope, [branch.id], executive)
    exec_pattern = next(i for i in exec_items if i.kind == "pattern")
    assert exec_pattern.primary_action is None


@pytest.mark.asyncio
async def test_pattern_item_lens_is_energy_for_energy_category_else_insights(db):
    """Plan 10 review A.4: an ENERGY-category card's pattern item deep-links
    to the ENERGY lens; every other category still deep-links to Insights.
    """
    branch = await make_branch(db)
    make_card(db, branch_id=None, category=InsightCategory.ENERGY, title="תובנת אנרגיה")
    make_card(db, branch_id=None, category=InsightCategory.BULK_PROCUREMENT, title="תובנת רכש")
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    items = await build_aggregate_feed(db, Scope(level=ScopeLevel.NATIONAL), [branch.id], user)
    pattern_items = {i.title: i for i in items if i.kind == "pattern"}

    assert pattern_items["תובנת אנרגיה"].lens == "energy"
    assert pattern_items["תובנת רכש"].lens == "insights"


@pytest.mark.asyncio
async def test_dismissed_and_converted_cards_excluded(db):
    branch = await make_branch(db)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    assignee = await make_assignee(db, user=user)
    converted_wo = await make_work_order(db, branch, assignee, created_by=user.id)
    make_card(db, branch_id=None, dismissed=True)
    make_card(db, branch_id=None, linked_work_order_id=converted_wo.id)
    make_card(db, branch_id=None, value_ils=1000)
    await db.commit()

    items = await build_aggregate_feed(
        db, Scope(level=ScopeLevel.NATIONAL), [branch.id], user
    )
    pattern_items = [i for i in items if i.kind == "pattern"]
    assert len(pattern_items) == 1
    assert pattern_items[0].value_ils == 1000


# --- region scoping ---------------------------------------------------------


@pytest.mark.asyncio
async def test_region_scope_excludes_other_region_branch_and_its_insight(db):
    north = await make_branch(db, Region.NORTH)
    center = await make_branch(db, Region.CENTER)
    north_eq = await make_equipment(db, north)
    center_eq = await make_equipment(db, center)
    await make_critical_alert(db, north, north_eq, "בעיה בצפון")
    await make_critical_alert(db, center, center_eq, "בעיה במרכז")
    make_card(db, branch_id=north.id, value_ils=1000, title="תובנת צפון")
    make_card(db, branch_id=center.id, value_ils=1000, title="תובנת מרכז")
    fleetwide = make_card(db, branch_id=None, value_ils=1000, title="תובנת צי")
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    # region scope resolved to only the north branch (as `resolve_branch_ids`
    # would for a `region:צפון` request)
    region_scope = Scope(level=ScopeLevel.REGION, region="צפון")
    region_items = await build_aggregate_feed(db, region_scope, [north.id], user)

    scope_ids = {i.id for i in region_items if i.kind == "scope"}
    pattern_titles = {i.title for i in region_items if i.kind == "pattern"}

    assert scope_ids == {f"branch:{north.id}"}
    assert "תובנת מרכז" not in pattern_titles
    assert "תובנת צפון" in pattern_titles
    assert "תובנת צי" in pattern_titles

    # the fleet-wide card also appears at national scope
    national_items = await build_aggregate_feed(
        db, Scope(level=ScopeLevel.NATIONAL), [north.id, center.id], user
    )
    national_pattern_ids = {i.id for i in national_items if i.kind == "pattern"}
    assert f"insight:{fleetwide.id}" in national_pattern_ids


# --- ordering ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_ordering_deterministic_and_critical_first(db):
    critical_branch = await make_branch(db, name=f"critical-{uuid4()}")
    warning_branch = await make_branch(db, name=f"warning-{uuid4()}")
    crit_eq = await make_equipment(db, critical_branch)
    await make_critical_alert(db, critical_branch, crit_eq, "כשל חמור")
    # warning_branch stays green (no findings) unless we add a warning
    # finding directly via branch_scores' underlying data — simplest is to
    # add a second critical-severity finding on a different branch to check
    # relative ordering isn't randomized; keep warning_branch healthy so it
    # never becomes a scope-item, and assert stability instead.
    make_card(db, branch_id=None, value_ils=100_000, title="תובנה גדולה")
    make_card(db, branch_id=None, value_ils=500, title="תובנה קטנה")
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    branch_ids = [critical_branch.id, warning_branch.id]
    scope = Scope(level=ScopeLevel.NATIONAL)

    first = await build_aggregate_feed(db, scope, branch_ids, user)
    second = await build_aggregate_feed(db, scope, branch_ids, user)

    assert [i.id for i in first] == [i.id for i in second]
    assert first[0].kind == "scope"
    assert first[0].band == "red"
    # the low-value pattern-item never outranks the critical scope-item
    assert first[0].id == f"branch:{critical_branch.id}"


# --- priority_branch_ids -----------------------------------------------------


@pytest.mark.asyncio
async def test_priority_branch_ids_matches_worst_first_name_tiebreak_and_limit(db):
    a = await make_branch(db, name="ב-שווה")
    b = await make_branch(db, name="א-שווה")
    c = await make_branch(db, name="best")
    eq_a = await make_equipment(db, a)
    eq_b = await make_equipment(db, b)
    await make_critical_alert(db, a, eq_a, "כשל א")
    await make_critical_alert(db, b, eq_b, "כשל ב")
    await db.commit()

    branch_ids = [a.id, b.id, c.id]
    scores = await branch_scores(db, branch_ids=branch_ids)
    branches = {a.id: a, b.id: b, c.id: c}

    # a and b both score identically (one critical each) -> name tiebreak
    assert scores[a.id].score == scores[b.id].score
    ordered = priority_branch_ids(scores, branches, limit=10)
    tied_pair = [bid for bid in ordered if bid in (a.id, b.id)]
    assert tied_pair == sorted(tied_pair, key=lambda bid: branches[bid].name)
    assert ordered[-1] == c.id  # the healthy branch sorts last

    limited = priority_branch_ids(scores, branches, limit=1)
    assert limited == ordered[:1]
