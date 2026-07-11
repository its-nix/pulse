"""ScenarioRun model roundtrip + status enum (Plan 7 Task 1)."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, Region
from app.models.scenario import ScenarioRun, ScenarioStatus
from app.models.user import Role, User


async def make_branch(db, region: Region = Region.CENTER) -> Branch:
    branch = Branch(name=f"branch-{uuid4()}", region=region, size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.flush()
    return branch


async def make_equipment(
    db, branch: Branch, system: BuildingSystem = BuildingSystem.HVAC
) -> Equipment:
    eq = Equipment(branch_id=branch.id, system=system, kind="compressor", label="מדחס 1")
    db.add(eq)
    await db.flush()
    return eq


async def make_user(db, role: Role = Role.NATIONAL_MANAGER) -> User:
    user = User(
        username=f"user-{uuid4()}", password_hash="x", totp_secret="s",
        role=role, display_name="בדיקה",
    )
    db.add(user)
    await db.flush()
    return user


@pytest.mark.asyncio
async def test_scenario_run_roundtrip_equipment_scenario(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch)
    user = await make_user(db)
    now = datetime.now(UTC)

    run = ScenarioRun(
        storyline="bearing_wear",
        branch_id=branch.id,
        equipment_id=equipment.id,
        warp_factor=2016.0,
        params={},
        status=ScenarioStatus.ACTIVE,
        started_at=now,
        created_by=user.id,
    )
    db.add(run)
    await db.commit()

    got = (
        await db.execute(select(ScenarioRun).where(ScenarioRun.branch_id == branch.id))
    ).scalar_one()
    assert got.storyline == "bearing_wear"
    assert got.equipment_id == equipment.id
    assert got.warp_factor == 2016.0
    assert got.params == {}
    assert got.status == ScenarioStatus.ACTIVE
    assert got.started_at is not None
    assert got.recovery_at is None
    assert got.ended_at is None
    assert got.created_by == user.id


@pytest.mark.asyncio
async def test_scenario_run_roundtrip_outage_no_equipment(db):
    branch = await make_branch(db)
    user = await make_user(db)
    now = datetime.now(UTC)

    run = ScenarioRun(
        storyline="gateway_outage",
        branch_id=branch.id,
        equipment_id=None,
        warp_factor=1.0,
        params={},
        status=ScenarioStatus.ACTIVE,
        started_at=now,
        created_by=user.id,
    )
    db.add(run)
    await db.commit()

    got = (
        await db.execute(select(ScenarioRun).where(ScenarioRun.storyline == "gateway_outage"))
    ).scalar_one()
    assert got.equipment_id is None


@pytest.mark.asyncio
async def test_scenario_run_default_status_and_params(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch)
    user = await make_user(db)

    run = ScenarioRun(
        storyline="panel_overheat",
        branch_id=branch.id,
        equipment_id=equipment.id,
        warp_factor=500.0,
        created_by=user.id,
    )
    db.add(run)
    await db.commit()

    got = (
        await db.execute(select(ScenarioRun).where(ScenarioRun.storyline == "panel_overheat"))
    ).scalar_one()
    assert got.status == ScenarioStatus.ACTIVE
    assert got.params == {}


@pytest.mark.asyncio
async def test_scenario_status_all_values_roundtrip(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch)
    user = await make_user(db)

    for status in ScenarioStatus:
        run = ScenarioRun(
            storyline="hvac_waste",
            branch_id=branch.id,
            equipment_id=equipment.id,
            warp_factor=1.0,
            status=status,
            created_by=user.id,
        )
        db.add(run)
    await db.commit()

    rows = (
        await db.execute(select(ScenarioRun).where(ScenarioRun.branch_id == branch.id))
    ).scalars().all()
    assert {r.status for r in rows} == set(ScenarioStatus)
