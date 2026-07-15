"""Secondary rail + fleet-wide work-status aggregate tests (Plan 10 Task 5).

Uses the `db` fixture + local `make_*` factories directly (mirrors
`test_situation_scope.py`'s convention) rather than the HTTP client — this
task tests `build_rail`/`work_status` in isolation, not the assembled
`/api/situation` endpoint (that's Task 6).

**Note on equipment scope (deliberate, documented deviation from the master
plan's terse "equipment/mywork -> children=[]"):** this task's spec details
`build_rail`'s per-level behavior explicitly as "branch (or equipment ->
treat like its branch)" — an equipment-scoped rail renders the SAME 4
system tiles as its owning branch (the frontend's system tile is a feed
filter, not a drill target, so equipment/branch share the same rail). Only
`mywork` renders empty children. Tests below assert that behavior.
"""

from datetime import date, time
from uuid import uuid4

import pytest

from app.api.situation_models import ScopeLevel
from app.core.security import hash_password, new_totp_secret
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
from app.situation.rail import SYSTEM_LABEL_HE, build_rail, work_status
from app.situation.scope import Scope

# --- local factories (per-file convention, mirrors test_situation_scope.py) --


async def make_branch(
    db, region: Region = Region.CENTER, size: BranchSize = BranchSize.SMALL
) -> Branch:
    branch = Branch(
        name=f"branch-{uuid4()}-{region}", region=region, size=size, address="x"
    )
    db.add(branch)
    await db.flush()
    return branch


async def make_equipment(
    db, branch: Branch, system: BuildingSystem = BuildingSystem.HVAC
) -> Equipment:
    eq = Equipment(branch_id=branch.id, system=system, kind="panel", label="מדחס 1", baseline={})
    db.add(eq)
    await db.flush()
    return eq


async def make_point(
    db, equipment: Equipment, parameter: str = "vibration_rms"
) -> MonitoringPoint:
    point = MonitoringPoint(
        equipment_id=equipment.id, parameter=parameter, unit="mm/s", nominal=1.0
    )
    db.add(point)
    await db.flush()
    return point


async def make_finding(
    db,
    point: MonitoringPoint,
    severity: FindingSeverity = FindingSeverity.CRITICAL,
) -> Finding:
    finding = Finding(
        monitoring_point_id=point.id, kind=FindingKind.RULE, severity=severity, details={}
    )
    db.add(finding)
    await db.flush()
    return finding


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


async def make_work_order(
    db,
    branch: Branch,
    assignee: Assignee,
    *,
    status: WorkOrderStatus = WorkOrderStatus.PLANNED,
    created_by: int,
) -> WorkOrder:
    wo = WorkOrder(
        branch_id=branch.id,
        day=date.today(),
        discipline=Discipline.HVAC,
        type=WorkOrderType.PREVENTIVE,
        status=status,
        window_start=time(9, 0),
        window_end=time(11, 0),
        duration_est_min=60,
        assignee_id=assignee.id,
        created_by=created_by,
    )
    db.add(wo)
    await db.flush()
    return wo


# --- build_rail: branch scope --------------------------------------------------


@pytest.mark.asyncio
async def test_branch_rail_four_system_tiles_fixed_order_with_subscores(db):
    branch = await make_branch(db)
    hvac_eq = await make_equipment(db, branch, BuildingSystem.HVAC)
    hvac_point = await make_point(db, hvac_eq)
    await make_finding(db, hvac_point, FindingSeverity.CRITICAL)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    scope = Scope(level=ScopeLevel.BRANCH, branch_id=branch.id)
    rail = await build_rail(db, scope, [branch.id], user)

    assert rail.children_title == "פירוק לפי מערכת"
    assert [c.label for c in rail.children] == [
        SYSTEM_LABEL_HE[BuildingSystem.HVAC],
        SYSTEM_LABEL_HE[BuildingSystem.ELECTRICAL],
        SYSTEM_LABEL_HE[BuildingSystem.UPS],
        SYSTEM_LABEL_HE[BuildingSystem.ENVIRONMENT],
    ]
    assert all(c.target_scope == f"branch:{branch.id}" for c in rail.children)
    # the hvac tile took the critical deduction (100 - 30 = 70) and now carries
    # an open-issue count badge; the pristine systems have no badge (count None)
    hvac_tile = rail.children[0]
    assert hvac_tile.score == 70.0
    assert hvac_tile.band == "orange"
    assert hvac_tile.count == 1
    for tile in rail.children[1:]:
        assert tile.score == 100.0
        assert tile.band == "green"
        assert tile.count is None


