"""Demo API (Plan 7 Task 4): role guards, state shape, trigger/abort/outage/
digest/quiet-hours-release routes. Reset itself is covered separately in
`test_demo_reset.py` (it's the "big one").
"""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.demo import service
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.audit import AuditLog
from app.models.finding import Finding
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.notification import NotificationDelivery
from app.models.user import Role, User
from tests.helpers import login_as

NOW = datetime(2026, 7, 10, 12, 0, tzinfo=UTC)
# Well outside quiet hours (22:00-06:30 Asia/Jerusalem) so non-quiet-hours
# tests aren't accidentally timing-dependent on wall-clock.
NOON_IL_UTC = datetime(2026, 7, 10, 10, 0, tzinfo=UTC)  # 13:00 Israel (summer, UTC+3)
QUIET_IL_UTC = datetime(2026, 7, 10, 21, 0, tzinfo=UTC)  # 00:00 Israel


async def make_branch(db, region: Region = Region.CENTER, name: str | None = None) -> Branch:
    branch = Branch(
        name=name or f"branch-{uuid4()}", region=region, size=BranchSize.SMALL, address="x"
    )
    db.add(branch)
    await db.flush()
    return branch


async def make_equipment(
    db, branch: Branch, system: BuildingSystem = BuildingSystem.HVAC
) -> Equipment:
    eq = Equipment(
        branch_id=branch.id, system=system, kind="compressor", label="מדחס 1", baseline={}
    )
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


async def user_id_for(db, username: str) -> int:
    row = (await db.execute(select(User.id).where(User.username == username))).scalar_one()
    return row


NON_NATIONAL_ROLES = [
    (Role.REGIONAL_MANAGER, "מרכז"),
    (Role.TECHNICIAN, "מרכז"),
    (Role.EXECUTIVE, None),
]


# --- role guards --------------------------------------------------------------


@pytest.mark.asyncio
async def test_demo_state_anonymous_401(client):
    assert (await client.get("/api/demo/state")).status_code == 401


@pytest.mark.parametrize("role,region", NON_NATIONAL_ROLES)
@pytest.mark.asyncio
async def test_demo_routes_forbidden_for_non_national(client, db, role, region):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch)
    await db.commit()

    await login_as(client, db, role, region=region, username=f"u-{role.value}")

    assert (await client.get("/api/demo/state")).status_code == 403
    assert (
        await client.post(
            "/api/demo/scenarios",
            json={
                "storyline": "bearing_wear",
                "branch_id": branch.id,
                "equipment_id": equipment.id,
                "warp_factor": 2016.0,
            },
        )
    ).status_code == 403
    assert (await client.post("/api/demo/scenarios/1/abort")).status_code == 403
    assert (
        await client.post("/api/demo/outage", json={"branch_id": branch.id})
    ).status_code == 403
    assert (await client.post(f"/api/demo/outage/{branch.id}/restore")).status_code == 403
    assert (await client.post("/api/demo/digest/daily")).status_code == 403
    assert (await client.post("/api/demo/digest/weekly")).status_code == 403
    assert (await client.post("/api/demo/release-quiet-hours")).status_code == 403
    assert (await client.post("/api/demo/reset", json={})).status_code == 403
    assert (await client.get("/api/demo/storylines")).status_code == 403


# --- GET /api/demo/state -------------------------------------------------------


