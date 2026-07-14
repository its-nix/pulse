"""Scope grammar + region-scoped resolution + breadcrumb tests (Plan 10 Task 1).

`parse_scope` is pure (no DB), so its tests build `User` instances directly
without persisting them. `resolve_branch_ids`/`build_breadcrumb` need real
rows, so those tests use the `db` fixture directly (mirroring
`test_workplan_api.py`'s local `make_*` factories) rather than going through
the HTTP client/login flow — this task tests the scope layer in isolation,
not an endpoint (that's Task 6).
"""

from datetime import date, time
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.situation_models import ScopeLevel
from app.core.security import hash_password, new_totp_secret
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, Region
from app.models.user import Role, User
from app.models.workorder import (
    Assignee,
    AssigneeKind,
    Discipline,
    WorkOrder,
    WorkOrderStatus,
    WorkOrderType,
)
from app.situation.scope import Scope, build_breadcrumb, parse_scope, resolve_branch_ids

# --- local factories (per-file convention, mirrors test_workplan_api.py) ----


def make_transient_user(role: Role, region: str | None = None) -> User:
    """An unpersisted `User` — enough for `parse_scope` (reads role/region only)."""
    return User(
        username=f"transient-{uuid4()}",
        role=role,
        region=region,
        display_name="בדיקה",
    )