@pytest.mark.asyncio
async def test_branch_rail_work_status_mode_branch(db):
    branch = await make_branch(db)
    other_branch = await make_branch(db)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    assignee = await make_assignee(db, user=user)
    await make_work_order(db, branch, assignee, status=WorkOrderStatus.PLANNED, created_by=user.id)
    await make_work_order(
        db, branch, assignee, status=WorkOrderStatus.IN_PROGRESS, created_by=user.id
    )
    await make_work_order(db, branch, assignee, status=WorkOrderStatus.DONE, created_by=user.id)
    await make_work_order(db, branch, assignee, status=WorkOrderStatus.DONE, created_by=user.id)
    # a work order on a different branch must not leak into this branch's count
    await make_work_order(
        db, other_branch, assignee, status=WorkOrderStatus.PLANNED, created_by=user.id
    )
    await db.commit()

    scope = Scope(level=ScopeLevel.BRANCH, branch_id=branch.id)
    rail = await build_rail(db, scope, [branch.id], user)

    assert rail.work.mode == "branch"
    assert rail.work.open == 1
    assert rail.work.in_progress == 1
    assert rail.work.done == 2


# --- build_rail: equipment scope (treated like its branch) -------------------


@pytest.mark.asyncio
async def test_equipment_rail_treated_like_its_branch(db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch, BuildingSystem.UPS)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    scope = Scope(level=ScopeLevel.EQUIPMENT, equipment_id=eq.id)
    rail = await build_rail(db, scope, [branch.id], user)

    assert rail.children_title == "פירוק לפי מערכת"
    assert len(rail.children) == 4
    assert all(c.target_scope == f"branch:{branch.id}" for c in rail.children)
    assert rail.work.mode == "branch"


# --- build_rail: region scope --------------------------------------------------


@pytest.mark.asyncio
async def test_region_rail_only_in_scope_branches(db):
    north1 = await make_branch(db, Region.NORTH)
    north2 = await make_branch(db, Region.NORTH)
    center = await make_branch(db, Region.CENTER)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    scope = Scope(level=ScopeLevel.REGION, region="צפון")
    rail = await build_rail(db, scope, [north1.id, north2.id], user)

    assert rail.children_title == "פירוק לפי סניף"
    labels = {c.label for c in rail.children}
    assert labels == {north1.name, north2.name}
    assert center.name not in labels
    target_scopes = {c.target_scope for c in rail.children}
    assert target_scopes == {f"branch:{north1.id}", f"branch:{north2.id}"}
    assert all(c.count is None for c in rail.children)
    assert rail.work.mode == "aggregate"


@pytest.mark.asyncio
async def test_region_rail_branch_tiles_carry_open_issue_counts(db):
    north1 = await make_branch(db, Region.NORTH)
    north2 = await make_branch(db, Region.NORTH)
    eq = await make_equipment(db, north1, BuildingSystem.HVAC)
    point = await make_point(db, eq)
    await make_finding(db, point, FindingSeverity.CRITICAL)
    await make_finding(db, point, FindingSeverity.WARNING)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    scope = Scope(level=ScopeLevel.REGION, region="צפון")
    rail = await build_rail(db, scope, [north1.id, north2.id], user)

    by_label = {c.label: c for c in rail.children}
    # north1 has 1 critical + 1 warning open => badge count 2; north2 is clean => None
    assert by_label[north1.name].count == 2
    assert by_label[north2.name].count is None


# --- build_rail: national scope ------------------------------------------------