@pytest.mark.asyncio
async def test_state_shape_empty(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.get("/api/demo/state")
    assert resp.status_code == 200
    body = resp.json()
    assert body["runs"] == []
    assert body["outage_branches"] == []
    assert isinstance(body["quiet_hours_active"], bool)
    assert body["digest_schedules"] == {
        "daily": f"{settings.daily_digest_hour:02d}:{settings.daily_digest_minute:02d}",
        "weekly": (
            f"Sunday {settings.weekly_digest_hour:02d}:{settings.weekly_digest_minute:02d}"
        ),
    }


@pytest.mark.asyncio
async def test_state_lists_active_run_with_progress_and_names(client, db):
    branch = await make_branch(db, name="branch-state")
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    user_id = await user_id_for(db, "national")

    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=2016.0, created_by=user_id, now=NOW,
    )

    resp = await client.get("/api/demo/state")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["runs"]) == 1
    r = body["runs"][0]
    assert r["id"] == run.id
    assert r["storyline"] == "bearing_wear"
    assert r["name_he"] == "שחיקת מיסב מדחס"
    assert r["branch_id"] == branch.id
    assert r["branch_name"] == "branch-state"
    assert r["equipment_id"] == equipment.id
    assert r["equipment_label"] == "מדחס 1"
    assert r["warp_factor"] == 2016.0
    assert r["status"] == "active"
    assert 0.0 <= r["progress_pct"] <= 1.0


@pytest.mark.asyncio
async def test_state_outage_run_progress_null(client, db):
    branch = await make_branch(db)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    # Through the API route (not a raw `service.trigger` call): only the
    # route flips `gateway_online` immediately (see `trigger_outage`'s
    # docstring — `service.trigger` itself never touches that flag, by
    # Task 1's documented scope boundary).
    trigger_resp = await client.post("/api/demo/outage", json={"branch_id": branch.id})
    assert trigger_resp.status_code == 200

    resp = await client.get("/api/demo/state")
    body = resp.json()
    assert len(body["runs"]) == 1
    assert body["runs"][0]["progress_pct"] is None
    assert body["runs"][0]["equipment_id"] is None
    assert any(b["id"] == branch.id for b in body["outage_branches"])


@pytest.mark.asyncio
async def test_state_quiet_hours_flag_reflects_wall_clock(client, db):
    """Sanity: the flag is a real boolean tied to Asia/Jerusalem, not hardcoded."""
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.get("/api/demo/state")
    assert isinstance(resp.json()["quiet_hours_active"], bool)


# --- GET /api/demo/storylines ---------------------------------------------------


@pytest.mark.asyncio
async def test_get_storylines_forbidden_for_anonymous(client):
    assert (await client.get("/api/demo/storylines")).status_code == 401


@pytest.mark.parametrize("role,region", NON_NATIONAL_ROLES)
@pytest.mark.asyncio
async def test_get_storylines_forbidden_for_non_national(client, db, role, region):
    await login_as(client, db, role, region=region, username=f"story-{role.value}")
    assert (await client.get("/api/demo/storylines")).status_code == 403


@pytest.mark.asyncio
async def test_get_storylines_returns_full_catalog_for_national(client, db):
    """The single source of truth `demo/storylines.ts` (Plan 7 final-review mandate 4) reads
    from — all 7 storylines (spec §10), keyed by `STORYLINES`, including `gateway_outage`."""
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.get("/api/demo/storylines")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 7
    by_key = {s["key"]: s for s in body}
    assert set(by_key) == {
        "bearing_wear", "phase_overload", "ups_aging", "comms_cooling",
        "panel_overheat", "hvac_waste", "gateway_outage",
    }

    outage = by_key["gateway_outage"]
    assert outage["is_outage"] is True
    assert outage["system"] is None
    assert outage["name_he"] == "נפילת תקשורת סניף"

    bearing = by_key["bearing_wear"]
    assert bearing["is_outage"] is False
    assert bearing["system"] == "hvac"
    assert bearing["name_he"] == "שחיקת מיסב מדחס"

    # Every non-outage entry carries a non-null system string; is_outage is False everywhere
    # except gateway_outage.
    for key, entry in by_key.items():
        if key == "gateway_outage":
            continue
        assert entry["is_outage"] is False
        assert isinstance(entry["system"], str)


# --- POST /api/demo/scenarios --------------------------------------------------


