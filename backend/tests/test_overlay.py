"""Scenario overlay: composition math + `load_active_runs` (Plan 7 Task 2)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.demo.storylines import curve
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, Region
from app.models.scenario import ScenarioRun, ScenarioStatus
from app.models.user import Role, User
from app.simulator import overlay

NOW = datetime(2026, 7, 10, 12, 0, tzinfo=UTC)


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


async def make_user(db) -> User:
    user = User(
        username=f"user-{uuid4()}", password_hash="x", totp_secret="s",
        role=Role.NATIONAL_MANAGER, display_name="בדיקה",
    )
    db.add(user)
    await db.flush()
    return user


def make_run(
    *,
    storyline: str = "bearing_wear",
    branch_id: int = 1,
    equipment_id: int | None = 1,
    warp_factor: float = 1.0,
    started_at: datetime = NOW,
    status: ScenarioStatus = ScenarioStatus.ACTIVE,
    recovery_at: datetime | None = None,
    params: dict | None = None,
) -> ScenarioRun:
    return ScenarioRun(
        id=1,
        storyline=storyline,
        branch_id=branch_id,
        equipment_id=equipment_id,
        warp_factor=warp_factor,
        params=params or {},
        status=status,
        started_at=started_at,
        recovery_at=recovery_at,
        created_by=1,
    )


# --- scenario_value: pure math -----------------------------------------------


def test_no_run_passes_base_value_through():
    result = overlay.scenario_value(
        equipment_id=42, parameter="vibration_rms", base_value=2.3,
        point_nominal=2.2, now=NOW, runs_by_equipment={},
    )
    assert result == 2.3


def test_active_run_adds_curve_delta_at_warped_elapsed():
    warp = 2016.0
    started_at = NOW
    now = NOW + timedelta(seconds=100)  # real elapsed 100s
    run = make_run(equipment_id=7, warp_factor=warp, started_at=started_at)

    result = overlay.scenario_value(
        equipment_id=7, parameter="vibration_rms", base_value=2.2,
        point_nominal=2.2, now=now, runs_by_equipment={7: run},
    )

    simulated_elapsed_s = 100 * warp
    expected_delta = curve("bearing_wear", "vibration_rms", 2.2, simulated_elapsed_s, {})
    assert result == pytest.approx(2.2 + expected_delta)
    assert expected_delta > 0  # sanity: the ramp actually moved


def test_active_run_other_equipment_ids_unaffected():
    run = make_run(equipment_id=7)
    result = overlay.scenario_value(
        equipment_id=999, parameter="vibration_rms", base_value=2.2,
        point_nominal=2.2, now=NOW, runs_by_equipment={7: run},
    )
    assert result == 2.2


def test_recovering_run_has_no_value_jump_at_recovery_instant():
    """Continuity: evaluating RECOVERING at now==recovery_at (0 recovery elapsed)
    must reproduce exactly the delta the ACTIVE branch had an instant before."""
    warp = 2016.0
    started_at = NOW
    recovery_at = NOW + timedelta(seconds=500)
    run_active = make_run(equipment_id=7, warp_factor=warp, started_at=started_at)
    run_recovering = make_run(
        equipment_id=7, warp_factor=warp, started_at=started_at,
        status=ScenarioStatus.RECOVERING, recovery_at=recovery_at,
    )

    value_just_before = overlay.scenario_value(
        equipment_id=7, parameter="vibration_rms", base_value=2.2,
        point_nominal=2.2, now=recovery_at, runs_by_equipment={7: run_active},
    )
    value_at_recovery_start = overlay.scenario_value(
        equipment_id=7, parameter="vibration_rms", base_value=2.2,
        point_nominal=2.2, now=recovery_at, runs_by_equipment={7: run_recovering},
    )

    assert value_at_recovery_start == pytest.approx(value_just_before)


def test_recovering_run_decays_toward_base_value():
    warp = 2016.0
    started_at = NOW
    recovery_at = NOW + timedelta(seconds=500)
    run = make_run(
        equipment_id=7, warp_factor=warp, started_at=started_at,
        status=ScenarioStatus.RECOVERING, recovery_at=recovery_at,
    )

    at_start = overlay.scenario_value(
        equipment_id=7, parameter="vibration_rms", base_value=2.2,
        point_nominal=2.2, now=recovery_at, runs_by_equipment={7: run},
    )
    # One simulated recovery half-life later (3600s simulated / warp = real seconds)
    half_life_real_s = 3600.0 / warp
    later = overlay.scenario_value(
        equipment_id=7, parameter="vibration_rms", base_value=2.2,
        point_nominal=2.2, now=recovery_at + timedelta(seconds=half_life_real_s),
        runs_by_equipment={7: run},
    )
    much_later = overlay.scenario_value(
        equipment_id=7, parameter="vibration_rms", base_value=2.2,
        point_nominal=2.2, now=recovery_at + timedelta(seconds=half_life_real_s * 20),
        runs_by_equipment={7: run},
    )

    assert later < at_start
    assert much_later == pytest.approx(2.2, abs=1e-4)  # fully decayed back to base


def test_ups_aging_uses_equipment_tracked_baseline_not_point_nominal():
    run = make_run(storyline="ups_aging", equipment_id=7, warp_factor=1.0, started_at=NOW)
    now = NOW + timedelta(seconds=1000)

    result_default_baseline = overlay.scenario_value(
        equipment_id=7, parameter="ups_impedance", base_value=8.0,
        point_nominal=8.0, now=now, runs_by_equipment={7: run},
        equipment_baseline=None,
    )
    result_tuned_baseline = overlay.scenario_value(
        equipment_id=7, parameter="ups_impedance", base_value=8.0,
        point_nominal=8.0, now=now, runs_by_equipment={7: run},
        equipment_baseline={"ups_impedance_baseline": 20.0},
    )

    assert result_default_baseline != result_tuned_baseline
    # Delta scales with the tuned baseline (0.30 * frac), so a much larger
    # tracked baseline produces a much larger delta.
    assert (result_tuned_baseline - 8.0) > (result_default_baseline - 8.0)


def test_hvac_runtime_composed_value_clamped_to_one():
    """On-hours composition (base already ~0.9) plus hvac_waste's delta must
    clamp at 1.0, not run past it (module docstring's mandatory contract)."""
    run = make_run(storyline="hvac_waste", equipment_id=7, warp_factor=1.0, started_at=NOW)
    now = NOW + timedelta(seconds=1)

    result = overlay.scenario_value(
        equipment_id=7, parameter="hvac_runtime", base_value=0.9,
        point_nominal=0.1, now=now, runs_by_equipment={7: run},
    )
    assert result == 1.0


def test_hvac_runtime_off_hours_composition_stays_at_one_no_clamp_needed():
    run = make_run(storyline="hvac_waste", equipment_id=7, warp_factor=1.0, started_at=NOW)
    now = NOW + timedelta(seconds=1)
    result = overlay.scenario_value(
        equipment_id=7, parameter="hvac_runtime", base_value=0.1,
        point_nominal=0.1, now=now, runs_by_equipment={7: run},
    )
    assert result == pytest.approx(1.0)


def test_hvac_runtime_clamp_does_not_affect_other_parameters():
    run = make_run(storyline="bearing_wear", equipment_id=7, warp_factor=1.0, started_at=NOW)
    now = NOW + timedelta(seconds=5 * 86400)  # well past crossing, no clamp table entry
    result = overlay.scenario_value(
        equipment_id=7, parameter="vibration_rms", base_value=2.2,
        point_nominal=2.2, now=now, runs_by_equipment={7: run},
    )
    expected_delta = curve("bearing_wear", "vibration_rms", 2.2, 5 * 86400, {})
    assert result == pytest.approx(2.2 + expected_delta)
    assert result > 1.0  # nowhere near the hvac clamp range — confirms it wasn't applied


def test_recovery_progress_zero_for_non_recovering_run():
    run = make_run(status=ScenarioStatus.ACTIVE)
    assert overlay.recovery_progress(run, "vibration_rms", 2.2, NOW) == 0.0


# --- load_active_runs (DB) ---------------------------------------------------


@pytest.mark.asyncio
async def test_load_active_runs_splits_equipment_and_outage(db):
    from app.demo import service

    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    user = await make_user(db)

    eq_run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=100.0, created_by=user.id, now=NOW,
    )
    outage_branch = await make_branch(db)
    await service.trigger(
        db, storyline_key="gateway_outage", branch_id=outage_branch.id,
        equipment_id=None, warp_factor=1.0, created_by=user.id, now=NOW,
    )

    runs_by_equipment, outage_branch_ids = await overlay.load_active_runs(db)

    assert set(runs_by_equipment.keys()) == {equipment.id}
    assert runs_by_equipment[equipment.id].id == eq_run.id
    assert outage_branch_ids == {outage_branch.id}