@pytest.mark.asyncio
async def test_national_rail_one_tile_per_region_rolled_score_and_count(db):
    north_small = await make_branch(db, Region.NORTH, BranchSize.SMALL)
    north_large = await make_branch(db, Region.NORTH, BranchSize.LARGE)
    center = await make_branch(db, Region.CENTER, BranchSize.MEDIUM)
    # degrade the large north branch so the size-weighted roll differs from
    # a naive average
    eq = await make_equipment(db, north_large, BuildingSystem.HVAC)
    point = await make_point(db, eq)
    await make_finding(db, point, FindingSeverity.CRITICAL)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    branch_ids = [north_small.id, north_large.id, center.id]
    scope = Scope(level=ScopeLevel.NATIONAL)
    rail = await build_rail(db, scope, branch_ids, user)

    assert rail.children_title == "פירוק לפי אזור"
    by_label = {c.label: c for c in rail.children}
    assert set(by_label) == {Region.NORTH.value, Region.CENTER.value}

    north_tile = by_label[Region.NORTH.value]
    assert north_tile.target_scope == f"region:{Region.NORTH.value}"
    assert north_tile.count == 2
    # size-weighted: small(w=1)=100, large(w=3) took the hvac deduction ->
    # 100*0.35 (hvac weight) worth of critical off... compute expected via
    # the same formula the scoring module uses.
    hvac_score = 70.0  # 100 - 30 (critical deduction)
    large_branch_score = round(
        hvac_score * 0.35 + 100 * 0.25 + 100 * 0.25 + 100 * 0.15, 1
    )
    expected = round((100 * 1 + large_branch_score * 3) / 4, 1)
    assert north_tile.score == expected
    assert north_tile.band in {"green", "orange", "red"}

    center_tile = by_label[Region.CENTER.value]
    assert center_tile.count == 1
    assert center_tile.score == 100.0
    assert center_tile.band == "green"

    assert rail.work.mode == "aggregate"


# --- build_rail: mywork scope --------------------------------------------------


@pytest.mark.asyncio
async def test_mywork_rail_no_structural_children(db):
    branch = await make_branch(db)
    tech = await make_user(db, Role.TECHNICIAN, region="מרכז")
    await db.commit()

    scope = Scope(level=ScopeLevel.MYWORK)
    rail = await build_rail(db, scope, [branch.id], tech)

    assert rail.children == []
    assert rail.work.mode == "aggregate"


# --- work_status ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_work_status_counts_by_status(db):
    branch = await make_branch(db)
    other_branch = await make_branch(db)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    assignee = await make_assignee(db, user=user)

    await make_work_order(db, branch, assignee, status=WorkOrderStatus.PLANNED, created_by=user.id)
    await make_work_order(db, branch, assignee, status=WorkOrderStatus.PLANNED, created_by=user.id)
    await make_work_order(
        db, branch, assignee, status=WorkOrderStatus.IN_PROGRESS, created_by=user.id
    )
    await make_work_order(db, branch, assignee, status=WorkOrderStatus.DONE, created_by=user.id)
    # excluded: outside branch_ids
    await make_work_order(
        db, other_branch, assignee, status=WorkOrderStatus.PLANNED, created_by=user.id
    )
    await db.commit()

    result = await work_status(db, [branch.id])

    assert result.open == 2
    assert result.in_progress == 1
    assert result.done == 1
    assert result.mode == "aggregate"


@pytest.mark.asyncio
async def test_work_status_excludes_branch_outside_branch_ids(db):
    included = await make_branch(db)
    excluded = await make_branch(db)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    assignee = await make_assignee(db, user=user)
    await make_work_order(
        db, included, assignee, status=WorkOrderStatus.PLANNED, created_by=user.id
    )
    await make_work_order(
        db, excluded, assignee, status=WorkOrderStatus.PLANNED, created_by=user.id
    )
    await db.commit()

    result = await work_status(db, [included.id])
    assert result.open == 1


@pytest.mark.asyncio
async def test_work_status_empty_branch_ids_returns_zeros(db):
    result = await work_status(db, [])
    assert result == type(result)(open=0, in_progress=0, done=0, mode="aggregate")
