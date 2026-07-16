"""Surgical re-seed reset (`app.demo.reset.reset_demo_state`): clears the
demo's generated Finding/Alert/ScenarioRun layer fleet-wide while leaving
users, the fleet, and readings untouched — the reset -> autopopulate ->
variance re-seed primitive.
"""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.demo.reset import reset_demo_state
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.reading import Reading
from app.models.scenario import ScenarioRun, ScenarioStatus
from app.models.user import Role, User


async def _seed(db) -> dict:
    branch = Branch(
        name=f"branch-{uuid4()}", region=Region.CENTER, size=BranchSize.SMALL, address="x"
    )
    db.add(branch)
    await db.flush()

    eq = Equipment(branch_id=branch.id, system=BuildingSystem.HVAC, kind="compressor", label="c1")
    db.add(eq)
    await db.flush()
    point = MonitoringPoint(equipment_id=eq.id, parameter="vibration_rms", unit="mm/s", nominal=2.2)
    db.add(point)
    await db.flush()

    reading = Reading(ts=datetime(2026, 7, 10, 12, 0, tzinfo=UTC), point_id=point.id, value=2.3,
                       quality=0)
    db.add(reading)

    user = User(
        username=f"u-{uuid4()}", password_hash="x", totp_secret="s",
        role=Role.NATIONAL_MANAGER, display_name="מנהל",
    )
    db.add(user)
    await db.flush()

    finding = Finding(
        monitoring_point_id=point.id, kind=FindingKind.RULE, severity=FindingSeverity.CRITICAL,
        opened_at=datetime(2026, 7, 10, 12, 0, tzinfo=UTC),
        details={"source": "fleet_variance", "seeded": True},
    )
    db.add(finding)
    await db.flush()

    alert = Alert(
        finding_id=finding.id, branch_id=branch.id, equipment_id=eq.id,
        severity=AlertSeverity.CRITICAL, status=AlertStatus.OPEN, title="התראה",
        opened_at=datetime(2026, 7, 10, 12, 0, tzinfo=UTC),
        last_seen_at=datetime(2026, 7, 10, 12, 0, tzinfo=UTC),
    )
    db.add(alert)

    run = ScenarioRun(
        storyline="bearing_wear", branch_id=branch.id, equipment_id=eq.id, warp_factor=2016.0,
        status=ScenarioStatus.ACTIVE, created_by=user.id,
    )
    db.add(run)
    await db.commit()
    return {"branch": branch, "eq": eq, "point": point, "user": user}


async def _count(db, model) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


@pytest.mark.asyncio
async def test_reset_demo_state_clears_generated_state_only(db):
    ctx = await _seed(db)

    counts = await reset_demo_state(db)

    # Generated demo layer gone.
    assert counts == {"alerts_deleted": 1, "findings_deleted": 1, "scenario_runs_deleted": 1}
    assert await _count(db, Finding) == 0
    assert await _count(db, Alert) == 0
    assert await _count(db, ScenarioRun) == 0

    # Users / fleet / readings intact.
    assert (await db.get(User, ctx["user"].id)) is not None
    assert (await db.get(Branch, ctx["branch"].id)) is not None
    assert (await db.get(Equipment, ctx["eq"].id)) is not None
    assert (await db.get(MonitoringPoint, ctx["point"].id)) is not None
    assert await _count(db, Reading) == 1


@pytest.mark.asyncio
async def test_reset_demo_state_is_idempotent_noop_on_second_run(db):
    await _seed(db)

    await reset_demo_state(db)
    second = await reset_demo_state(db)

    assert second == {"alerts_deleted": 0, "findings_deleted": 0, "scenario_runs_deleted": 0}


@pytest.mark.asyncio
async def test_reset_demo_state_empty_db_is_safe(db):
    counts = await reset_demo_state(db)
    assert counts == {"alerts_deleted": 0, "findings_deleted": 0, "scenario_runs_deleted": 0}
