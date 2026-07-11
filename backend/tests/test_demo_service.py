"""Demo scenario service: trigger/abort/recover lifecycle, validations, audit (Plan 7 Task 1)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.demo import service
from app.models.audit import AuditLog
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, Region
from app.models.scenario import ScenarioStatus
from app.models.user import Role, User


async def make_branch(db, region: Region = Region.CENTER) -> Branch:
    branch = Branch(name=f"branch-{uuid4()}", region=region, size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.flush()
    return branch


async def make_equipment(
    db, branch: Branch, system: BuildingSystem = BuildingSystem.HVAC, baseline: dict | None = None
) -> Equipment:
    eq = Equipment(
        branch_id=branch.id, system=system, kind="compressor", label="מדחס 1",
        baseline=baseline or {},
    )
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


NOW = datetime.now(UTC)


# --- trigger: happy paths ---------------------------------------------------


@pytest.mark.asyncio
async def test_trigger_equipment_scenario_tags_warp_and_audits(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    user = await make_user(db)

    run = await service.trigger(
        db,
        storyline_key="bearing_wear",
        branch_id=branch.id,
        equipment_id=equipment.id,
        warp_factor=2016.0,
        created_by=user.id,
        now=NOW,
    )

    assert run.id is not None
    assert run.status == ScenarioStatus.ACTIVE
    assert run.started_at == NOW
    assert run.warp_factor == 2016.0

    await db.refresh(equipment)
    assert equipment.baseline["warp"] == 2016.0

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "scenario_triggered"))
    ).scalar_one()
    assert audit.actor == user.username
    assert audit.details["scenario_run_id"] == run.id
    assert audit.details["storyline"] == "bearing_wear"


@pytest.mark.asyncio
async def test_trigger_preserves_existing_baseline_keys(db):
    branch = await make_branch(db)
    equipment = await make_equipment(
        db, branch, system=BuildingSystem.UPS, baseline={"ups_impedance_baseline": 8.5}
    )
    user = await make_user(db)

    await service.trigger(
        db,
        storyline_key="ups_aging",
        branch_id=branch.id,
        equipment_id=equipment.id,
        warp_factor=500.0,
        created_by=user.id,
        now=NOW,
    )

    await db.refresh(equipment)
    assert equipment.baseline["ups_impedance_baseline"] == 8.5
    assert equipment.baseline["warp"] == 500.0


@pytest.mark.asyncio
async def test_trigger_outage_scenario_no_equipment_tagging(db):
    branch = await make_branch(db)
    user = await make_user(db)

    run = await service.trigger(
        db,
        storyline_key="gateway_outage",
        branch_id=branch.id,
        equipment_id=None,
        warp_factor=1.0,
        created_by=user.id,
        now=NOW,
    )

    assert run.equipment_id is None
    assert run.status == ScenarioStatus.ACTIVE


@pytest.mark.asyncio
async def test_trigger_comms_cooling_flood_variant_stores_params(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.ENVIRONMENT)
    user = await make_user(db)

    run = await service.trigger(
        db,
        storyline_key="comms_cooling",
        branch_id=branch.id,
        equipment_id=equipment.id,
        warp_factor=100.0,
        created_by=user.id,
        now=NOW,
        params={"flood": True},
    )

    assert run.params == {"flood": True}


# --- trigger: validation errors --------------------------------------------


@pytest.mark.asyncio
async def test_trigger_unknown_storyline_raises_validation_error(db):
    branch = await make_branch(db)
    user = await make_user(db)
    with pytest.raises(service.ScenarioValidationError):
        await service.trigger(
            db, storyline_key="not_a_storyline", branch_id=branch.id,
            equipment_id=None, warp_factor=1.0, created_by=user.id, now=NOW,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("warp_factor", [0.5, 0.999, 10000.01, 50000.0])
async def test_trigger_warp_factor_out_of_range_raises(db, warp_factor):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    user = await make_user(db)
    with pytest.raises(service.ScenarioValidationError):
        await service.trigger(
            db, storyline_key="bearing_wear", branch_id=branch.id,
            equipment_id=equipment.id, warp_factor=warp_factor,
            created_by=user.id, now=NOW,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("warp_factor", [1.0, 10000.0, 2016.0])
async def test_trigger_warp_factor_boundary_values_succeed(db, warp_factor):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    user = await make_user(db)
    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=warp_factor,
        created_by=user.id, now=NOW,
    )
    assert run.warp_factor == warp_factor


@pytest.mark.asyncio
async def test_trigger_branch_not_found_raises(db):
    user = await make_user(db)
    with pytest.raises(service.ScenarioValidationError):
        await service.trigger(
            db, storyline_key="bearing_wear", branch_id=999_999,
            equipment_id=None, warp_factor=1.0, created_by=user.id, now=NOW,
        )


@pytest.mark.asyncio
async def test_trigger_equipment_required_for_non_outage(db):
    branch = await make_branch(db)
    user = await make_user(db)
    with pytest.raises(service.ScenarioValidationError):
        await service.trigger(
            db, storyline_key="bearing_wear", branch_id=branch.id,
            equipment_id=None, warp_factor=1.0, created_by=user.id, now=NOW,
        )


@pytest.mark.asyncio
async def test_trigger_equipment_not_found_raises(db):
    branch = await make_branch(db)
    user = await make_user(db)
    with pytest.raises(service.ScenarioValidationError):
        await service.trigger(
            db, storyline_key="bearing_wear", branch_id=branch.id,
            equipment_id=999_999, warp_factor=1.0, created_by=user.id, now=NOW,
        )


@pytest.mark.asyncio
async def test_trigger_equipment_not_in_branch_raises(db):
    branch_a = await make_branch(db)
    branch_b = await make_branch(db)
    equipment = await make_equipment(db, branch_b, system=BuildingSystem.HVAC)
    user = await make_user(db)
    with pytest.raises(service.ScenarioValidationError):
        await service.trigger(
            db, storyline_key="bearing_wear", branch_id=branch_a.id,
            equipment_id=equipment.id, warp_factor=1.0, created_by=user.id, now=NOW,
        )


@pytest.mark.asyncio
async def test_trigger_equipment_system_mismatch_raises(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.ELECTRICAL)
    user = await make_user(db)
    with pytest.raises(service.ScenarioValidationError):
        await service.trigger(
            db, storyline_key="bearing_wear", branch_id=branch.id,  # HVAC storyline
            equipment_id=equipment.id, warp_factor=1.0, created_by=user.id, now=NOW,
        )


@pytest.mark.asyncio
async def test_trigger_outage_storyline_rejects_equipment_id(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    user = await make_user(db)
    with pytest.raises(service.ScenarioValidationError):
        await service.trigger(
            db, storyline_key="gateway_outage", branch_id=branch.id,
            equipment_id=equipment.id, warp_factor=1.0, created_by=user.id, now=NOW,
        )


# --- trigger: conflicts -----------------------------------------------------


@pytest.mark.asyncio
async def test_trigger_conflicts_with_active_run_on_same_equipment(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    user = await make_user(db)

    await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=100.0, created_by=user.id, now=NOW,
    )
    with pytest.raises(service.ScenarioConflictError):
        await service.trigger(
            db, storyline_key="bearing_wear", branch_id=branch.id,
            equipment_id=equipment.id, warp_factor=200.0, created_by=user.id, now=NOW,
        )


@pytest.mark.asyncio
async def test_trigger_conflicts_with_recovering_run_on_same_equipment(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    user = await make_user(db)

    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=100.0, created_by=user.id, now=NOW,
    )
    await service.abort(db, run, now=NOW + timedelta(minutes=1))

    with pytest.raises(service.ScenarioConflictError):
        await service.trigger(
            db, storyline_key="bearing_wear", branch_id=branch.id,
            equipment_id=equipment.id, warp_factor=200.0, created_by=user.id, now=NOW,
        )


@pytest.mark.asyncio
async def test_trigger_different_equipment_does_not_conflict(db):
    branch = await make_branch(db)
    eq1 = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    eq2 = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    user = await make_user(db)

    await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=eq1.id, warp_factor=100.0, created_by=user.id, now=NOW,
    )
    run2 = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=eq2.id, warp_factor=100.0, created_by=user.id, now=NOW,
    )
    assert run2.id is not None


@pytest.mark.asyncio
async def test_trigger_outage_conflicts_with_active_outage_same_branch(db):
    branch = await make_branch(db)
    user = await make_user(db)

    await service.trigger(
        db, storyline_key="gateway_outage", branch_id=branch.id,
        equipment_id=None, warp_factor=1.0, created_by=user.id, now=NOW,
    )
    with pytest.raises(service.ScenarioConflictError):
        await service.trigger(
            db, storyline_key="gateway_outage", branch_id=branch.id,
            equipment_id=None, warp_factor=1.0, created_by=user.id, now=NOW,
        )


@pytest.mark.asyncio
async def test_trigger_outage_does_not_conflict_with_equipment_scenario_same_branch(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    user = await make_user(db)

    await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=100.0, created_by=user.id, now=NOW,
    )
    run = await service.trigger(
        db, storyline_key="gateway_outage", branch_id=branch.id,
        equipment_id=None, warp_factor=1.0, created_by=user.id, now=NOW,
    )
    assert run.id is not None


# --- abort / complete_recovery lifecycle ------------------------------------


@pytest.mark.asyncio
async def test_full_lifecycle_manual_abort_then_recovery_completes_as_aborted(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    user = await make_user(db)

    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=2016.0, created_by=user.id, now=NOW,
    )
    await db.refresh(equipment)
    assert equipment.baseline["warp"] == 2016.0

    aborted_at = NOW + timedelta(minutes=1)
    run = await service.abort(db, run, now=aborted_at)
    assert run.status == ScenarioStatus.RECOVERING
    assert run.recovery_at == aborted_at
    assert run.params["aborted"] is True

    abort_audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "scenario_aborted"))
    ).scalar_one()
    assert abort_audit.details["scenario_run_id"] == run.id

    completed_at = aborted_at + timedelta(hours=1)
    run = await service.complete_recovery(db, run, now=completed_at)
    assert run.status == ScenarioStatus.ABORTED
    assert run.ended_at == completed_at

    await db.refresh(equipment)
    assert "warp" not in equipment.baseline

    recovery_audit = (
        await db.execute(
            select(AuditLog).where(AuditLog.action == "scenario_recovery_completed")
        )
    ).scalar_one()
    assert recovery_audit.details["status"] == "aborted"


@pytest.mark.asyncio
async def test_recovery_without_prior_abort_completes_as_completed(db):
    """Simulates Task 2's own auto-recovery path (RECOVERING set outside abort())."""
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    user = await make_user(db)

    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=2016.0, created_by=user.id, now=NOW,
    )
    run.status = ScenarioStatus.RECOVERING
    run.recovery_at = NOW + timedelta(minutes=1)
    await db.commit()

    run = await service.complete_recovery(db, run, now=NOW + timedelta(hours=1))
    assert run.status == ScenarioStatus.COMPLETED

    await db.refresh(equipment)
    assert "warp" not in equipment.baseline


