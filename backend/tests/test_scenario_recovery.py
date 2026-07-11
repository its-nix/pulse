"""Plan 7 Task 2: P6 mandate (d) auto-recovery post-tick hooks + the money-path
end-to-end flow (scenario -> alert -> work-order close -> auto-recovery ->
decayed values -> hysteresis-closed finding).
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.demo import service
from app.engine.alerts import sync_alerts
from app.engine.rules import evaluate_tick
from app.engine.seed_thresholds import seed_if_empty
from app.models.alert import Alert, AlertStatus
from app.models.audit import AuditLog
from app.models.finding import Finding
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.reading import Reading
from app.models.scenario import ScenarioRun, ScenarioStatus
from app.models.user import Role, User
from app.simulator.overlay import load_active_runs
from app.simulator.tick import run_tick

NOW = datetime(2026, 7, 10, 12, 0, tzinfo=UTC)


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


async def make_point(db, equipment: Equipment, parameter: str, nominal: float) -> MonitoringPoint:
    point = MonitoringPoint(
        equipment_id=equipment.id, parameter=parameter, unit="mm/s", nominal=nominal
    )
    db.add(point)
    await db.flush()
    return point


async def make_user(db) -> User:
    user = User(
        username=f"user-{uuid4()}", password_hash="x", totp_secret="s",
        role=Role.NATIONAL_MANAGER, display_name="בדיקה",
    )
    db.add(user)
    await db.flush()
    return user


# --- auto_recover_from_work_orders ------------------------------------------


@pytest.mark.asyncio
async def test_auto_recover_transitions_active_run_on_work_order_close(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    point = await make_point(db, equipment, "vibration_rms", 2.2)
    user = await make_user(db)

    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=2016.0, created_by=user.id, now=NOW,
    )

    finding = Finding(
        monitoring_point_id=point.id, kind="rule", severity="critical",
        details={"rule": "vibration_rms"}, opened_at=NOW,
    )
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id, branch_id=branch.id, equipment_id=equipment.id,
        severity="critical", status=AlertStatus.CLOSED, title="x",
        opened_at=NOW, last_seen_at=NOW,
        closed_at=NOW + timedelta(minutes=30), closed_reason="work_order",
    )
    db.add(alert)
    await db.commit()

    recover_now = NOW + timedelta(minutes=31)
    recovered = await service.auto_recover_from_work_orders(db, now=recover_now)
    assert recovered == 1

    await db.refresh(run)
    assert run.status == ScenarioStatus.RECOVERING
    assert run.recovery_at == recover_now

    audit = (
        await db.execute(
            select(AuditLog).where(AuditLog.action == "scenario_auto_recovery")
        )
    ).scalar_one()
    assert audit.details["scenario_run_id"] == run.id


@pytest.mark.asyncio
async def test_auto_recover_ignores_alert_closed_before_run_started(db):
    """A work order closed before this run even started must not trigger
    recovery — it belongs to some prior, unrelated condition."""
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    point = await make_point(db, equipment, "vibration_rms", 2.2)
    user = await make_user(db)

    run_started_at = NOW
    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=2016.0, created_by=user.id, now=run_started_at,
    )

    finding = Finding(
        monitoring_point_id=point.id, kind="rule", severity="critical",
        details={"rule": "vibration_rms"}, opened_at=NOW - timedelta(hours=2),
    )
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id, branch_id=branch.id, equipment_id=equipment.id,
        severity="critical", status=AlertStatus.CLOSED, title="x",
        opened_at=NOW - timedelta(hours=2), last_seen_at=NOW - timedelta(hours=2),
        closed_at=NOW - timedelta(hours=1),  # before run_started_at
        closed_reason="work_order",
    )
    db.add(alert)
    await db.commit()

    recovered = await service.auto_recover_from_work_orders(db, now=NOW + timedelta(minutes=1))
    assert recovered == 0

    await db.refresh(run)
    assert run.status == ScenarioStatus.ACTIVE


@pytest.mark.asyncio
async def test_auto_recover_ignores_outage_runs(db):
    branch = await make_branch(db)
    user = await make_user(db)
    run = await service.trigger(
        db, storyline_key="gateway_outage", branch_id=branch.id,
        equipment_id=None, warp_factor=1.0, created_by=user.id, now=NOW,
    )

    recovered = await service.auto_recover_from_work_orders(db, now=NOW + timedelta(minutes=1))
    assert recovered == 0

    await db.refresh(run)
    assert run.status == ScenarioStatus.ACTIVE


@pytest.mark.asyncio
async def test_auto_recover_ignores_alert_not_closed_via_work_order(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    point = await make_point(db, equipment, "vibration_rms", 2.2)
    user = await make_user(db)

    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=2016.0, created_by=user.id, now=NOW,
    )
    finding = Finding(
        monitoring_point_id=point.id, kind="rule", severity="critical",
        details={"rule": "vibration_rms"}, opened_at=NOW, closed_at=NOW + timedelta(minutes=5),
    )
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id, branch_id=branch.id, equipment_id=equipment.id,
        severity="critical", status=AlertStatus.CLOSED, title="x",
        opened_at=NOW, last_seen_at=NOW,
        closed_at=NOW + timedelta(minutes=5), closed_reason="auto",  # NOT work_order
    )
    db.add(alert)
    await db.commit()

    recovered = await service.auto_recover_from_work_orders(db, now=NOW + timedelta(minutes=6))
    assert recovered == 0
    await db.refresh(run)
    assert run.status == ScenarioStatus.ACTIVE


# --- complete_recovered_runs -------------------------------------------------


@pytest.mark.asyncio
async def test_complete_recovered_runs_completes_once_decayed_below_one_percent(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    await make_point(db, equipment, "vibration_rms", 2.2)
    user = await make_user(db)

    warp = 2016.0
    started_at = NOW
    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=warp, created_by=user.id, now=started_at,
    )
    recovery_at = started_at + timedelta(hours=1)  # plateaued delta (6.0) at recovery start
    run.status = ScenarioStatus.RECOVERING
    run.recovery_at = recovery_at
    await db.commit()

    # Not yet decayed (recovery just started) -> not completed.
    completed = await service.complete_recovered_runs(db, now=recovery_at + timedelta(seconds=1))
    assert completed == 0
    await db.refresh(run)
    assert run.status == ScenarioStatus.RECOVERING

    # Half-life is 3600 SIMULATED seconds; at warp 2016 that's ~1.79 real
    # seconds. 12 half-lives decays 6.0 by 2**-12 ≈ 0.00146 << 1% of 2.2.
    half_life_real_s = 3600.0 / warp
    long_after = recovery_at + timedelta(seconds=half_life_real_s * 12)
    completed = await service.complete_recovered_runs(db, now=long_after)
    assert completed == 1

    await db.refresh(run)
    assert run.status == ScenarioStatus.COMPLETED
    assert run.ended_at == long_after
    await db.refresh(equipment)
    assert "warp" not in equipment.baseline


@pytest.mark.asyncio
async def test_complete_recovered_runs_defensive_outage_path(db):
    """An outage run that somehow reached RECOVERING (shouldn't happen via
    abort_outage, but defensively handled) completes immediately."""
    branch = await make_branch(db)
    user = await make_user(db)
    branch.gateway_online = False
    run = ScenarioRun(
        storyline="gateway_outage", branch_id=branch.id, equipment_id=None,
        warp_factor=1.0, params={}, status=ScenarioStatus.RECOVERING,
        started_at=NOW, recovery_at=NOW + timedelta(minutes=1), created_by=user.id,
    )
    db.add(run)
    await db.commit()

    completed = await service.complete_recovered_runs(db, now=NOW + timedelta(minutes=2))
    assert completed == 1

    await db.refresh(run)
    assert run.status == ScenarioStatus.COMPLETED
    await db.refresh(branch)
    assert branch.gateway_online is True


# --- full money-path end-to-end ----------------------------------------------


@pytest.mark.asyncio
async def test_full_recovery_flow_hysteresis_closes_finding_naturally(db):
    """crossing via run -> alert -> work-order close -> auto-recovery ->
    decayed values -> evaluate_tick hysteresis-closes the finding."""
    await seed_if_empty(db)
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    point = await make_point(db, equipment, "vibration_rms", 2.2)
    user = await make_user(db)

    warp = 2016.0
    started_at = NOW
    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=warp, created_by=user.id, now=started_at,
    )

    # 1) Tick at +1h real (>> 14-day sim duration -> plateaued, well past
    #    critical 7.1) -> rule evaluator opens a CRITICAL finding -> sync_alerts
    #    materializes it.
    crossing_now = started_at + timedelta(hours=1)
    runs_by_equipment, _outage = await load_active_runs(db)
    await run_tick(db, seed=1, now=crossing_now, runs_by_equipment=runs_by_equipment)
    await evaluate_tick(db, now=crossing_now)
    await sync_alerts(db, now=crossing_now)

    finding = (
        await db.execute(
            select(Finding).where(
                Finding.monitoring_point_id == point.id, Finding.closed_at.is_(None)
            )
        )
    ).scalar_one()
    assert finding.severity == "critical"
    alert = (
        await db.execute(select(Alert).where(Alert.finding_id == finding.id))
    ).scalar_one()
    assert alert.status == AlertStatus.OPEN

    # 2) Work order closes the alert directly (mirrors app.api.workplan's
    #    AI-work-order-DONE path) — the Finding is deliberately left open.
    work_order_close_at = crossing_now + timedelta(minutes=10)
    alert.status = AlertStatus.CLOSED
    alert.closed_at = work_order_close_at
    alert.closed_reason = "work_order"
    await db.commit()

    # 3) Auto-recovery notices the work-order close -> run goes RECOVERING.
    recovered = await service.auto_recover_from_work_orders(db, now=work_order_close_at)
    assert recovered == 1
    await db.refresh(run)
    assert run.status == ScenarioStatus.RECOVERING
    assert run.recovery_at == work_order_close_at

    # 4) Drive time forward well past the hysteresis floor: 4.5 * 0.95 =
    #    4.275 close threshold on vibration_rms. `run_tick` floors `now` to
    #    the minute, so the gap must be whole-minute; one real minute at this
    #    warp is ~33 simulated half-lives (2**-33 decay) — far past 1%.
    decayed_now = work_order_close_at + timedelta(minutes=1)
    runs_by_equipment, _outage = await load_active_runs(db)
    await run_tick(db, seed=1, now=decayed_now, runs_by_equipment=runs_by_equipment)

    decayed_value = (
        await db.execute(
            select(Reading.value).where(Reading.point_id == point.id, Reading.ts == decayed_now)
        )
    ).scalar_one()
    assert decayed_value < 4.275  # under the hysteresis-close floor

    outcome = await evaluate_tick(db, now=decayed_now)
    assert outcome.closed == 1

    await db.refresh(finding)
    assert finding.closed_at == decayed_now

    # The Alert was already CLOSED via work_order (step 2) — `sync_alerts`'s
    # auto-close pass only touches OPEN alerts, so it has nothing to do here
    # (finding-close -> alert-close is only wired for alerts still open).
    alert_sync_outcome = await sync_alerts(db, now=decayed_now)
    assert alert_sync_outcome.closed == 0
    await db.refresh(alert)
    assert alert.closed_reason == "work_order"  # untouched — no double-close

    # 5) The run itself auto-completes once fully decayed (independent of the
    #    finding/alert bookkeeping above — same underlying decayed value).
    completed = await service.complete_recovered_runs(db, now=decayed_now)
    assert completed == 1
    await db.refresh(run)
    assert run.status == ScenarioStatus.COMPLETED
    await db.refresh(equipment)
    assert "warp" not in equipment.baseline
