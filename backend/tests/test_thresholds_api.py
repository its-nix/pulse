"""Threshold-management API tests (Plan 6 Task 3): roles, validation, audit,
engine pickup.
"""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.engine.rules import evaluate_tick
from app.models.audit import AuditLog
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.reading import Reading
from app.models.threshold import ThresholdConfig
from app.models.user import Role
from tests.helpers import login_as

BASE_NOW = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)


async def make_equipment(db, region: Region = Region.CENTER) -> Equipment:
    branch = Branch(
        name=f"branch-{uuid4()}", region=region, size=BranchSize.SMALL, address="x"
    )
    db.add(branch)
    await db.flush()
    eq = Equipment(branch_id=branch.id, system=BuildingSystem.HVAC, kind="panel", label="לוח 1",
                    baseline={})
    db.add(eq)
    await db.flush()
    return eq


async def add_default(db, parameter: str, warning: float | None, critical: float | None,
                       extra: dict | None = None) -> ThresholdConfig:
    row = ThresholdConfig(parameter=parameter, equipment_id=None, warning=warning,
                           critical=critical, extra=extra or {}, updated_by="system:seed")
    db.add(row)
    await db.flush()
    return row


# --- roles ---------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_thresholds_national_only(client, db):
    await add_default(db, "vibration_rms", 4.5, 7.1)
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז", username="regional")
    assert (await client.get("/api/thresholds")).status_code == 403

    await login_as(client, db, Role.TECHNICIAN, region="מרכז", username="tech")
    assert (await client.get("/api/thresholds")).status_code == 403

    await login_as(client, db, Role.EXECUTIVE, username="exec")
    assert (await client.get("/api/thresholds")).status_code == 403

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.get("/api/thresholds")
    assert resp.status_code == 200
    assert len(resp.json()) == 1


@pytest.mark.asyncio
async def test_list_thresholds_shape_incl_overrides_and_equipment_label(client, db):
    eq = await make_equipment(db)
    await add_default(db, "vibration_rms", 4.5, 7.1)
    override = ThresholdConfig(parameter="vibration_rms", equipment_id=eq.id, warning=3.0,
                                critical=6.0, extra={}, updated_by="national")
    db.add(override)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get("/api/thresholds")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 2
    by_equipment = {row["equipment_id"]: row for row in body}
    assert by_equipment[None]["equipment_label"] is None
    assert by_equipment[eq.id]["equipment_label"] == "לוח 1"
    assert set(body[0].keys()) == {
        "id", "parameter", "equipment_id", "equipment_label", "warning", "critical",
        "extra", "updated_by", "updated_at",
    }


@pytest.mark.asyncio
async def test_patch_and_put_and_delete_forbidden_for_non_national(client, db):
    eq = await make_equipment(db)
    await add_default(db, "vibration_rms", 4.5, 7.1)
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז")
    assert (
        await client.patch("/api/thresholds/vibration_rms", json={"warning": 5.0})
    ).status_code == 403
    assert (
        await client.put(f"/api/thresholds/vibration_rms/equipment/{eq.id}", json={"warning": 5.0})
    ).status_code == 403
    assert (
        await client.delete(f"/api/thresholds/vibration_rms/equipment/{eq.id}")
    ).status_code == 403


# --- PATCH default row -----------------------------------------------------


@pytest.mark.asyncio
async def test_patch_default_partial_update_and_audit(client, db):
    await add_default(db, "vibration_rms", 4.5, 7.1)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.patch("/api/thresholds/vibration_rms", json={"warning": 5.0})
    assert resp.status_code == 200
    body = resp.json()
    assert body["warning"] == 5.0
    assert body["critical"] == 7.1  # untouched
    assert body["updated_by"] == "national"

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "threshold_updated"))
    ).scalars().all()
    assert len(audit) == 1
    details = audit[0].details
    assert details["parameter"] == "vibration_rms"
    assert details["equipment_id"] is None
    assert details["before"] == {"warning": 4.5, "critical": 7.1, "extra": {}}
    assert details["after"] == {"warning": 5.0, "critical": 7.1, "extra": {}}


@pytest.mark.asyncio
async def test_patch_default_unknown_parameter_404(client, db):
    await db.commit()
    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.patch("/api/thresholds/no_such_param", json={"warning": 5.0})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_patch_default_validates_warning_less_than_critical(client, db):
    await add_default(db, "vibration_rms", 4.5, 7.1)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.patch("/api/thresholds/vibration_rms", json={"warning": 8.0})
    assert resp.status_code == 422

    resp2 = await client.patch(
        "/api/thresholds/vibration_rms", json={"warning": 5.0, "critical": 5.0}
    )
    assert resp2.status_code == 422


@pytest.mark.asyncio
async def test_patch_default_allows_single_sided_thresholds(client, db):
    await add_default(db, "phase_imbalance", None, None, {"imbalance_pct": 20})
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.patch(
        "/api/thresholds/phase_imbalance", json={"extra": {"imbalance_pct": 25}}
    )
    assert resp.status_code == 200
    assert resp.json()["extra"] == {"imbalance_pct": 25}
    assert resp.json()["warning"] is None
    assert resp.json()["critical"] is None


