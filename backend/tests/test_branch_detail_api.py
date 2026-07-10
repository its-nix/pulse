"""Branch summary + charts API tests (Plan 4 Task 1, PRD §4.1-§4.2)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BuildingSystem, Equipment, MonitoringPoint
from app.models.user import Role
from app.simulator.backfill import backfill_history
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
