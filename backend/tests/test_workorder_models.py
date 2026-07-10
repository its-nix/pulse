"""WorkOrder + Assignee model roundtrips, constraints, discipline mapping (Plan 6 Task 2)."""

from datetime import date, time
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.user import Role, User
from app.models.workorder import (
    DISCIPLINE_LABELS,
    SYSTEM_TO_DISCIPLINE,
    Assignee,
    AssigneeKind,
    Discipline,
    WorkOrder,
    WorkOrderStatus,
    WorkOrderType,
)


async def make_branch(db, region: Region = Region.CENTER) -> Branch:
    branch = Branch(
        name=f"branch-{uuid4()}", region=region, size=BranchSize.SMALL, address="x"
    )
    db.add(branch)
    await db.flush()
    return branch


async def make_alert(db, branch: Branch, system: BuildingSystem = BuildingSystem.HVAC) -> Alert:
    eq = Equipment(branch_id=branch.id, system=system, kind="unit", label="l")
    db.add(eq)
    await db.flush()
    point = MonitoringPoint(equipment_id=eq.id, parameter="p", unit="u", nominal=1.0)
    db.add(point)
    await db.flush()
    finding = Finding(monitoring_point_id=point.id, kind=FindingKind.RULE,
                       severity=FindingSeverity.CRITICAL)
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id, branch_id=branch.id, equipment_id=eq.id,
        severity=AlertSeverity.CRITICAL, status=AlertStatus.OPEN, title="t",
    )
    db.add(alert)
    await db.flush()
    return alert


async def make_user(db, role: Role = Role.TECHNICIAN, region: str | None = None) -> User:
    user = User(
        username=f"user-{uuid4()}", password_hash="x", totp_secret="s",
        role=role, region=region, display_name="בדיקה",
    )
    db.add(user)
    await db.flush()
    return user


# --- Discipline mapping -----------------------------------------------------


def test_discipline_labels_match_prd_hebrew_strings():
    assert DISCIPLINE_LABELS[Discipline.HVAC] == "מיזוג אוויר"
    assert DISCIPLINE_LABELS[Discipline.ELECTRICAL] == "חשמל ולוחות"
    assert DISCIPLINE_LABELS[Discipline.UPS] == "UPS וגנרטור"
    assert DISCIPLINE_LABELS[Discipline.PLUMBING] == "אינסטלציה"
    assert DISCIPLINE_LABELS[Discipline.LIGHTING_BUILDING] == "תאורה ומבנה"
    assert set(DISCIPLINE_LABELS) == set(Discipline)


def test_system_to_discipline_mapping():
    assert SYSTEM_TO_DISCIPLINE[BuildingSystem.HVAC] == Discipline.HVAC
    assert SYSTEM_TO_DISCIPLINE[BuildingSystem.ELECTRICAL] == Discipline.ELECTRICAL
    assert SYSTEM_TO_DISCIPLINE[BuildingSystem.UPS] == Discipline.UPS
    assert SYSTEM_TO_DISCIPLINE[BuildingSystem.ENVIRONMENT] == Discipline.PLUMBING
    # lighting_building has no BuildingSystem source (manual works only)
    assert Discipline.LIGHTING_BUILDING not in SYSTEM_TO_DISCIPLINE.values()
    assert len(SYSTEM_TO_DISCIPLINE) == len(BuildingSystem)


# --- Assignee ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_assignee_roundtrip_contractor(db):
    a = Assignee(
        name="קבלן בדיקה", kind=AssigneeKind.CONTRACTOR,
        disciplines=[Discipline.HVAC.value, Discipline.ELECTRICAL.value],
        regions=[Region.NORTH.value, Region.CENTER.value],
    )
    db.add(a)
    await db.commit()

    got = (await db.execute(select(Assignee).where(Assignee.name == "קבלן בדיקה"))).scalar_one()
    assert got.kind == AssigneeKind.CONTRACTOR
    assert got.disciplines == ["hvac", "electrical"]
    assert got.regions == [Region.NORTH.value, Region.CENTER.value]
    assert got.user_id is None


@pytest.mark.asyncio
async def test_assignee_roundtrip_technician_linked_to_user(db):
    user = await make_user(db, role=Role.TECHNICIAN, region=Region.SOUTH.value)
    a = Assignee(
        name="טכנאי בדיקה", kind=AssigneeKind.TECHNICIAN,
        disciplines=[Discipline.UPS.value], regions=[Region.SOUTH.value],
        user_id=user.id,
    )
    db.add(a)
    await db.commit()

    got = (await db.execute(select(Assignee).where(Assignee.name == "טכנאי בדיקה"))).scalar_one()
    assert got.kind == AssigneeKind.TECHNICIAN
    assert got.user_id == user.id


