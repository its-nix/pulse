"""`GET /api/situation` endpoint tests (Plan 10 Task 6) — the region/role
matrix that gates composition-doesn't-leak.

Unlike `test_situation_scope.py`/`test_situation_feed_leaf.py`/
`test_situation_feed_aggregate.py`/`test_situation_rail.py` (which exercise
each Task 1-5 building block in isolation against the `db` fixture), this
file drives the assembled endpoint through the real HTTP client + login flow
(mirrors `test_overview_api.py`'s pattern) — the only place all five layers
compose together and the only place a cross-region leak could actually slip
past to a caller.
"""

import pytest
from sqlalchemy import select

from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.insight import InsightCard, InsightCategory
from app.models.user import Role
from app.simulator.build import persist_fleet
from tests.helpers import login_as

# --- local factories (mirrors test_situation_feed_aggregate.py's) ---------------


async def _pick_branch_equipment(db, region: Region) -> tuple[Branch, Equipment, MonitoringPoint]:
    stmt = (
        select(Branch, Equipment, MonitoringPoint)
        .join(Equipment, Equipment.branch_id == Branch.id)
        .join(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
        .where(Branch.region == region, Equipment.system == BuildingSystem.HVAC)
        .order_by(Branch.id, MonitoringPoint.id)
        .limit(1)
    )
    row = (await db.execute(stmt)).first()
    return row.Branch, row.Equipment, row.MonitoringPoint


async def _bare_critical_finding(db, equipment: Equipment) -> None:
    """An extra CRITICAL finding on `equipment`, no materialized Alert — just
    piles onto the branch's deduction so its OVERALL score crosses into red
    (mirrors `test_situation_feed_aggregate.py`'s helper of the same name).
    """
    point = MonitoringPoint(
        equipment_id=equipment.id, parameter="vibration_rms", unit="mm/s", nominal=1.0
    )
    db.add(point)
    await db.flush()
    db.add(
        Finding(
            monitoring_point_id=point.id,
            kind=FindingKind.RULE,
            severity=FindingSeverity.CRITICAL,
            details={"rule": "vibration_rms", "parameter": "vibration_rms"},
        )
    )
    await db.flush()


async def make_red_branch_with_critical_alert(
    db, region: Region, title: str
) -> tuple[Branch, Alert]:
    """One branch of `region` pushed into the red band (3 critical findings
    on the same equipment/system), with one of them materialized as an open
    Alert so it also shows up as a leaf/scope feed item.
    """
    branch, equipment, _point = await _pick_branch_equipment(db, region)
    await _bare_critical_finding(db, equipment)
    await _bare_critical_finding(db, equipment)

    point = MonitoringPoint(
        equipment_id=equipment.id, parameter="vibration_rms", unit="mm/s", nominal=1.0
    )
    db.add(point)
    await db.flush()
    finding = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.RULE,
        severity=FindingSeverity.CRITICAL,
        details={"rule": "vibration_rms", "parameter": "vibration_rms"},
    )
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id,
        branch_id=branch.id,
        equipment_id=equipment.id,
        severity=AlertSeverity.CRITICAL,
        status=AlertStatus.OPEN,
        title=title,
        explanation="חריגה קריטית.",
        recommended_action="בדוק מיידית.",
        narration_source="template",
        repeat_count=1,
    )
    db.add(alert)
    await db.flush()
    return branch, alert


def make_card(
    db,
    *,
    branch_id: int | None = None,
    value_ils: int | None = 10_000,
    category: InsightCategory = InsightCategory.FLEET_TREND,
    title: str = "תובנה לבדיקה",
) -> InsightCard:
    card = InsightCard(
        category=category,
        title=title,
        body="גוף התובנה עם פירוט מלא של הממצא לצורך בדיקה.",
        value_ils=value_ils,
        figures={},
        branch_id=branch_id,
    )
    db.add(card)
    return card


# --- national manager: full envelope + level->feed dispatch ---------------------