@pytest.mark.asyncio
async def test_complete_recovery_outage_run_has_no_equipment_to_untag(db):
    branch = await make_branch(db)
    user = await make_user(db)

    run = await service.trigger(
        db, storyline_key="gateway_outage", branch_id=branch.id,
        equipment_id=None, warp_factor=1.0, created_by=user.id, now=NOW,
    )
    run = await service.abort(db, run, now=NOW + timedelta(minutes=1))
    run = await service.complete_recovery(db, run, now=NOW + timedelta(hours=1))
    assert run.status == ScenarioStatus.ABORTED


@pytest.mark.asyncio
async def test_abort_non_active_run_raises(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    user = await make_user(db)

    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=100.0, created_by=user.id, now=NOW,
    )
    await service.abort(db, run, now=NOW + timedelta(minutes=1))
    with pytest.raises(service.ScenarioValidationError):
        await service.abort(db, run, now=NOW + timedelta(minutes=2))


@pytest.mark.asyncio
async def test_complete_recovery_non_recovering_run_raises(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    user = await make_user(db)

    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=100.0, created_by=user.id, now=NOW,
    )
    with pytest.raises(service.ScenarioValidationError):
        await service.complete_recovery(db, run, now=NOW + timedelta(minutes=1))


# --- active_runs -------------------------------------------------------------


@pytest.mark.asyncio
async def test_active_runs_returns_active_and_recovering_only(db):
    branch = await make_branch(db)
    eq1 = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    eq2 = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    eq3 = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    user = await make_user(db)

    active_run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=eq1.id, warp_factor=100.0, created_by=user.id, now=NOW,
    )
    recovering_run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=eq2.id, warp_factor=100.0, created_by=user.id, now=NOW,
    )
    recovering_run = await service.abort(db, recovering_run, now=NOW + timedelta(minutes=1))

    completed_run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=eq3.id, warp_factor=100.0, created_by=user.id, now=NOW,
    )
    completed_run = await service.abort(db, completed_run, now=NOW + timedelta(minutes=1))
    completed_run = await service.complete_recovery(db, completed_run, now=NOW + timedelta(hours=1))

    runs = await service.active_runs(db)
    run_ids = {r.id for r in runs}
    assert active_run.id in run_ids
    assert recovering_run.id in run_ids
    assert completed_run.id not in run_ids
    assert len(runs) == 2