# --- WorkOrder -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_work_order_roundtrip_manual_planned(db):
    branch = await make_branch(db)
    creator = await make_user(db, role=Role.REGIONAL_MANAGER, region=Region.CENTER.value)
    assignee = Assignee(
        name="קבלן א", kind=AssigneeKind.CONTRACTOR,
        disciplines=[Discipline.LIGHTING_BUILDING.value], regions=[Region.CENTER.value],
    )
    db.add(assignee)
    await db.flush()

    wo = WorkOrder(
        branch_id=branch.id, day=date(2026, 7, 15),
        discipline=Discipline.LIGHTING_BUILDING, type=WorkOrderType.PREVENTIVE,
        status=WorkOrderStatus.PLANNED,
        window_start=time(8, 0), window_end=time(10, 0), duration_est_min=120,
        assignee_id=assignee.id, supervisor="מפקח בדיקה",
        created_by=creator.id,
    )
    db.add(wo)
    await db.commit()

    got = (await db.execute(select(WorkOrder).where(WorkOrder.branch_id == branch.id))
           ).scalar_one()
    assert got.discipline == Discipline.LIGHTING_BUILDING
    assert got.type == WorkOrderType.PREVENTIVE
    assert got.status == WorkOrderStatus.PLANNED
    assert got.window_start == time(8, 0)
    assert got.window_end == time(10, 0)
    assert got.duration_est_min == 120
    assert got.assignee_id == assignee.id
    assert got.supervisor == "מפקח בדיקה"
    assert got.execution_notes is None
    assert got.alert_id is None
    assert got.created_by == creator.id
    assert got.created_at is not None
    assert got.closed_at is None


@pytest.mark.asyncio
async def test_work_order_ai_type_linked_to_alert_and_closed(db):
    branch = await make_branch(db)
    alert = await make_alert(db, branch, system=BuildingSystem.HVAC)
    creator = await make_user(db, role=Role.NATIONAL_MANAGER)
    assignee = Assignee(
        name="קבלן ב", kind=AssigneeKind.CONTRACTOR,
        disciplines=[Discipline.HVAC.value], regions=[Region.CENTER.value],
    )
    db.add(assignee)
    await db.flush()

    wo = WorkOrder(
        branch_id=branch.id, day=date(2026, 7, 15),
        discipline=Discipline.HVAC, type=WorkOrderType.AI, status=WorkOrderStatus.DONE,
        window_start=time(9, 0), window_end=time(11, 0), duration_est_min=90,
        assignee_id=assignee.id, execution_notes="בוצע תיקון",
        alert_id=alert.id, created_by=creator.id,
    )
    db.add(wo)
    await db.commit()

    got = (await db.execute(select(WorkOrder).where(WorkOrder.alert_id == alert.id))
           ).scalar_one()
    assert got.type == WorkOrderType.AI
    assert got.execution_notes == "בוצע תיקון"


@pytest.mark.asyncio
async def test_work_order_alert_id_is_unique(db):
    branch = await make_branch(db)
    alert = await make_alert(db, branch)
    creator = await make_user(db, role=Role.NATIONAL_MANAGER)
    assignee = Assignee(
        name="קבלן ג", kind=AssigneeKind.CONTRACTOR,
        disciplines=[Discipline.HVAC.value], regions=[Region.CENTER.value],
    )
    db.add(assignee)
    await db.flush()

    db.add(WorkOrder(
        branch_id=branch.id, day=date(2026, 7, 15), discipline=Discipline.HVAC,
        type=WorkOrderType.AI, window_start=time(9, 0), window_end=time(10, 0),
        duration_est_min=60, assignee_id=assignee.id, alert_id=alert.id,
        created_by=creator.id,
    ))
    await db.commit()

    db.add(WorkOrder(
        branch_id=branch.id, day=date(2026, 7, 16), discipline=Discipline.HVAC,
        type=WorkOrderType.AI, window_start=time(9, 0), window_end=time(10, 0),
        duration_est_min=60, assignee_id=assignee.id, alert_id=alert.id,
        created_by=creator.id,
    ))
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()


@pytest.mark.asyncio
async def test_work_order_day_strip_query_uses_branch_and_day(db):
    branch = await make_branch(db)
    creator = await make_user(db, role=Role.NATIONAL_MANAGER)
    assignee = Assignee(
        name="קבלן ד", kind=AssigneeKind.CONTRACTOR,
        disciplines=[Discipline.ELECTRICAL.value], regions=[Region.CENTER.value],
    )
    db.add(assignee)
    await db.flush()

    for day, count in [(date(2026, 7, 10), 2), (date(2026, 7, 11), 1)]:
        for _ in range(count):
            db.add(WorkOrder(
                branch_id=branch.id, day=day, discipline=Discipline.ELECTRICAL,
                type=WorkOrderType.PREVENTIVE, window_start=time(8, 0), window_end=time(9, 0),
                duration_est_min=60, assignee_id=assignee.id, created_by=creator.id,
            ))
    await db.commit()

    stmt = select(WorkOrder).where(
        WorkOrder.branch_id == branch.id, WorkOrder.day == date(2026, 7, 10)
    )
    rows = (await db.execute(stmt)).scalars().all()
    assert len(rows) == 2