@pytest.mark.asyncio
async def test_national_manager_scope_national_full_envelope(client, db):
    await persist_fleet(db, seed=1)
    branch, _alert = await make_red_branch_with_critical_alert(
        db, Region.NORTH, "כשל קריטי ארצי"
    )
    make_card(db, branch_id=None, value_ils=25_000)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get("/api/situation?scope=national")
    assert resp.status_code == 200
    body = resp.json()

    assert set(body.keys()) == {
        "scope", "breadcrumb", "verdict", "feed", "rail", "snapshot", "branches"
    }
    assert body["scope"] == {"level": "national", "id": "national"}
    assert body["breadcrumb"] == [{"label": "תמונת מצב ארצית", "scope": "national"}]
    assert body["verdict"]["title"] == "הצי הארצי"
    assert body["verdict"]["kpis"] != []

    kinds = {item["kind"] for item in body["feed"]}
    assert "scope" in kinds
    assert "pattern" in kinds
    scope_item = next(i for i in body["feed"] if i["kind"] == "scope")
    assert scope_item["id"] == f"branch:{branch.id}"
    assert scope_item["target_scope"] == f"branch:{branch.id}"

    assert body["rail"]["children_title"] == "פירוק לפי אזור"
    assert len(body["rail"]["children"]) == 4


@pytest.mark.asyncio
async def test_national_manager_scope_branch_leaf_feed_and_system_rail(client, db):
    await persist_fleet(db, seed=1)
    branch, alert = await make_red_branch_with_critical_alert(db, Region.CENTER, "כשל מדחס")
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get(f"/api/situation?scope=branch:{branch.id}")
    assert resp.status_code == 200
    body = resp.json()

    assert body["scope"] == {"level": "branch", "id": f"branch:{branch.id}"}
    assert any(item["id"] == f"alert:{alert.id}" for item in body["feed"])
    assert all(item["kind"] in {"alert", "forecast"} for item in body["feed"])
    assert body["rail"]["children_title"] == "פירוק לפי מערכת"
    assert len(body["rail"]["children"]) == 4


@pytest.mark.asyncio
async def test_national_manager_scope_region_its_branches_only(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.NATIONAL_MANAGER)

    resp = await client.get("/api/situation?scope=region:צפון")
    assert resp.status_code == 200
    body = resp.json()

    assert body["scope"] == {"level": "region", "id": "region:צפון"}
    north_ids = set(
        (await db.execute(select(Branch.id).where(Branch.region == Region.NORTH)))
        .scalars()
        .all()
    )
    tile_ids = {int(c["target_scope"].removeprefix("branch:")) for c in body["rail"]["children"]}
    assert tile_ids == north_ids


@pytest.mark.asyncio
async def test_equipment_scope_leaf_feed_for_that_equipment(client, db):
    await persist_fleet(db, seed=1)
    branch, equipment, point = await _pick_branch_equipment(db, Region.JERUSALEM)
    finding = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.RULE,
        severity=FindingSeverity.WARNING,
        details={"rule": "vibration_rms", "parameter": "vibration_rms"},
    )
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id,
        branch_id=branch.id,
        equipment_id=equipment.id,
        severity=AlertSeverity.WARNING,
        status=AlertStatus.OPEN,
        title="אזהרת רעידות",
        explanation="חריגה.",
        recommended_action="בדוק.",
        narration_source="template",
        repeat_count=1,
    )
    db.add(alert)
    await db.flush()
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get(f"/api/situation?scope=equipment:{equipment.id}")
    assert resp.status_code == 200
    body = resp.json()

    assert body["scope"] == {"level": "equipment", "id": f"equipment:{equipment.id}"}
    assert any(item["id"] == f"alert:{alert.id}" for item in body["feed"])
    assert body["breadcrumb"][-1]["label"] == equipment.label


# --- regional manager: role-default + anti-leak (the key gate) ------------------