async def make_branch(db, region: Region = Region.CENTER) -> Branch:
    branch = Branch(
        name=f"branch-{uuid4()}-{region}", region=region, size=BranchSize.SMALL, address="x"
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


async def make_assignee(
    db,
    *,
    user: User,
    disciplines: list[Discipline] | None = None,
    regions: list[Region] | None = None,
) -> Assignee:
    a = Assignee(
        name=f"assignee-{uuid4()}",
        kind=AssigneeKind.TECHNICIAN,
        disciplines=[d.value for d in (disciplines or [Discipline.HVAC])],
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


# --- parse_scope --------------------------------------------------------------


def test_parse_national_explicit():
    user = make_transient_user(Role.NATIONAL_MANAGER)
    scope = parse_scope("national", user)
    assert scope == Scope(level=ScopeLevel.NATIONAL)


def test_parse_region():
    user = make_transient_user(Role.NATIONAL_MANAGER)
    scope = parse_scope("region:צפון", user)
    assert scope == Scope(level=ScopeLevel.REGION, region="צפון")


def test_parse_branch():
    user = make_transient_user(Role.NATIONAL_MANAGER)
    scope = parse_scope("branch:42", user)
    assert scope == Scope(level=ScopeLevel.BRANCH, branch_id=42)


def test_parse_equipment():
    user = make_transient_user(Role.NATIONAL_MANAGER)
    scope = parse_scope("equipment:7", user)
    assert scope == Scope(level=ScopeLevel.EQUIPMENT, equipment_id=7)


def test_parse_mywork_for_technician():
    user = make_transient_user(Role.TECHNICIAN, region="מרכז")
    scope = parse_scope("mywork", user)
    assert scope == Scope(level=ScopeLevel.MYWORK)


def test_parse_empty_role_defaults():
    assert parse_scope(None, make_transient_user(Role.NATIONAL_MANAGER)) == Scope(
        level=ScopeLevel.NATIONAL
    )
    assert parse_scope("", make_transient_user(Role.EXECUTIVE)) == Scope(level=ScopeLevel.NATIONAL)
    assert parse_scope(None, make_transient_user(Role.REGIONAL_MANAGER, region="צפון")) == Scope(
        level=ScopeLevel.REGION, region="צפון"
    )
    assert parse_scope(None, make_transient_user(Role.TECHNICIAN, region="מרכז")) == Scope(
        level=ScopeLevel.MYWORK
    )


def test_parse_mywork_for_non_technician_falls_back_to_role_default():
    """`mywork` is total, not an error, for roles that have no work queue."""
    national = make_transient_user(Role.NATIONAL_MANAGER)
    assert parse_scope("mywork", national) == Scope(level=ScopeLevel.NATIONAL)

    regional = make_transient_user(Role.REGIONAL_MANAGER, region="צפון")
    assert parse_scope("mywork", regional) == Scope(level=ScopeLevel.REGION, region="צפון")

    executive = make_transient_user(Role.EXECUTIVE)
    assert parse_scope("mywork", executive) == Scope(level=ScopeLevel.NATIONAL)


@pytest.mark.parametrize("raw", ["bogus", "branch", "branch:", "region:", "equipment:", "  "])
def test_parse_malformed_raises_400_bad_scope(raw):
    user = make_transient_user(Role.NATIONAL_MANAGER)
    with pytest.raises(HTTPException) as exc:
        parse_scope(raw, user)
    assert exc.value.status_code == 400
    assert exc.value.detail == "bad_scope"


@pytest.mark.parametrize("raw", ["branch:abc", "branch:1.5", "branch:-1"])
def test_parse_branch_non_int_raises_400(raw):
    user = make_transient_user(Role.NATIONAL_MANAGER)
    with pytest.raises(HTTPException) as exc:
        parse_scope(raw, user)
    assert exc.value.status_code == 400
    assert exc.value.detail == "bad_scope"


@pytest.mark.parametrize("raw", ["equipment:abc", "equipment:1.5"])
def test_parse_equipment_non_int_raises_400(raw):
    user = make_transient_user(Role.NATIONAL_MANAGER)
    with pytest.raises(HTTPException) as exc:
        parse_scope(raw, user)
    assert exc.value.status_code == 400
    assert exc.value.detail == "bad_scope"


@pytest.mark.parametrize(
    "raw",
    [
        f"branch:{'9' * 5000}",  # unbounded digit string -> would blow int()'s own guard
        "branch:²",  # `.isdigit()` True but `int()` rejects (non-ASCII digit)
        "branch:99999999999999999999",  # parses fine in Python but overflows int4/int32
    ],
)
def test_parse_branch_pathological_digit_strings_raise_400_not_crash(raw):
    user = make_transient_user(Role.NATIONAL_MANAGER)
    with pytest.raises(HTTPException) as exc:
        parse_scope(raw, user)
    assert exc.value.status_code == 400
    assert exc.value.detail == "bad_scope"


@pytest.mark.parametrize(
    "raw",
    [
        f"equipment:{'9' * 5000}",
        "equipment:²",
        "equipment:99999999999999999999",
    ],
)
def test_parse_equipment_pathological_digit_strings_raise_400_not_crash(raw):
    user = make_transient_user(Role.NATIONAL_MANAGER)
    with pytest.raises(HTTPException) as exc:
        parse_scope(raw, user)
    assert exc.value.status_code == 400
    assert exc.value.detail == "bad_scope"


def test_parse_branch_normal_id_still_parses():
    user = make_transient_user(Role.NATIONAL_MANAGER)
    assert parse_scope("branch:5", user) == Scope(level=ScopeLevel.BRANCH, branch_id=5)


def test_parse_equipment_normal_id_still_parses():
    user = make_transient_user(Role.NATIONAL_MANAGER)
    assert parse_scope("equipment:5", user) == Scope(level=ScopeLevel.EQUIPMENT, equipment_id=5)


# --- resolve_branch_ids --------------------------------------------------------


@pytest.mark.asyncio
async def test_resolve_region_bogus_string_404_not_found(db):
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()
    scope = Scope(level=ScopeLevel.REGION, region="לא קיים")
    with pytest.raises(HTTPException) as exc:
        await resolve_branch_ids(db, scope, user)
    assert exc.value.status_code == 404
    assert exc.value.detail == "not_found"


@pytest.mark.asyncio
async def test_resolve_region_real_returns_its_branches_only(db):
    north = await make_branch(db, Region.NORTH)
    await make_branch(db, Region.CENTER)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    ids = await resolve_branch_ids(db, Scope(level=ScopeLevel.REGION, region="צפון"), user)
    assert ids == [north.id]


@pytest.mark.asyncio
async def test_resolve_branch_regional_manager_in_region_ok(db):
    branch = await make_branch(db, Region.NORTH)
    user = await make_user(db, Role.REGIONAL_MANAGER, region="צפון")
    await db.commit()

    ids = await resolve_branch_ids(db, Scope(level=ScopeLevel.BRANCH, branch_id=branch.id), user)
    assert ids == [branch.id]


@pytest.mark.asyncio
async def test_resolve_branch_out_of_region_identical_404_to_nonexistent(db):
    other_region_branch = await make_branch(db, Region.CENTER)
    user = await make_user(db, Role.REGIONAL_MANAGER, region="צפון")
    await db.commit()

    with pytest.raises(HTTPException) as out_of_region:
        await resolve_branch_ids(
            db, Scope(level=ScopeLevel.BRANCH, branch_id=other_region_branch.id), user
        )
    with pytest.raises(HTTPException) as nonexistent:
        await resolve_branch_ids(db, Scope(level=ScopeLevel.BRANCH, branch_id=999999), user)

    assert out_of_region.value.status_code == nonexistent.value.status_code == 404
    assert out_of_region.value.detail == nonexistent.value.detail == "not_found"


@pytest.mark.asyncio
async def test_resolve_equipment_resolves_to_its_branch(db):
    branch = await make_branch(db, Region.CENTER)
    eq = await make_equipment(db, branch)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    ids = await resolve_branch_ids(db, Scope(level=ScopeLevel.EQUIPMENT, equipment_id=eq.id), user)
    assert ids == [branch.id]


@pytest.mark.asyncio
async def test_resolve_equipment_out_of_scope_404(db):
    branch = await make_branch(db, Region.CENTER)
    eq = await make_equipment(db, branch)
    user = await make_user(db, Role.REGIONAL_MANAGER, region="צפון")
    await db.commit()

    with pytest.raises(HTTPException) as exc:
        await resolve_branch_ids(db, Scope(level=ScopeLevel.EQUIPMENT, equipment_id=eq.id), user)
    assert exc.value.status_code == 404
    assert exc.value.detail == "not_found"


@pytest.mark.asyncio
async def test_resolve_national_whole_fleet_for_national_but_region_only_for_regional(db):
    north = await make_branch(db, Region.NORTH)
    center = await make_branch(db, Region.CENTER)
    national_user = await make_user(db, Role.NATIONAL_MANAGER)
    regional_user = await make_user(db, Role.REGIONAL_MANAGER, region="צפון")
    await db.commit()

    national_ids = await resolve_branch_ids(db, Scope(level=ScopeLevel.NATIONAL), national_user)
    assert set(national_ids) == {north.id, center.id}

    regional_ids = await resolve_branch_ids(db, Scope(level=ScopeLevel.NATIONAL), regional_user)
    assert regional_ids == [north.id]


@pytest.mark.asyncio
async def test_resolve_null_region_regional_user_fails_closed_empty(db):
    """A regional/technician user with no `region` set must never see the whole
    fleet — `region_filter`'s fail-closed `false()` predicate applies here too.
    """
    await make_branch(db, Region.NORTH)
    await make_branch(db, Region.CENTER)
    user = await make_user(db, Role.REGIONAL_MANAGER, region=None)
    await db.commit()

    ids = await resolve_branch_ids(db, Scope(level=ScopeLevel.NATIONAL), user)
    assert ids == []


@pytest.mark.asyncio
async def test_resolve_null_region_regional_manager_default_scope_fails_closed_no_crash(db):
    """A regional manager with `region=None` and no `?scope=` resolves via
    `_role_default` to `Scope(REGION, region=None)` — this must fail CLOSED to
    an empty list (never an `AssertionError`/500, never the whole fleet).
    """
    await make_branch(db, Region.NORTH)
    await make_branch(db, Region.CENTER)
    user = await make_user(db, Role.REGIONAL_MANAGER, region=None)
    await db.commit()

    scope = parse_scope(None, user)
    assert scope == Scope(level=ScopeLevel.REGION, region=None)

    ids = await resolve_branch_ids(db, scope, user)
    assert ids == []


@pytest.mark.asyncio
async def test_resolve_mywork_only_this_technicians_open_wo_branches(db):
    my_branch = await make_branch(db, Region.CENTER)
    other_branch = await make_branch(db, Region.CENTER)
    tech = await make_user(db, Role.TECHNICIAN, region="מרכז", username="tech-mine")
    other_tech = await make_user(db, Role.TECHNICIAN, region="מרכז", username="tech-other")
    my_assignee = await make_assignee(db, user=tech)
    other_assignee = await make_assignee(db, user=other_tech)

    await make_work_order(db, my_branch, my_assignee, created_by=tech.id)
    # done work order on another branch assigned to me -> must NOT count as open
    done_branch = await make_branch(db, Region.CENTER)
    await make_work_order(
        db, done_branch, my_assignee, status=WorkOrderStatus.DONE, created_by=tech.id
    )
    # other technician's open work order -> must NOT appear in my scope
    await make_work_order(db, other_branch, other_assignee, created_by=other_tech.id)
    await db.commit()

    ids = await resolve_branch_ids(db, Scope(level=ScopeLevel.MYWORK), tech)
    assert ids == [my_branch.id]


# --- build_breadcrumb -----------------------------------------------------------


@pytest.mark.asyncio
async def test_breadcrumb_national(db):
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()
    crumbs = await build_breadcrumb(db, Scope(level=ScopeLevel.NATIONAL), user)
    assert [c.scope for c in crumbs] == ["national"]
    assert crumbs[0].label == "תמונת מצב ארצית"


@pytest.mark.asyncio
async def test_breadcrumb_mywork(db):
    user = await make_user(db, Role.TECHNICIAN, region="מרכז")
    await db.commit()
    crumbs = await build_breadcrumb(db, Scope(level=ScopeLevel.MYWORK), user)
    assert [c.scope for c in crumbs] == ["mywork"]
    assert crumbs[0].label == "העבודות שלי"


@pytest.mark.asyncio
async def test_breadcrumb_region_for_national_user_includes_national_crumb(db):
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()
    crumbs = await build_breadcrumb(db, Scope(level=ScopeLevel.REGION, region="צפון"), user)
    assert [c.scope for c in crumbs] == ["national", "region:צפון"]


@pytest.mark.asyncio
async def test_breadcrumb_region_for_regional_user_omits_national_crumb(db):
    user = await make_user(db, Role.REGIONAL_MANAGER, region="צפון")
    await db.commit()
    crumbs = await build_breadcrumb(db, Scope(level=ScopeLevel.REGION, region="צפון"), user)
    assert [c.scope for c in crumbs] == ["region:צפון"]


@pytest.mark.asyncio
async def test_breadcrumb_branch_for_national_user_full_chain(db):
    branch = await make_branch(db, Region.NORTH)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    crumbs = await build_breadcrumb(db, Scope(level=ScopeLevel.BRANCH, branch_id=branch.id), user)
    assert [c.scope for c in crumbs] == ["national", "region:צפון", f"branch:{branch.id}"]
    assert crumbs[-1].label == branch.name


@pytest.mark.asyncio
async def test_breadcrumb_branch_for_regional_user_omits_national_crumb(db):
    branch = await make_branch(db, Region.NORTH)
    user = await make_user(db, Role.REGIONAL_MANAGER, region="צפון")
    await db.commit()

    crumbs = await build_breadcrumb(db, Scope(level=ScopeLevel.BRANCH, branch_id=branch.id), user)
    assert [c.scope for c in crumbs] == ["region:צפון", f"branch:{branch.id}"]


@pytest.mark.asyncio
async def test_breadcrumb_equipment_full_chain(db):
    branch = await make_branch(db, Region.NORTH)
    eq = await make_equipment(db, branch)
    user = await make_user(db, Role.NATIONAL_MANAGER)
    await db.commit()

    crumbs = await build_breadcrumb(db, Scope(level=ScopeLevel.EQUIPMENT, equipment_id=eq.id), user)
    assert [c.scope for c in crumbs] == [
        "national",
        "region:צפון",
        f"branch:{branch.id}",
        f"equipment:{eq.id}",
    ]
    assert crumbs[-1].label == eq.label


@pytest.mark.asyncio
async def test_breadcrumb_branch_out_of_region_identical_404_to_nonexistent(db):
    """A regional manager building a breadcrumb for a branch in ANOTHER region
    must 404 identically to a nonexistent branch id — no name/region leak
    (Fix 1: `build_breadcrumb` must region-scope its lookups, not bare `db.get`).
    """
    other_region_branch = await make_branch(db, Region.CENTER)
    user = await make_user(db, Role.REGIONAL_MANAGER, region="צפון")
    await db.commit()

    with pytest.raises(HTTPException) as out_of_region:
        await build_breadcrumb(
            db, Scope(level=ScopeLevel.BRANCH, branch_id=other_region_branch.id), user
        )
    with pytest.raises(HTTPException) as nonexistent:
        await build_breadcrumb(db, Scope(level=ScopeLevel.BRANCH, branch_id=999999), user)

    assert out_of_region.value.status_code == nonexistent.value.status_code == 404
    assert out_of_region.value.detail == nonexistent.value.detail == "not_found"


@pytest.mark.asyncio
async def test_breadcrumb_equipment_out_of_region_identical_404_to_nonexistent(db):
    """Same as above but for equipment: an out-of-region equipment id must
    404 identically to a nonexistent one, never leaking its label/branch.
    """
    other_region_branch = await make_branch(db, Region.CENTER)
    other_region_eq = await make_equipment(db, other_region_branch)
    user = await make_user(db, Role.REGIONAL_MANAGER, region="צפון")
    await db.commit()

    with pytest.raises(HTTPException) as out_of_region:
        await build_breadcrumb(
            db, Scope(level=ScopeLevel.EQUIPMENT, equipment_id=other_region_eq.id), user
        )
    with pytest.raises(HTTPException) as nonexistent:
        await build_breadcrumb(db, Scope(level=ScopeLevel.EQUIPMENT, equipment_id=999999), user)

    assert out_of_region.value.status_code == nonexistent.value.status_code == 404
    assert out_of_region.value.detail == nonexistent.value.detail == "not_found"


@pytest.mark.asyncio
async def test_breadcrumb_branch_in_region_still_works_for_regional_manager(db):
    branch = await make_branch(db, Region.NORTH)
    user = await make_user(db, Role.REGIONAL_MANAGER, region="צפון")
    await db.commit()

    crumbs = await build_breadcrumb(db, Scope(level=ScopeLevel.BRANCH, branch_id=branch.id), user)
    assert [c.scope for c in crumbs] == ["region:צפון", f"branch:{branch.id}"]
    assert crumbs[-1].label == branch.name


@pytest.mark.asyncio
async def test_breadcrumb_equipment_in_region_still_works_for_regional_manager(db):
    branch = await make_branch(db, Region.NORTH)
    eq = await make_equipment(db, branch)
    user = await make_user(db, Role.REGIONAL_MANAGER, region="צפון")
    await db.commit()

    crumbs = await build_breadcrumb(
        db, Scope(level=ScopeLevel.EQUIPMENT, equipment_id=eq.id), user
    )
    assert [c.scope for c in crumbs] == ["region:צפון", f"branch:{branch.id}", f"equipment:{eq.id}"]
    assert crumbs[-1].label == eq.label
