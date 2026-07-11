"""Branch summary + charts API tests (Plan 4 Task 1, PRD §4.1-§4.2)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BuildingSystem, Equipment, MonitoringPoint
from app.models.reading import Reading
from app.models.user import Role
from app.simulator.backfill import _refresh_caggs, backfill_history
from app.simulator.build import persist_fleet
from tests.helpers import login_as

_SIZE_AMPS = {"small": 80, "medium": 125, "large": 160}


async def _first_branch_id(db) -> int:
    return (await db.execute(select(Branch.id).order_by(Branch.id).limit(1))).scalar_one()


@pytest.mark.asyncio
async def test_summary_shape_national(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.NATIONAL_MANAGER)
    branch_id = await _first_branch_id(db)
    branch = await db.get(Branch, branch_id)

    resp = await client.get(f"/api/branches/{branch_id}/summary")
    assert resp.status_code == 200
    body = resp.json()

    assert body["branch"] == {
        "id": branch.id,
        "name": branch.name,
        "region": branch.region.value,
        "size": branch.size.value,
        "gateway_online": branch.gateway_online,
        "address": branch.address,
    }
    assert body["health"]["score"] == 100.0
    assert body["health"]["band"] == "green"
    for system in ("hvac", "electrical", "ups", "environment"):
        assert body["health"]["systems"][system]["score"] == 100.0
        assert body["health"]["systems"][system]["band"] == "green"
        assert body["system_notes"][system] == "תקין"

    assert body["meta"]["points"] > 0
    assert body["meta"]["phase_nominal_amps"] == _SIZE_AMPS[branch.size.value]
    assert body["meta"]["last_reading_ts"] is None


@pytest.mark.asyncio
async def test_charts_populated_after_backfill(client, db):
    await persist_fleet(db, seed=1)
    now = datetime.now(UTC)
    await backfill_history(db, seed=1, now=now, daily_days=200, hourly_days=2, minute_hours=1)
    await login_as(client, db, Role.NATIONAL_MANAGER)
    branch_id = await _first_branch_id(db)

    resp = await client.get(f"/api/branches/{branch_id}/charts")
    assert resp.status_code == 200
    body = resp.json()

    assert len(body["vibration"]) > 0
    for series in body["vibration"]:
        assert series["equipment_label"]
        assert len(series["points"]) > 0
        window_start = now.replace(microsecond=0) - timedelta(days=14)
        for p in series["points"]:
            bucket = datetime.fromisoformat(p["bucket"])
            assert bucket >= window_start

    assert len(body["ups_impedance"]) > 0
    for series in body["ups_impedance"]:
        assert series["equipment_label"]
        assert len(series["points"]) > 0
        assert series["baseline"] == 8.0
        assert series["replace_line"] == 9.2
        assert series["warn"] is False
        months = [p["month"] for p in series["points"]]
        assert all(len(m) == 7 and m[4] == "-" for m in months)

    assert body["phase_balance"] is not None
    pb = body["phase_balance"]
    assert isinstance(pb["l1"], float)
    assert isinstance(pb["l2"], float)
    assert isinstance(pb["l3"], float)
    assert pb["ts"]

    summary = (await client.get(f"/api/branches/{branch_id}/summary")).json()
    assert summary["meta"]["last_reading_ts"] is not None


@pytest.mark.asyncio
async def test_charts_empty_readings_returns_empty_not_500(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.NATIONAL_MANAGER)
    branch_id = await _first_branch_id(db)

    resp = await client.get(f"/api/branches/{branch_id}/charts")
    assert resp.status_code == 200
    body = resp.json()
    assert body == {"vibration": [], "ups_impedance": [], "phase_balance": None}


@pytest.mark.asyncio
async def test_regional_out_of_region_404_both_endpoints(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון", username="dana")

    other = (
        await db.execute(
            select(Branch.id).where(Branch.region != "צפון").order_by(Branch.id).limit(1)
        )
    ).scalar_one()

    assert (await client.get(f"/api/branches/{other}/summary")).status_code == 404
    assert (await client.get(f"/api/branches/{other}/charts")).status_code == 404


@pytest.mark.asyncio
async def test_nonexistent_branch_404_both_endpoints(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.NATIONAL_MANAGER)

    assert (await client.get("/api/branches/999999/summary")).status_code == 404
    assert (await client.get("/api/branches/999999/charts")).status_code == 404


@pytest.mark.asyncio
async def test_anonymous_401_both_endpoints(client):
    assert (await client.get("/api/branches/1/summary")).status_code == 401
    assert (await client.get("/api/branches/1/charts")).status_code == 401


@pytest.mark.asyncio
async def test_critical_hvac_finding_reflected_in_summary(client, db):
    await persist_fleet(db, seed=1)

    stmt = (
        select(Branch, MonitoringPoint)
        .join(Equipment, Equipment.branch_id == Branch.id)
        .join(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
        .where(Equipment.system == BuildingSystem.HVAC)
        .order_by(Branch.id, MonitoringPoint.id)
        .limit(1)
    )
    branch, point = (await db.execute(stmt)).first()
    db.add(
        Finding(
            monitoring_point_id=point.id,
            kind=FindingKind.RULE,
            severity=FindingSeverity.CRITICAL,
            closed_at=None,
        )
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get(f"/api/branches/{branch.id}/summary")).json()

    assert body["health"]["systems"]["hvac"]["score"] == 70.0
    # band(70) == "orange" (band() thresholds: >=85 green, >=70 orange, else red);
    # the note is band-mapped per Global Constraints, so score 70 -> orange -> "במעקב".
    assert body["health"]["systems"]["hvac"]["band"] == "orange"
    assert body["system_notes"]["hvac"] == "במעקב"
    assert body["health"]["score"] == 89.5
    assert body["health"]["band"] == "green"


@pytest.mark.asyncio
async def test_regional_in_region_ok(client, db):
    """REGIONAL_MANAGER with region צפון can access branches in that region."""
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון", username="dana")

    # Find one branch in צפון
    branch_id = (
        await db.execute(
            select(Branch.id).where(Branch.region == "צפון").order_by(Branch.id).limit(1)
        )
    ).scalar_one()

    # GET /api/branches/{id}/summary → 200, region == "צפון"
    summary_resp = await client.get(f"/api/branches/{branch_id}/summary")
    assert summary_resp.status_code == 200
    summary = summary_resp.json()
    assert summary["branch"]["region"] == "צפון"

    # GET /api/branches/{id}/charts → 200
    charts_resp = await client.get(f"/api/branches/{branch_id}/charts")
    assert charts_resp.status_code == 200


@pytest.mark.asyncio
async def test_ups_impedance_warn_true_path(client, db):
    """UPS impedance with value > replace_line triggers warn=True."""
    await persist_fleet(db, seed=1)

    # Find a UPS equipment with ups_impedance monitoring point
    stmt = (
        select(Equipment.id, MonitoringPoint.id)
        .join(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
        .where(
            Equipment.system == BuildingSystem.UPS,
            Equipment.kind == "ups",
            MonitoringPoint.parameter == "ups_impedance",
        )
        .limit(1)
    )
    result = (await db.execute(stmt)).first()
    assert result is not None, "No UPS equipment with ups_impedance monitoring point found"
    equipment_id, point_id = result

    # Update equipment baseline to 5.0
    await db.execute(
        update(Equipment)
        .where(Equipment.id == equipment_id)
        .values(baseline={"ups_impedance_baseline": 5.0})
    )
    await db.commit()

    # Insert a reading with value > replace_line (5.0 * 1.15 = 5.75)
    now = datetime.now(UTC)
    db.add(Reading(ts=now, point_id=point_id, value=6.5, quality=0))
    await db.commit()

    # Refresh CAggs (call private function with comment)
    # This is required to ensure readings_daily CA is updated from raw readings
    await _refresh_caggs(db)

    # GET charts as NATIONAL_MANAGER
    await login_as(client, db, Role.NATIONAL_MANAGER)
    branch = (
        await db.execute(
            select(Branch).join(Equipment).where(Equipment.id == equipment_id).limit(1)
        )
    ).scalar_one()
    charts_resp = await client.get(f"/api/branches/{branch.id}/charts")
    assert charts_resp.status_code == 200
    charts = charts_resp.json()

    # Verify ups_impedance entry has warn=True
    assert len(charts["ups_impedance"]) > 0
    ups_series = [s for s in charts["ups_impedance"] if s["baseline"] == 5.0]
    assert len(ups_series) > 0, "No UPS series with baseline=5.0 found"

    series = ups_series[0]
    assert series["baseline"] == 5.0
    assert series["replace_line"] == 5.75
    assert series["warn"] is True


# --- warp_factor exposure (Plan 7 Task 3) ------------------------------------


@pytest.mark.asyncio
async def test_charts_expose_warp_factor_when_equipment_tagged(client, db):
    """`Equipment.baseline["warp"]` surfaces as `warp_factor` on both the
    vibration and ups_impedance series of the tagged equipment's point;
    untagged series in the same response stay `null`.
    """
    await persist_fleet(db, seed=1)
    now = datetime.now(UTC)
    await backfill_history(db, seed=1, now=now, daily_days=200, hourly_days=2, minute_hours=1)
    branch_id = await _first_branch_id(db)

    vib_equipment_id = (
        await db.execute(
            select(Equipment.id)
            .join(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
            .where(Equipment.branch_id == branch_id, MonitoringPoint.parameter == "vibration_rms")
            .limit(1)
        )
    ).scalar_one()
    ups_equipment_id = (
        await db.execute(
            select(Equipment.id)
            .join(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
            .where(Equipment.branch_id == branch_id, MonitoringPoint.parameter == "ups_impedance")
            .limit(1)
        )
    ).scalar_one()

    await db.execute(
        update(Equipment).where(Equipment.id == vib_equipment_id).values(baseline={"warp": 2016.0})
    )
    await db.execute(
        update(Equipment)
        .where(Equipment.id == ups_equipment_id)
        .values(baseline={"ups_impedance_baseline": 8.0, "warp": 500.0})
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get(f"/api/branches/{branch_id}/charts")).json()

    assert len(body["vibration"]) >= 2, "need at least one tagged + one untagged vibration series"
    vib_series_by_warp = [s["warp_factor"] for s in body["vibration"]]
    assert 2016.0 in vib_series_by_warp
    assert None in vib_series_by_warp

    assert len(body["ups_impedance"]) >= 1
    ups_series_warps = [s["warp_factor"] for s in body["ups_impedance"]]
    assert 500.0 in ups_series_warps


@pytest.mark.asyncio
async def test_charts_warp_factor_null_when_untagged(client, db):
    await persist_fleet(db, seed=1)
    now = datetime.now(UTC)
    await backfill_history(db, seed=1, now=now, daily_days=200, hourly_days=2, minute_hours=1)
    await login_as(client, db, Role.NATIONAL_MANAGER)
    branch_id = await _first_branch_id(db)

    body = (await client.get(f"/api/branches/{branch_id}/charts")).json()

    assert body["vibration"], "expected at least one vibration series"
    for series in body["vibration"]:
        assert series["warp_factor"] is None
    for series in body["ups_impedance"]:
        assert series["warp_factor"] is None