@pytest.mark.asyncio
async def test_regional_manager_no_scope_defaults_to_own_region(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון")

    resp = await client.get("/api/situation")
    assert resp.status_code == 200
    body = resp.json()
    assert body["scope"] == {"level": "region", "id": "region:צפון"}

    north_ids = set(
        (await db.execute(select(Branch.id).where(Branch.region == Region.NORTH)))
        .scalars()
        .all()
    )
    tile_ids = {int(c["target_scope"].removeprefix("branch:")) for c in body["rail"]["children"]}
    assert tile_ids == north_ids


@pytest.mark.asyncio
async def test_regional_manager_never_leaks_branch_outside_their_region(client, db):
    """The composition-doesn't-leak gate: a regional manager's `national` AND
    `region:<theirs>` responses must never surface another region's branch —
    not as a scope-item, not as a rail child tile, not anywhere in the raw
    response body — and an out-of-region branch id 404s IDENTICALLY to a
    nonexistent one.
    """
    await persist_fleet(db, seed=1)
    _north_branch, _north_alert = await make_red_branch_with_critical_alert(
        db, Region.NORTH, "כשל צפון"
    )
    center_branch, center_alert = await make_red_branch_with_critical_alert(
        db, Region.CENTER, "כשל מרכז — לא לצפון"
    )
    make_card(db, branch_id=None, value_ils=30_000, title="תובנה ארצית")
    make_card(db, branch_id=center_branch.id, value_ils=40_000, title="תובנה של מרכז בלבד")
    await db.commit()

    north_ids = set(
        (await db.execute(select(Branch.id).where(Branch.region == Region.NORTH)))
        .scalars()
        .all()
    )
    north_branch_scopes = {f"branch:{bid}" for bid in north_ids}

    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון")

    for scope_param in ("national", "region:צפון"):
        resp = await client.get(f"/api/situation?scope={scope_param}")
        assert resp.status_code == 200
        body = resp.json()

        for item in body["feed"]:
            if item["kind"] == "scope":
                assert item["id"] in north_branch_scopes
                assert item["target_scope"] in north_branch_scopes
        for tile in body["rail"]["children"]:
            if tile["target_scope"].startswith("branch:"):
                assert tile["target_scope"] in north_branch_scopes

        # Blunt but decisive: the center branch/alert must never appear
        # anywhere in the raw response, under any key.
        assert f"branch:{center_branch.id}" not in resp.text
        assert center_alert.title not in resp.text
        assert "תובנה של מרכז בלבד" not in resp.text

    resp_out_of_region = await client.get(f"/api/situation?scope=branch:{center_branch.id}")
    resp_nonexistent = await client.get("/api/situation?scope=branch:999999999")
    assert resp_out_of_region.status_code == resp_nonexistent.status_code == 404
    assert resp_out_of_region.json() == resp_nonexistent.json() == {"detail": "not_found"}


@pytest.mark.asyncio
async def test_null_region_regional_user_fails_closed_no_leak_no_500(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.REGIONAL_MANAGER, region=None)

    resp = await client.get("/api/situation")
    assert resp.status_code == 200
    body = resp.json()
    assert body["feed"] == []
    assert body["rail"]["children"] == []
    assert body["verdict"]["kpis"] == [] or all(
        k["value"] in ("0", "₪0") for k in body["verdict"]["kpis"]
    )


# --- technician / executive -----------------------------------------------------


@pytest.mark.asyncio
async def test_technician_no_scope_defaults_to_mywork(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.TECHNICIAN, region="צפון")

    resp = await client.get("/api/situation")
    assert resp.status_code == 200
    body = resp.json()
    assert body["scope"] == {"level": "mywork", "id": "mywork"}
    assert body["breadcrumb"] == [{"label": "העבודות שלי", "scope": "mywork"}]


@pytest.mark.asyncio
async def test_executive_scope_national_no_primary_actions(client, db):
    await persist_fleet(db, seed=1)
    _branch, _alert = await make_red_branch_with_critical_alert(db, Region.SOUTH, "כשל דרום")
    make_card(db, branch_id=None, value_ils=15_000)
    await db.commit()

    await login_as(client, db, Role.EXECUTIVE)
    resp = await client.get("/api/situation?scope=national")
    assert resp.status_code == 200
    body = resp.json()

    assert len(body["feed"]) > 0
    assert all(item["primary_action"] is None for item in body["feed"])


# --- malformed scope --------------------------------------------------------------


@pytest.mark.asyncio
async def test_malformed_scope_400(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.NATIONAL_MANAGER)

    resp = await client.get("/api/situation?scope=@@@")
    assert resp.status_code == 400
    assert resp.json()["detail"] == "bad_scope"


@pytest.mark.asyncio
async def test_situation_anonymous_401(client):
    assert (await client.get("/api/situation")).status_code == 401