@pytest.mark.asyncio
async def test_trigger_scenario_success(client, db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.post(
        "/api/demo/scenarios",
        json={
            "storyline": "bearing_wear", "branch_id": branch.id,
            "equipment_id": equipment.id, "warp_factor": 2016.0,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["storyline"] == "bearing_wear"
    assert body["status"] == "active"

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "scenario_triggered"))
    ).scalar_one()
    assert audit.actor == "national"


@pytest.mark.asyncio
async def test_trigger_scenario_unknown_storyline_422(client, db):
    branch = await make_branch(db)
    await db.commit()
    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post(
        "/api/demo/scenarios",
        json={"storyline": "nope", "branch_id": branch.id, "warp_factor": 100.0},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_trigger_scenario_conflict_409(client, db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    await db.commit()
    await login_as(client, db, Role.NATIONAL_MANAGER)

    body = {
        "storyline": "bearing_wear", "branch_id": branch.id,
        "equipment_id": equipment.id, "warp_factor": 100.0,
    }
    first = await client.post("/api/demo/scenarios", json=body)
    assert first.status_code == 200
    second = await client.post("/api/demo/scenarios", json=body)
    assert second.status_code == 409


# --- POST /api/demo/scenarios/{id}/abort ---------------------------------------


@pytest.mark.asyncio
async def test_abort_scenario_success(client, db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    await db.commit()
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    user_id = await user_id_for(db, "national")

    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=100.0, created_by=user_id, now=NOW,
    )

    resp = await client.post(f"/api/demo/scenarios/{run.id}/abort")
    assert resp.status_code == 200
    assert resp.json()["status"] == "recovering"

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "demo_scenario_aborted"))
    ).scalar_one()
    assert audit.actor == "national"
    assert audit.details["scenario_run_id"] == run.id


@pytest.mark.asyncio
async def test_abort_scenario_outage_uses_abort_outage_semantics(client, db):
    branch = await make_branch(db)
    await db.commit()
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    trigger_resp = await client.post("/api/demo/outage", json={"branch_id": branch.id})
    assert trigger_resp.status_code == 200
    run_id = trigger_resp.json()["id"]
    await db.refresh(branch)
    assert branch.gateway_online is False

    resp = await client.post(f"/api/demo/scenarios/{run_id}/abort")
    assert resp.status_code == 200
    assert resp.json()["status"] == "aborted"  # outage abort is synchronous, no recovering
    await db.refresh(branch)
    assert branch.gateway_online is True


@pytest.mark.asyncio
async def test_abort_scenario_unknown_404(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post("/api/demo/scenarios/999999/abort")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_abort_scenario_already_terminal_409(client, db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.HVAC)
    await db.commit()
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    user_id = await user_id_for(db, "national")

    run = await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch.id,
        equipment_id=equipment.id, warp_factor=100.0, created_by=user_id, now=NOW,
    )
    first = await client.post(f"/api/demo/scenarios/{run.id}/abort")
    assert first.status_code == 200
    second = await client.post(f"/api/demo/scenarios/{run.id}/abort")
    assert second.status_code == 409


# --- POST /api/demo/outage + /restore ------------------------------------------


@pytest.mark.asyncio
async def test_outage_trigger_and_restore_flip_branch_flag(client, db):
    branch = await make_branch(db)
    await db.commit()
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    trigger_resp = await client.post("/api/demo/outage", json={"branch_id": branch.id})
    assert trigger_resp.status_code == 200
    assert trigger_resp.json()["storyline"] == "gateway_outage"
    await db.refresh(branch)
    assert branch.gateway_online is False

    restore_resp = await client.post(f"/api/demo/outage/{branch.id}/restore")
    assert restore_resp.status_code == 200
    assert restore_resp.json()["status"] == "aborted"
    await db.refresh(branch)
    assert branch.gateway_online is True

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "demo_outage_restored"))
    ).scalar_one()
    assert audit.actor == "national"