@pytest.mark.asyncio
async def test_load_active_runs_excludes_completed_and_aborted(db):
    from app.demo import service

    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    user = await make_user(db)

    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=100.0, created_by=user.id, now=NOW,
    )
    run = await service.abort(db, run, now=NOW + timedelta(minutes=1))
    await service.complete_recovery(db, run, now=NOW + timedelta(hours=2))

    runs_by_equipment, outage_branch_ids = await overlay.load_active_runs(db)
    assert runs_by_equipment == {}
    assert outage_branch_ids == set()


@pytest.mark.asyncio
async def test_load_active_runs_includes_recovering_outage_defensively(db):
    """Outage runs shouldn't normally reach RECOVERING (abort_outage completes
    them synchronously) but load_active_runs stays defensive if one did."""
    branch = await make_branch(db)
    user = await make_user(db)
    run = ScenarioRun(
        storyline="gateway_outage", branch_id=branch.id, equipment_id=None,
        warp_factor=1.0, params={}, status=ScenarioStatus.RECOVERING,
        started_at=NOW, recovery_at=NOW + timedelta(minutes=1), created_by=user.id,
    )
    db.add(run)
    await db.commit()

    _runs_by_equipment, outage_branch_ids = await overlay.load_active_runs(db)
    assert outage_branch_ids == {branch.id}