# --- PUT / DELETE override --------------------------------------------------


@pytest.mark.asyncio
async def test_put_override_creates_and_updates(client, db):
    eq = await make_equipment(db)
    await add_default(db, "vibration_rms", 4.5, 7.1)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    create = await client.put(
        f"/api/thresholds/vibration_rms/equipment/{eq.id}",
        json={"warning": 3.0, "critical": 6.0},
    )
    assert create.status_code == 200
    body = create.json()
    assert body["equipment_id"] == eq.id
    assert body["equipment_label"] == "לוח 1"
    assert body["warning"] == 3.0
    assert body["critical"] == 6.0

    update = await client.put(
        f"/api/thresholds/vibration_rms/equipment/{eq.id}",
        json={"warning": 3.5, "critical": 6.5},
    )
    assert update.status_code == 200
    assert update.json()["warning"] == 3.5

    # still exactly one override row (upsert, not duplicate insert)
    rows = (
        await db.execute(
            select(ThresholdConfig).where(
                ThresholdConfig.parameter == "vibration_rms", ThresholdConfig.equipment_id == eq.id
            )
        )
    ).scalars().all()
    assert len(rows) == 1

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "threshold_override_upserted"))
    ).scalars().all()
    assert len(audit) == 2
    assert audit[0].details["before"] is None
    assert audit[1].details["before"] == {"warning": 3.0, "critical": 6.0, "extra": {}}


@pytest.mark.asyncio
async def test_put_override_validates_range_and_unknown_equipment(client, db):
    eq = await make_equipment(db)
    await add_default(db, "vibration_rms", 4.5, 7.1)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    bad_range = await client.put(
        f"/api/thresholds/vibration_rms/equipment/{eq.id}",
        json={"warning": 9.0, "critical": 6.0},
    )
    assert bad_range.status_code == 422

    unknown_equipment = await client.put(
        "/api/thresholds/vibration_rms/equipment/999999", json={"warning": 3.0, "critical": 6.0}
    )
    assert unknown_equipment.status_code == 404


@pytest.mark.asyncio
async def test_delete_override(client, db):
    eq = await make_equipment(db)
    await add_default(db, "vibration_rms", 4.5, 7.1)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    await client.put(
        f"/api/thresholds/vibration_rms/equipment/{eq.id}",
        json={"warning": 3.0, "critical": 6.0},
    )

    resp = await client.delete(f"/api/thresholds/vibration_rms/equipment/{eq.id}")
    assert resp.status_code == 204

    remaining = (
        await db.execute(
            select(ThresholdConfig).where(
                ThresholdConfig.parameter == "vibration_rms", ThresholdConfig.equipment_id == eq.id
            )
        )
    ).scalar_one_or_none()
    assert remaining is None

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "threshold_override_deleted"))
    ).scalars().all()
    assert len(audit) == 1
    assert audit[0].details["before"] == {"warning": 3.0, "critical": 6.0, "extra": {}}


@pytest.mark.asyncio
async def test_delete_override_not_found_404(client, db):
    eq = await make_equipment(db)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.delete(f"/api/thresholds/vibration_rms/equipment/{eq.id}")
    assert resp.status_code == 404


# --- engine pickup -----------------------------------------------------------


@pytest.mark.asyncio
async def test_engine_picks_up_tuned_threshold_on_next_evaluate_tick(client, db):
    eq = await make_equipment(db)
    point = MonitoringPoint(equipment_id=eq.id, parameter="vibration_rms", unit="mm/s", nominal=1.0)
    db.add(point)
    await db.flush()
    await add_default(db, "vibration_rms", 4.5, 7.1)
    await db.commit()

    db.add(Reading(ts=BASE_NOW, point_id=point.id, value=5.0, quality=0))
    await db.commit()

    # 5.0 is below the current warning (4.5)... wait it's ABOVE 4.5, so it
    # would already open a finding under the un-tuned default. Tune the
    # warning threshold ABOVE the reading first so the "before" state opens
    # nothing, proving the API write (not a stale in-memory default) is what
    # the engine reads.
    await login_as(client, db, Role.NATIONAL_MANAGER)
    raise_resp = await client.patch("/api/thresholds/vibration_rms", json={"warning": 6.0})
    assert raise_resp.status_code == 200

    outcome_before = await evaluate_tick(db, now=BASE_NOW)
    assert outcome_before.opened == 0  # 5.0 < tuned warning (6.0)

    lower_resp = await client.patch("/api/thresholds/vibration_rms", json={"warning": 4.0})
    assert lower_resp.status_code == 200

    later = BASE_NOW.replace(minute=1)
    db.add(Reading(ts=later, point_id=point.id, value=5.0, quality=0))
    await db.commit()

    outcome_after = await evaluate_tick(db, now=later)
    assert outcome_after.opened == 1  # 5.0 >= tuned warning (4.0), picked up with no cache/restart