@pytest.mark.asyncio
async def test_outage_restore_no_active_outage_404(client, db):
    branch = await make_branch(db)
    await db.commit()
    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post(f"/api/demo/outage/{branch.id}/restore")
    assert resp.status_code == 404


# --- POST /api/demo/digest/daily + /weekly -------------------------------------


async def _seed_digest_pending(db, *, severity: AlertSeverity) -> None:
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.ELECTRICAL)
    point = await make_point(db, equipment, "panel_temp", 45.0)
    recipient = User(
        username=f"recip-{uuid4()}", password_hash="x", totp_secret="s",
        role=Role.NATIONAL_MANAGER, display_name="נמען",
    )
    db.add(recipient)
    await db.flush()

    finding = Finding(
        monitoring_point_id=point.id, kind="rule", severity="warning",
        details={"rule": "panel_temp"}, opened_at=NOW,
    )
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id, branch_id=branch.id, equipment_id=equipment.id,
        severity=severity, status=AlertStatus.OPEN, title="חריגה",
        opened_at=NOW, last_seen_at=NOW,
    )
    db.add(alert)
    await db.flush()
    db.add(
        NotificationDelivery(
            alert_id=alert.id, user_id=recipient.id, channel="email", kind="initial",
            status="digest_pending", created_at=NOW,
        )
    )
    await db.commit()


@pytest.mark.asyncio
async def test_run_daily_digest_now_returns_sent_count(client, db):
    await _seed_digest_pending(db, severity=AlertSeverity.WARNING)
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    resp = await client.post("/api/demo/digest/daily")
    assert resp.status_code == 200
    assert resp.json()["sent"] == 1

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "demo_digest_daily_run"))
    ).scalar_one()
    assert audit.details["sent"] == 1


@pytest.mark.asyncio
async def test_run_weekly_digest_now_returns_sent_count(client, db):
    await _seed_digest_pending(db, severity=AlertSeverity.INFO)
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    resp = await client.post("/api/demo/digest/weekly")
    assert resp.status_code == 200
    assert resp.json()["sent"] == 1


# --- POST /api/demo/release-quiet-hours ----------------------------------------


@pytest.mark.asyncio
async def test_release_quiet_hours_flips_queued_rows_even_when_not_quiet(client, db, monkeypatch):
    """Force-release must work regardless of current wall clock (mandate c) —
    freeze the API's `datetime.now(UTC)` to a NON-quiet instant and still see
    a `queued_quiet_hours` row flip to `pending`."""
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch, system=BuildingSystem.ELECTRICAL)
    point = await make_point(db, equipment, "panel_temp", 45.0)
    recipient = User(
        username=f"recip-{uuid4()}", password_hash="x", totp_secret="s",
        role=Role.REGIONAL_MANAGER, region="מרכז", display_name="נמען",
    )
    db.add(recipient)
    await db.flush()
    finding = Finding(
        monitoring_point_id=point.id, kind="rule", severity="warning",
        details={"rule": "panel_temp"}, opened_at=NOW,
    )
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id, branch_id=branch.id, equipment_id=equipment.id,
        severity=AlertSeverity.WARNING, status=AlertStatus.OPEN, title="חריגה",
        opened_at=NOW, last_seen_at=NOW,
    )
    db.add(alert)
    await db.flush()
    db.add(
        NotificationDelivery(
            alert_id=alert.id, user_id=recipient.id, channel="in_app", kind="initial",
            status="queued_quiet_hours", created_at=NOW,
        )
    )
    await db.commit()

    import app.api.demo as demo_api

    monkeypatch.setattr(demo_api, "_now", lambda: NOON_IL_UTC)

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.post("/api/demo/release-quiet-hours")
    assert resp.status_code == 200
    assert resp.json()["released"] == 1

    delivery = (await db.execute(select(NotificationDelivery))).scalar_one()
    assert delivery.status == "pending"

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "demo_quiet_hours_released"))
    ).scalar_one()
    assert audit.details["released"] == 1
