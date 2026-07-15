"""Aggregate-scope fleet-snapshot tests (situation view density win).

Exercises `build_snapshot` directly against the `db` fixture with local
`make_*` factories, mirroring `test_situation_rail.py`'s convention (not
through the HTTP client). The binding property under test is the anti-leak
contract: EVERYTHING the snapshot reports is computed only over the supplied
`branch_ids`, so a regional manager's snapshot never counts, breaks down, or
lists activity from another region.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.api.situation_models import ScopeLevel
from app.core.security import hash_password, new_totp_secret
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.user import Role, User
from app.situation.scope import Scope
from app.situation.snapshot import build_snapshot

# --- local factories -----------------------------------------------------------


async def make_branch(
    db, region: Region = Region.CENTER, size: BranchSize = BranchSize.SMALL, *, online: bool = True
) -> Branch:
    branch = Branch(
        name=f"branch-{uuid4()}-{region}",
        region=region,
        size=size,
        address="x",
        gateway_online=online,
    )
    db.add(branch)
    await db.flush()
    return branch


async def make_equipment(
    db, branch: Branch, system: BuildingSystem = BuildingSystem.HVAC
) -> Equipment:
    eq = Equipment(branch_id=branch.id, system=system, kind="compressor", label="מדחס", baseline={})
    db.add(eq)
    await db.flush()
    return eq


async def make_point(db, equipment: Equipment) -> MonitoringPoint:
    point = MonitoringPoint(equipment_id=equipment.id, parameter="p", unit="u", nominal=1.0)
    db.add(point)
    await db.flush()
    return point


async def add_finding(db, equipment: Equipment, severity: FindingSeverity) -> Finding:
    point = await make_point(db, equipment)
    finding = Finding(
        monitoring_point_id=point.id, kind=FindingKind.RULE, severity=severity, details={}
    )
    db.add(finding)
    await db.flush()
    return finding


async def add_alert(
    db,
    branch: Branch,
    equipment: Equipment,
    *,
    severity: AlertSeverity = AlertSeverity.CRITICAL,
    title: str = "התראה",
    opened_at: datetime | None = None,
) -> Alert:
    finding = await add_finding(db, equipment, FindingSeverity.CRITICAL)
    alert = Alert(
        finding_id=finding.id,
        branch_id=branch.id,
        equipment_id=equipment.id,
        severity=severity,
        status=AlertStatus.OPEN,
        title=title,
        opened_at=opened_at or datetime.now(UTC),
    )
    db.add(alert)
    await db.flush()
    return alert


async def make_user(db, role: Role = Role.NATIONAL_MANAGER, region: str | None = None) -> User:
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


async def make_critical_hvac(db, branch: Branch, count: int) -> None:
    eq = await make_equipment(db, branch)
    for _ in range(count):
        await add_finding(db, eq, FindingSeverity.CRITICAL)


# --- band distribution ----------------------------------------------------------


@pytest.mark.asyncio
async def test_band_distribution_sums_to_branch_count(db):
    green = await make_branch(db)
    orange = await make_branch(db)
    red = await make_branch(db)
    await make_critical_hvac(db, orange, 2)  # -> 79.0 orange
    await make_critical_hvac(db, red, 3)  # -> 68.5 red
    user = await make_user(db)
    await db.commit()

    branch_ids = [green.id, orange.id, red.id]
    snap = await build_snapshot(db, Scope(level=ScopeLevel.NATIONAL), branch_ids, user)

    assert snap is not None
    d = snap.band_distribution
    assert (d.green, d.orange, d.red) == (1, 1, 1)
    assert d.green + d.orange + d.red == len(branch_ids)


# --- leaf scope -> None ---------------------------------------------------------


@pytest.mark.asyncio
async def test_leaf_scope_snapshot_is_none(db):
    branch = await make_branch(db)
    user = await make_user(db)
    await db.commit()

    snap = await build_snapshot(
        db, Scope(level=ScopeLevel.BRANCH, branch_id=branch.id), [branch.id], user
    )
    assert snap is None


@pytest.mark.asyncio
async def test_mywork_scope_snapshot_is_none(db):
    branch = await make_branch(db)
    tech = await make_user(db, Role.TECHNICIAN, region="מרכז")
    await db.commit()

    snap = await build_snapshot(db, Scope(level=ScopeLevel.MYWORK), [branch.id], tech)
    assert snap is None


# --- national breakdown by region -----------------------------------------------


@pytest.mark.asyncio
async def test_national_breakdown_by_region_with_counts(db):
    north1 = await make_branch(db, Region.NORTH)
    north2 = await make_branch(db, Region.NORTH)
    center = await make_branch(db, Region.CENTER)
    user = await make_user(db)
    await db.commit()

    branch_ids = [north1.id, north2.id, center.id]
    snap = await build_snapshot(db, Scope(level=ScopeLevel.NATIONAL), branch_ids, user)

    assert snap is not None
    assert snap.breakdown_title == "פירוק לפי אזור"
    by_label = {r.label: r for r in snap.breakdown}
    assert by_label[Region.NORTH.value].count == 2
    assert by_label[Region.CENTER.value].count == 1
    assert all(r.band in {"green", "orange", "red"} for r in snap.breakdown)


# --- region breakdown by system -------------------------------------------------


@pytest.mark.asyncio
async def test_region_breakdown_by_system(db):
    b1 = await make_branch(db, Region.NORTH)
    b2 = await make_branch(db, Region.NORTH)
    hvac = await make_equipment(db, b1, BuildingSystem.HVAC)
    await add_finding(db, hvac, FindingSeverity.CRITICAL)
    await add_finding(db, hvac, FindingSeverity.WARNING)
    user = await make_user(db)
    await db.commit()

    snap = await build_snapshot(
        db, Scope(level=ScopeLevel.REGION, region="צפון"), [b1.id, b2.id], user
    )

    assert snap is not None
    assert snap.breakdown_title == "פירוק לפי מערכת"
    assert len(snap.breakdown) == len(list(BuildingSystem))
    hvac_row = next(r for r in snap.breakdown if r.label == "מיזוג אוויר")
    assert hvac_row.count == 2  # 1 critical + 1 warning across the region


# --- recent activity scoped to branch_ids (anti-leak) ---------------------------


@pytest.mark.asyncio
async def test_recent_activity_scoped_to_branch_ids_excludes_other_region(db):
    in_north = await make_branch(db, Region.NORTH)
    out_center = await make_branch(db, Region.CENTER)
    eq_in = await make_equipment(db, in_north)
    eq_out = await make_equipment(db, out_center)
    await add_alert(db, in_north, eq_in, title="תקלה בצפון")
    await add_alert(db, out_center, eq_out, title="תקלה במרכז")
    # a regional (north) manager whose resolved branch_ids exclude the center branch
    user = await make_user(db, Role.REGIONAL_MANAGER, region=Region.NORTH.value)
    await db.commit()

    snap = await build_snapshot(
        db, Scope(level=ScopeLevel.REGION, region="צפון"), [in_north.id], user
    )

    assert snap is not None
    titles = {a.title for a in snap.recent_activity}
    assert "תקלה בצפון" in titles
    assert "תקלה במרכז" not in titles  # never leaks the out-of-region alert


@pytest.mark.asyncio
async def test_recent_activity_newest_first_capped_at_six(db):
    branch = await make_branch(db)
    eq = await make_equipment(db, branch)
    now = datetime.now(UTC)
    for i in range(8):
        await add_alert(
            db, branch, eq, title=f"alert-{i}", opened_at=now - timedelta(hours=i)
        )
    user = await make_user(db)
    await db.commit()

    snap = await build_snapshot(db, Scope(level=ScopeLevel.NATIONAL), [branch.id], user)

    assert snap is not None
    assert len(snap.recent_activity) == 6
    # newest (smallest hours offset) first
    assert snap.recent_activity[0].title == "alert-0"
    assert snap.recent_activity[0].kind == "קריטי"
    assert snap.recent_activity[0].when_label == "הרגע"


# --- coverage -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_coverage_totals_scoped_to_branch_ids(db):
    b1 = await make_branch(db, online=True)
    b2 = await make_branch(db, online=False)
    out = await make_branch(db, online=True)
    eq1 = await make_equipment(db, b1)
    await make_point(db, eq1)
    await make_point(db, eq1)
    eq_out = await make_equipment(db, out)
    await make_point(db, eq_out)  # must not be counted
    user = await make_user(db)
    await db.commit()

    snap = await build_snapshot(db, Scope(level=ScopeLevel.NATIONAL), [b1.id, b2.id], user)

    assert snap is not None
    assert snap.coverage.branches == 2
    assert snap.coverage.monitoring_points == 2  # only b1's two points, never out's
    assert snap.coverage.gateways_online == 1  # only b1 is online


# --- empty scope ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_empty_branch_ids_snapshot_all_zeroed(db):
    user = await make_user(db, Role.REGIONAL_MANAGER, region=Region.SOUTH.value)
    await db.commit()

    snap = await build_snapshot(db, Scope(level=ScopeLevel.REGION, region="שפלה ודרום"), [], user)

    assert snap is not None
    d = snap.band_distribution
    assert (d.green, d.orange, d.red) == (0, 0, 0)
    assert snap.breakdown == []
    assert snap.recent_activity == []
    assert snap.coverage.branches == 0
