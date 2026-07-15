"""Work-plan module API tests (Plan 6 Task 3): service-call flow, work-plan
day strip, manual work orders, PATCH status transitions, ai-close chain.
"""

from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.workplan as workplan_module
from app.core.security import hash_password, new_totp_secret
from app.engine.alerts import sync_alerts
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.audit import AuditLog
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.user import Role, User
from app.models.workorder import (
    Assignee,
    AssigneeKind,
    Discipline,
    WorkOrder,
    WorkOrderStatus,
    WorkOrderType,
)
from app.scoring.savings import order_savings
from tests.helpers import login_as

BASE_NOW = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
IL_TZ = ZoneInfo("Asia/Jerusalem")


def today_il() -> date:
    """The service-call/work-plan endpoints use the real wall clock (Israel
    calendar day) for "today", not any injectable `now` — tests that rely on
    "today" behavior (rather than an explicit `?day=` query param) must
    compare against this, not `BASE_NOW` (a fixed fixture timestamp used only
    for hand-crafted Alert/Finding `opened_at` values).
    """
    return datetime.now(UTC).astimezone(IL_TZ).date()


# --- fixtures ----------------------------------------------------------------


async def make_branch(db, region: Region = Region.CENTER) -> Branch:
    branch = Branch(name=f"branch-{uuid4()}-{region}", region=region,
                     size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.flush()
    return branch


async def make_equipment(
    db, branch: Branch, system: BuildingSystem = BuildingSystem.HVAC
) -> Equipment:
    eq = Equipment(branch_id=branch.id, system=system, kind="panel", label="מדחס 1", baseline={})
    db.add(eq)
    await db.flush()
    return eq


async def make_alert(
    db,
    branch: Branch,
    equipment: Equipment,
    *,
    status: AlertStatus = AlertStatus.OPEN,
    opened_at: datetime = BASE_NOW,
) -> Alert:
    point = MonitoringPoint(equipment_id=equipment.id, parameter="vibration_rms",
                             unit="mm/s", nominal=1.0)
    db.add(point)
    await db.flush()
    finding = Finding(
        monitoring_point_id=point.id, kind=FindingKind.RULE, severity=FindingSeverity.WARNING,
        details={"rule": "vibration_rms", "parameter": "vibration_rms"}, opened_at=opened_at,
    )
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id, branch_id=branch.id, equipment_id=equipment.id,
        severity="warning", status=status, title="עליית רעידות במדחס — חריגה מסף",
        narration_source="template", repeat_count=1, opened_at=opened_at,
        last_seen_at=opened_at, closed_at=opened_at if status == AlertStatus.CLOSED else None,
    )
    db.add(alert)
    await db.flush()
    return alert


async def make_assignee(
    db,
    name: str,
    *,
    disciplines: list[Discipline],
    regions: list[Region],
    kind: AssigneeKind = AssigneeKind.CONTRACTOR,
    user_id: int | None = None,
) -> Assignee:
    a = Assignee(
        name=name, kind=kind,
        disciplines=[d.value for d in disciplines], regions=[r.value for r in regions],
        user_id=user_id,
    )
    db.add(a)
    await db.flush()
    return a


async def make_creator(db) -> int:
    """A throwaway User row to satisfy `WorkOrder.created_by`'s FK — tests that
    don't care who created the order don't need to log in first just to get
    a valid user id.
    """
    user = User(
        username=f"creator-{uuid4()}", password_hash=hash_password("x"),
        totp_secret=new_totp_secret(), role=Role.NATIONAL_MANAGER, region=None,
        display_name="יוצר",
    )
    db.add(user)
    await db.flush()
    return user.id


async def make_work_order(
    db,
    branch: Branch,
    assignee: Assignee,
    *,
    discipline: Discipline = Discipline.HVAC,
    type: WorkOrderType = WorkOrderType.PREVENTIVE,  # noqa: A002 matches PATCH body field name
    status: WorkOrderStatus = WorkOrderStatus.PLANNED,
    day: date | None = None,
    window_start: time = time(9, 0),
    window_end: time = time(11, 0),
    alert_id: int | None = None,
    created_by: int | None = None,
) -> WorkOrder:
    if created_by is None:
        created_by = await make_creator(db)
    wo = WorkOrder(
        branch_id=branch.id, day=day or BASE_NOW.date(), discipline=discipline, type=type,
        status=status,
        window_start=window_start, window_end=window_end, duration_est_min=120,
        assignee_id=assignee.id, alert_id=alert_id, created_by=created_by,
    )
    db.add(wo)
    await db.flush()
    return wo


async def user_id_for(db, username: str) -> int:
    user = (await db.execute(select(User).where(User.username == username))).scalar_one()
    return user.id


# --- service-call flow ---------------------------------------------------------


@pytest.mark.asyncio
async def test_service_call_creates_work_order_and_updates_alert(client, db):
    branch = await make_branch(db, Region.CENTER)
    eq = await make_equipment(db, branch, BuildingSystem.HVAC)
    alert = await make_alert(db, branch, eq)
    assignee = await make_assignee(
        db, "קבלן מיזוג ארצי", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.post(f"/api/alerts/{alert.id}/service-call")
    assert resp.status_code == 200
    body = resp.json()
    assert body["type"] == "ai"
    assert body["status"] == "planned"
    assert body["discipline"] == "hvac"
    assert body["branch_id"] == branch.id
    assert body["day"] == today_il().isoformat()
    assert body["duration_est_min"] == 120
    assert body["assignee_id"] == assignee.id
    assert body["assignee_name"] == assignee.name
    assert body["supervisor"] is None
    assert body["alert_id"] == alert.id

    # window: next full hour -> +2h
    ws = time.fromisoformat(body["window_start"])
    we = time.fromisoformat(body["window_end"])
    assert ws.minute == 0
    assert we.minute == 0

    await db.refresh(alert)
    assert alert.status == AlertStatus.SERVICE_CALL_CREATED

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "service_call_created"))
    ).scalars().all()
    assert len(audit) == 1
    assert audit[0].details == {"alert_id": alert.id, "work_order_id": body["id"]}


@pytest.mark.asyncio
async def test_service_call_discipline_mapping(client, db):
    cases = [
        (BuildingSystem.HVAC, "hvac"),
        (BuildingSystem.ELECTRICAL, "electrical"),
        (BuildingSystem.UPS, "ups"),
        (BuildingSystem.ENVIRONMENT, "plumbing"),
    ]
    branch = await make_branch(db, Region.CENTER)
    await make_assignee(
        db, "קבלן כללי",
        disciplines=[Discipline.HVAC, Discipline.ELECTRICAL, Discipline.UPS, Discipline.PLUMBING],
        regions=[Region.CENTER],
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    for system, expected_discipline in cases:
        eq = await make_equipment(db, branch, system)
        alert = await make_alert(db, branch, eq)
        await db.commit()
        resp = await client.post(f"/api/alerts/{alert.id}/service-call")
        assert resp.status_code == 200
        assert resp.json()["discipline"] == expected_discipline


@pytest.mark.asyncio
async def test_service_call_auto_assign_deterministic_first_match_by_id(client, db):
    branch = await make_branch(db, Region.CENTER)
    eq = await make_equipment(db, branch, BuildingSystem.HVAC)
    alert = await make_alert(db, branch, eq)
    # wrong discipline
    await make_assignee(db, "א", disciplines=[Discipline.ELECTRICAL], regions=[Region.CENTER])
    # wrong region
    await make_assignee(db, "ב", disciplines=[Discipline.HVAC], regions=[Region.NORTH])
    # first correct match (lower id)
    first = await make_assignee(db, "ג", disciplines=[Discipline.HVAC], regions=[Region.CENTER])
    # also matches, higher id -> must NOT be picked
    await make_assignee(db, "ד", disciplines=[Discipline.HVAC], regions=[Region.CENTER])
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.post(f"/api/alerts/{alert.id}/service-call")
    assert resp.status_code == 200
    assert resp.json()["assignee_id"] == first.id


@pytest.mark.asyncio
async def test_service_call_409_no_assignee_available(client, db):
    branch = await make_branch(db, Region.CENTER)
    eq = await make_equipment(db, branch, BuildingSystem.HVAC)
    alert = await make_alert(db, branch, eq)
    # covers discipline but wrong region
    await make_assignee(db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.NORTH])
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.post(f"/api/alerts/{alert.id}/service-call")
    assert resp.status_code == 409
    assert resp.json()["detail"] == "no_assignee_available"


@pytest.mark.asyncio
async def test_service_call_409_when_alert_closed(client, db):
    branch = await make_branch(db, Region.CENTER)
    eq = await make_equipment(db, branch, BuildingSystem.HVAC)
    alert = await make_alert(db, branch, eq, status=AlertStatus.CLOSED)
    await make_assignee(db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER])
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.post(f"/api/alerts/{alert.id}/service-call")
    assert resp.status_code == 409
    assert resp.json()["detail"] == "alert_not_open"


@pytest.mark.asyncio
async def test_service_call_409_on_repeat_call_alert_no_longer_open(client, db):
    """The natural path: the first call flips `alert.status` to
    `service_call_created`, so a second call is rejected by the `status !=
    OPEN` check before it ever re-examines `WorkOrder.alert_id`.
    """
    branch = await make_branch(db, Region.CENTER)
    eq = await make_equipment(db, branch, BuildingSystem.HVAC)
    alert = await make_alert(db, branch, eq)
    await make_assignee(db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER])
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    first = await client.post(f"/api/alerts/{alert.id}/service-call")
    assert first.status_code == 200

    second = await client.post(f"/api/alerts/{alert.id}/service-call")
    assert second.status_code == 409
    assert second.json()["detail"] == "alert_not_open"


@pytest.mark.asyncio
async def test_service_call_409_duplicate_work_order_defensive_backstop(client, db):
    """Defensive backstop: even if `alert.status` were somehow still OPEN
    while a WorkOrder already references it (shouldn't happen via this API,
    but the DB-level unique `alert_id` FK is the real backstop — this proves
    the API returns a clean 409 body instead of surfacing an IntegrityError).
    """
    branch = await make_branch(db, Region.CENTER)
    eq = await make_equipment(db, branch, BuildingSystem.HVAC)
    alert = await make_alert(db, branch, eq)
    assignee = await make_assignee(
        db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    await make_work_order(
        db, branch, assignee, type=WorkOrderType.AI, alert_id=alert.id,
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.post(f"/api/alerts/{alert.id}/service-call")
    assert resp.status_code == 409
    assert resp.json()["detail"] == "alert_already_has_work_order"


@pytest.mark.asyncio
async def test_service_call_concurrent_race_returns_409_not_500(client, db, db_url, monkeypatch):
    """Regression for the task-3 review's "concurrent service-call race":
    two requests can both pass the pre-insert `WorkOrder.alert_id` guard
    before either commits (a real TOCTOU window under real per-request
    pooled sessions -- see `app/core/db.py`), so the loser's own `flush()`
    hits the DB's unique `work_orders_alert_id_key` constraint. That must
    translate to the same clean 409 the fast pre-check returns, not an
    unhandled 500.

    True concurrency (two independent live requests both genuinely in
    flight) isn't reproducible through this repo's `client` fixture: every
    request is pinned to one shared `AsyncSession` (see `conftest.py`),
    which serializes logical requests well before the critical section --
    confirmed by the review, which had to reach for two independent raw
    sessions to reproduce this at all. This test does the same: it
    monkeypatches `_pick_assignee` (the call `create_service_call` makes
    immediately *after* its pre-check, immediately *before* its own insert)
    to, from a second independent session/connection against the same
    database, insert-and-commit the "other" concurrent request's WorkOrder
    for this exact alert right there -- so this request's own `db.flush()`
    then hits a *real* Postgres `UniqueViolationError`, not a mocked one,
    at the exact call site the fix wraps.
    """
    branch = await make_branch(db, Region.CENTER)
    eq = await make_equipment(db, branch, BuildingSystem.HVAC)
    alert = await make_alert(db, branch, eq)
    assignee = await make_assignee(
        db, "קבלן מיזוג ארצי", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    creator_id = await make_creator(db)
    await db.commit()

    # Capture plain ids up front: the endpoint's own `db.rollback()` (inside
    # the except branch under test) expires every object tracked by the
    # shared `db` session's identity map, including these -- and a raw
    # attribute access on an expired instance outside the session's own
    # async API raises `MissingGreenlet`. Ids are immutable, so grabbing them
    # now sidesteps that entirely.
    branch_id, alert_id, assignee_id = branch.id, alert.id, assignee.id

    engine = create_async_engine(db_url, poolclass=None)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    real_pick_assignee = workplan_module._pick_assignee

    async def racing_pick_assignee(db_arg, discipline, region_value):
        # Runs at the exact point in `create_service_call` where our own
        # request has already passed the pre-check SELECT but hasn't yet
        # inserted its own WorkOrder -- simulate the concurrent winner
        # committing its WorkOrder for this alert right in that window.
        async with maker() as other:
            other.add(
                WorkOrder(
                    branch_id=branch_id, day=today_il(), discipline=Discipline.HVAC,
                    type=WorkOrderType.AI, status=WorkOrderStatus.PLANNED,
                    window_start=time(9, 0), window_end=time(11, 0), duration_est_min=120,
                    assignee_id=assignee_id, alert_id=alert_id, created_by=creator_id,
                )
            )
            await other.commit()
        return await real_pick_assignee(db_arg, discipline, region_value)

    monkeypatch.setattr(workplan_module, "_pick_assignee", racing_pick_assignee)

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.post(f"/api/alerts/{alert_id}/service-call")

    assert resp.status_code == 409
    assert resp.json()["detail"] == "alert_already_has_work_order"

    # Nothing from the losing request survives: exactly the winner's single
    # WorkOrder exists, `alert.status` is untouched by the loser (still
    # OPEN -- the winner in this test only inserted a WorkOrder, it never
    # ran the full endpoint), and no audit row was written for the loser.
    work_orders = (
        await db.execute(select(WorkOrder.id).where(WorkOrder.alert_id == alert_id))
    ).scalars().all()
    assert len(work_orders) == 1

    refreshed_alert = (
        await db.execute(select(Alert).where(Alert.id == alert_id))
    ).scalar_one()
    assert refreshed_alert.status == AlertStatus.OPEN

    audit_rows = (
        await db.execute(select(AuditLog).where(AuditLog.action == "service_call_created"))
    ).scalars().all()
    assert audit_rows == []

    await engine.dispose()


@pytest.mark.asyncio
async def test_service_call_regional_out_of_scope_identical_404(client, db):
    north = await make_branch(db, Region.NORTH)
    eq = await make_equipment(db, north, BuildingSystem.HVAC)
    alert = await make_alert(db, north, eq)
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז")
    resp = await client.post(f"/api/alerts/{alert.id}/service-call")
    assert resp.status_code == 404

    resp_missing = await client.post("/api/alerts/999999/service-call")
    assert resp_missing.status_code == 404
    assert resp_missing.json()["detail"] == resp.json()["detail"]


@pytest.mark.asyncio
async def test_service_call_allowed_for_regional_own_region(client, db):
    branch = await make_branch(db, Region.NORTH)
    eq = await make_equipment(db, branch, BuildingSystem.HVAC)
    alert = await make_alert(db, branch, eq)
    await make_assignee(db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.NORTH])
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון")
    resp = await client.post(f"/api/alerts/{alert.id}/service-call")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_service_call_forbidden_for_technician_and_executive(client, db):
    branch = await make_branch(db, Region.CENTER)
    eq = await make_equipment(db, branch, BuildingSystem.HVAC)
    alert = await make_alert(db, branch, eq)
    await db.commit()

    await login_as(client, db, Role.TECHNICIAN, region="מרכז", username="tech")
    assert (await client.post(f"/api/alerts/{alert.id}/service-call")).status_code == 403

    await login_as(client, db, Role.EXECUTIVE, username="exec")
    assert (await client.post(f"/api/alerts/{alert.id}/service-call")).status_code == 403


# --- GET /api/branches/{id}/work-plan -----------------------------------------


@pytest.mark.asyncio
async def test_work_plan_shape_grouping_and_order(client, db):
    branch = await make_branch(db, Region.CENTER)
    hvac_assignee = await make_assignee(
        db, "קבלן מיזוג", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    lighting_assignee = await make_assignee(
        db, "קבלן תאורה", disciplines=[Discipline.LIGHTING_BUILDING], regions=[Region.CENTER]
    )
    await make_work_order(db, branch, hvac_assignee, discipline=Discipline.HVAC)
    await make_work_order(
        db, branch, lighting_assignee, discipline=Discipline.LIGHTING_BUILDING
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    day_param = BASE_NOW.date().isoformat()
    resp = await client.get(f"/api/branches/{branch.id}/work-plan?day={day_param}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["day"] == BASE_NOW.date().isoformat()
    assert len(body["strip"]) == 7
    assert [g["discipline"] for g in body["groups"]] == ["hvac", "lighting_building"]
    assert body["groups"][0]["label_he"] == "מיזוג אוויר"
    assert body["groups"][1]["label_he"] == "תאורה ומבנה"
    order = body["groups"][0]["orders"][0]
    assert set(order.keys()) == {
        "id", "type", "status", "window_start", "window_end", "duration_est_min",
        "assignee_name", "supervisor", "execution_notes", "alert_id", "alert_title", "can_update",
        "savings_ils",
    }
    assert order["assignee_name"] == hvac_assignee.name
    assert order["can_update"] is True
    # preventive, not-done order: no savings figure yet.
    assert order["savings_ils"] is None


@pytest.mark.asyncio
async def test_work_plan_default_day_is_today(client, db):
    branch = await make_branch(db, Region.CENTER)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get(f"/api/branches/{branch.id}/work-plan")).json()
    assert body["day"] == today_il().isoformat()
    assert [s["day"] for s in body["strip"]] == [
        (today_il() + timedelta(days=offset)).isoformat() for offset in range(-3, 4)
    ]


@pytest.mark.asyncio
async def test_work_plan_only_nonempty_groups(client, db):
    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(
        db, "קבלן מיזוג", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    await make_work_order(db, branch, assignee, discipline=Discipline.HVAC, day=today_il())
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get(f"/api/branches/{branch.id}/work-plan?day={today_il().isoformat()}")
    body = resp.json()
    assert len(body["groups"]) == 1
    assert body["groups"][0]["discipline"] == "hvac"


@pytest.mark.asyncio
async def test_work_plan_day_strip_counts(client, db):
    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(
        db, "קבלן מיזוג", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    today = BASE_NOW.date()
    await make_work_order(db, branch, assignee, day=today)
    await make_work_order(db, branch, assignee, day=today)
    await make_work_order(db, branch, assignee, day=today - timedelta(days=2))
    await make_work_order(db, branch, assignee, day=today + timedelta(days=3))
    # out of the ±3 window
    await make_work_order(db, branch, assignee, day=today + timedelta(days=4))
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get(f"/api/branches/{branch.id}/work-plan?day={today.isoformat()}")).json()
    strip_by_day = {s["day"]: s["count"] for s in body["strip"]}
    assert strip_by_day[today.isoformat()] == 2
    assert strip_by_day[(today - timedelta(days=2)).isoformat()] == 1
    assert strip_by_day[(today + timedelta(days=3)).isoformat()] == 1
    assert (today + timedelta(days=4)).isoformat() not in strip_by_day
    assert len(body["strip"]) == 7


@pytest.mark.asyncio
async def test_work_plan_chips_counts(client, db):
    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(
        db, "קבלן מיזוג", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    await make_work_order(db, branch, assignee, status=WorkOrderStatus.PLANNED, day=today_il())
    await make_work_order(db, branch, assignee, status=WorkOrderStatus.PLANNED, day=today_il())
    await make_work_order(db, branch, assignee, status=WorkOrderStatus.IN_PROGRESS, day=today_il())
    await make_work_order(db, branch, assignee, status=WorkOrderStatus.DONE, day=today_il())
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (
        await client.get(f"/api/branches/{branch.id}/work-plan?day={today_il().isoformat()}")
    ).json()
    assert body["chips"] == {"done": 1, "in_progress": 1, "planned": 2}


@pytest.mark.asyncio
async def test_work_plan_scope_guard_identical_404(client, db):
    north = await make_branch(db, Region.NORTH)
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז")
    resp = await client.get(f"/api/branches/{north.id}/work-plan")
    assert resp.status_code == 404
    resp_missing = await client.get("/api/branches/999999/work-plan")
    assert resp_missing.status_code == 404
    assert resp_missing.json()["detail"] == resp.json()["detail"]


@pytest.mark.asyncio
async def test_work_plan_technician_sees_only_assigned_orders(client, db):
    branch = await make_branch(db, Region.CENTER)
    await login_as(client, db, Role.TECHNICIAN, region="מרכז", username="tech1")
    tech_uid = await user_id_for(db, "tech1")
    my_assignee = await make_assignee(
        db, "אני", disciplines=[Discipline.HVAC], regions=[Region.CENTER],
        kind=AssigneeKind.TECHNICIAN, user_id=tech_uid,
    )
    other_assignee = await make_assignee(
        db, "אחר", disciplines=[Discipline.ELECTRICAL], regions=[Region.CENTER]
    )
    mine = await make_work_order(
        db, branch, my_assignee, discipline=Discipline.HVAC, day=today_il()
    )
    await make_work_order(
        db, branch, other_assignee, discipline=Discipline.ELECTRICAL, day=today_il()
    )
    await db.commit()

    body = (
        await client.get(f"/api/branches/{branch.id}/work-plan?day={today_il().isoformat()}")
    ).json()
    all_order_ids = [o["id"] for g in body["groups"] for o in g["orders"]]
    assert all_order_ids == [mine.id]
    assert [g["discipline"] for g in body["groups"]] == ["hvac"]
    assert body["groups"][0]["orders"][0]["can_update"] is True
    # chips/strip reflect only the technician's own orders too
    assert body["chips"] == {"done": 0, "in_progress": 0, "planned": 1}


@pytest.mark.asyncio
async def test_work_plan_technician_with_no_assignee_sees_empty_plan(client, db):
    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(
        db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    await make_work_order(db, branch, assignee, discipline=Discipline.HVAC)
    await db.commit()

    await login_as(client, db, Role.TECHNICIAN, region="מרכז", username="tech-unlinked")
    resp = await client.get(f"/api/branches/{branch.id}/work-plan")
    assert resp.status_code == 200
    body = resp.json()
    assert body["groups"] == []
    assert body["chips"] == {"done": 0, "in_progress": 0, "planned": 0}
    assert all(s["count"] == 0 for s in body["strip"])


@pytest.mark.asyncio
async def test_work_plan_can_update_false_for_executive(client, db):
    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(
        db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    await make_work_order(db, branch, assignee, discipline=Discipline.HVAC, day=today_il())
    await db.commit()

    await login_as(client, db, Role.EXECUTIVE, username="exec")
    body = (
        await client.get(f"/api/branches/{branch.id}/work-plan?day={today_il().isoformat()}")
    ).json()
    assert body["groups"][0]["orders"][0]["can_update"] is False


# --- POST /api/work-orders -----------------------------------------------------


def _create_body(branch_id: int, assignee_id: int, **overrides) -> dict:
    body = {
        "branch_id": branch_id,
        "day": BASE_NOW.date().isoformat(),
        "discipline": "lighting_building",
        "type": "preventive",
        "window_start": "09:00:00",
        "window_end": "11:00:00",
        "duration_est_min": 120,
        "assignee_id": assignee_id,
    }
    body.update(overrides)
    return body


@pytest.mark.asyncio
async def test_create_work_order_success(client, db):
    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(
        db, "קבלן תאורה", disciplines=[Discipline.LIGHTING_BUILDING], regions=[Region.CENTER]
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post("/api/work-orders", json=_create_body(branch.id, assignee.id))
    assert resp.status_code == 200
    body = resp.json()
    assert body["discipline"] == "lighting_building"
    assert body["type"] == "preventive"
    assert body["status"] == "planned"
    assert body["assignee_name"] == assignee.name

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "work_order_created"))
    ).scalars().all()
    assert len(audit) == 1


@pytest.mark.asyncio
async def test_create_work_order_type_ai_rejected(client, db):
    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(
        db, "קבלן תאורה", disciplines=[Discipline.LIGHTING_BUILDING], regions=[Region.CENTER]
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post(
        "/api/work-orders", json=_create_body(branch.id, assignee.id, type="ai")
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_work_order_assignee_mismatch_discipline_and_region(client, db):
    branch = await make_branch(db, Region.CENTER)
    wrong_discipline = await make_assignee(
        db, "קבלן חשמל", disciplines=[Discipline.ELECTRICAL], regions=[Region.CENTER]
    )
    wrong_region = await make_assignee(
        db, "קבלן תאורה צפון", disciplines=[Discipline.LIGHTING_BUILDING], regions=[Region.NORTH]
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp1 = await client.post(
        "/api/work-orders", json=_create_body(branch.id, wrong_discipline.id)
    )
    assert resp1.status_code == 422
    resp2 = await client.post(
        "/api/work-orders", json=_create_body(branch.id, wrong_region.id)
    )
    assert resp2.status_code == 422
    resp3 = await client.post("/api/work-orders", json=_create_body(branch.id, 999999))
    assert resp3.status_code == 422


@pytest.mark.asyncio
async def test_create_work_order_regional_scoped(client, db):
    north = await make_branch(db, Region.NORTH)
    center = await make_branch(db, Region.CENTER)
    assignee_north = await make_assignee(
        db, "קבלן תאורה צפון", disciplines=[Discipline.LIGHTING_BUILDING], regions=[Region.NORTH]
    )
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון")
    ok = await client.post("/api/work-orders", json=_create_body(north.id, assignee_north.id))
    assert ok.status_code == 200

    out_of_scope = await client.post(
        "/api/work-orders", json=_create_body(center.id, assignee_north.id)
    )
    assert out_of_scope.status_code == 404


@pytest.mark.asyncio
async def test_create_work_order_forbidden_for_technician_and_executive(client, db):
    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(
        db, "קבלן תאורה", disciplines=[Discipline.LIGHTING_BUILDING], regions=[Region.CENTER]
    )
    await db.commit()

    await login_as(client, db, Role.TECHNICIAN, region="מרכז", username="tech")
    assert (
        await client.post("/api/work-orders", json=_create_body(branch.id, assignee.id))
    ).status_code == 403

    await login_as(client, db, Role.EXECUTIVE, username="exec")
    assert (
        await client.post("/api/work-orders", json=_create_body(branch.id, assignee.id))
    ).status_code == 403


# --- PATCH /api/work-orders/{id} -----------------------------------------------


@pytest.mark.asyncio
async def test_patch_valid_transition_chain(client, db):
    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(
        db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    wo = await make_work_order(db, branch, assignee)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp1 = await client.patch(f"/api/work-orders/{wo.id}", json={"status": "in_progress"})
    assert resp1.status_code == 200
    assert resp1.json()["status"] == "in_progress"

    resp2 = await client.patch(
        f"/api/work-orders/{wo.id}", json={"status": "done", "execution_notes": "בוצע תקין"}
    )
    assert resp2.status_code == 200
    body = resp2.json()
    assert body["status"] == "done"
    assert body["execution_notes"] == "בוצע תקין"
    assert body["closed_at"] is not None


@pytest.mark.asyncio
async def test_patch_skipping_transition_is_409(client, db):
    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(
        db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    wo = await make_work_order(db, branch, assignee)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.patch(
        f"/api/work-orders/{wo.id}", json={"status": "done", "execution_notes": "x"}
    )
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_patch_backwards_transition_is_409(client, db):
    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(
        db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    wo = await make_work_order(db, branch, assignee, status=WorkOrderStatus.IN_PROGRESS)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.patch(f"/api/work-orders/{wo.id}", json={"status": "planned"})
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_patch_done_requires_nonempty_notes(client, db):
    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(
        db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    wo = await make_work_order(db, branch, assignee, status=WorkOrderStatus.IN_PROGRESS)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp_missing = await client.patch(f"/api/work-orders/{wo.id}", json={"status": "done"})
    assert resp_missing.status_code == 422

    resp_blank = await client.patch(
        f"/api/work-orders/{wo.id}", json={"status": "done", "execution_notes": "   "}
    )
    assert resp_blank.status_code == 422


@pytest.mark.asyncio
async def test_patch_technician_assigned_only(client, db):
    branch = await make_branch(db, Region.CENTER)
    await login_as(client, db, Role.TECHNICIAN, region="מרכז", username="tech1")
    tech_uid = await user_id_for(db, "tech1")
    my_assignee = await make_assignee(
        db, "אני", disciplines=[Discipline.HVAC], regions=[Region.CENTER],
        kind=AssigneeKind.TECHNICIAN, user_id=tech_uid,
    )
    other_assignee = await make_assignee(
        db, "אחר", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    mine = await make_work_order(db, branch, my_assignee)
    not_mine = await make_work_order(db, branch, other_assignee)
    await db.commit()

    ok = await client.patch(f"/api/work-orders/{mine.id}", json={"status": "in_progress"})
    assert ok.status_code == 200

    not_found = await client.patch(
        f"/api/work-orders/{not_mine.id}", json={"status": "in_progress"}
    )
    assert not_found.status_code == 404
    missing = await client.patch("/api/work-orders/999999", json={"status": "in_progress"})
    assert missing.status_code == 404
    assert missing.json()["detail"] == not_found.json()["detail"]


@pytest.mark.asyncio
async def test_patch_regional_scoped_to_own_region(client, db):
    north = await make_branch(db, Region.NORTH)
    center = await make_branch(db, Region.CENTER)
    assignee_north = await make_assignee(
        db, "קבלן צפון", disciplines=[Discipline.HVAC], regions=[Region.NORTH]
    )
    assignee_center = await make_assignee(
        db, "קבלן מרכז", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    north_wo = await make_work_order(db, north, assignee_north)
    center_wo = await make_work_order(db, center, assignee_center)
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון")
    ok = await client.patch(f"/api/work-orders/{north_wo.id}", json={"status": "in_progress"})
    assert ok.status_code == 200

    out_of_scope = await client.patch(
        f"/api/work-orders/{center_wo.id}", json={"status": "in_progress"}
    )
    assert out_of_scope.status_code == 404


@pytest.mark.asyncio
async def test_patch_forbidden_for_executive(client, db):
    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(
        db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    wo = await make_work_order(db, branch, assignee)
    await db.commit()

    await login_as(client, db, Role.EXECUTIVE, username="exec")
    resp = await client.patch(f"/api/work-orders/{wo.id}", json={"status": "in_progress"})
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_patch_done_on_ai_order_closes_linked_alert(client, db):
    branch = await make_branch(db, Region.CENTER)
    eq = await make_equipment(db, branch, BuildingSystem.HVAC)
    alert = await make_alert(db, branch, eq)
    await make_assignee(db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER])
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    sc = await client.post(f"/api/alerts/{alert.id}/service-call")
    wo_id = sc.json()["id"]

    await client.patch(f"/api/work-orders/{wo_id}", json={"status": "in_progress"})
    done = await client.patch(
        f"/api/work-orders/{wo_id}", json={"status": "done", "execution_notes": "תוקן"}
    )
    assert done.status_code == 200

    await db.refresh(alert)
    assert alert.status == AlertStatus.CLOSED
    assert alert.closed_reason == "work_order"
    assert alert.closed_at is not None

    finding = (
        await db.execute(select(Finding).where(Finding.id == alert.finding_id))
    ).scalar_one()
    assert finding.closed_at is None  # left open per brief (hysteresis owns it)

    audit = (
        await db.execute(
            select(AuditLog).where(AuditLog.action == "alert_closed", AuditLog.entity == "alert")
        )
    ).scalars().all()
    assert len(audit) == 1
    assert audit[0].details == {"alert_id": alert.id, "work_order_id": wo_id, "via": "work_order"}


@pytest.mark.asyncio
async def test_patch_done_on_preventive_order_does_not_touch_any_alert(client, db):
    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(
        db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    wo = await make_work_order(db, branch, assignee, type=WorkOrderType.PREVENTIVE,
                                status=WorkOrderStatus.IN_PROGRESS)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.patch(
        f"/api/work-orders/{wo.id}", json={"status": "done", "execution_notes": "בוצע"}
    )
    assert resp.status_code == 200
    audit_alert_closed = (
        await db.execute(select(AuditLog).where(AuditLog.action == "alert_closed"))
    ).scalars().all()
    assert audit_alert_closed == []


@pytest.mark.asyncio
async def test_work_order_closed_via_work_order_never_revives(client, db):
    """Regression (Task 1 predicate): an alert closed_reason='work_order' with
    its Finding still open must survive `sync_alerts` even when another alert
    on the SAME (equipment, rule, severity) key gets auto-closed and the
    revival lookup runs.
    """
    branch = await make_branch(db, Region.CENTER)
    eq = await make_equipment(db, branch, BuildingSystem.HVAC)
    await make_assignee(db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER])

    point_a = MonitoringPoint(
        equipment_id=eq.id, parameter="vibration_rms", unit="mm/s", nominal=1.0
    )
    db.add(point_a)
    await db.flush()
    finding_a = Finding(
        monitoring_point_id=point_a.id, kind=FindingKind.RULE, severity=FindingSeverity.WARNING,
        details={"rule": "vibration_rms", "parameter": "vibration_rms"}, opened_at=BASE_NOW,
    )
    db.add(finding_a)
    await db.commit()

    outcome_a = await sync_alerts(db, now=BASE_NOW)
    assert outcome_a.opened == 1
    alert_a = (
        await db.execute(select(Alert).where(Alert.finding_id == finding_a.id))
    ).scalar_one()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    sc = await client.post(f"/api/alerts/{alert_a.id}/service-call")
    assert sc.status_code == 200
    wo_id = sc.json()["id"]
    await client.patch(f"/api/work-orders/{wo_id}", json={"status": "in_progress"})
    done = await client.patch(
        f"/api/work-orders/{wo_id}", json={"status": "done", "execution_notes": "תוקן"}
    )
    assert done.status_code == 200

    await db.refresh(alert_a)
    assert alert_a.status == AlertStatus.CLOSED
    assert alert_a.closed_reason == "work_order"

    # a second finding on the SAME equipment/rule/severity opens later,
    # materializes as its own alert (alert_a is no longer OPEN so it can't be
    # a dedup target), then closes -> triggers _auto_close's revival lookup.
    point_c = MonitoringPoint(
        equipment_id=eq.id, parameter="vibration_rms", unit="mm/s", nominal=1.0
    )
    db.add(point_c)
    await db.flush()
    t1 = BASE_NOW + timedelta(minutes=10)
    finding_c = Finding(
        monitoring_point_id=point_c.id, kind=FindingKind.RULE, severity=FindingSeverity.WARNING,
        details={"rule": "vibration_rms", "parameter": "vibration_rms"}, opened_at=t1,
    )
    db.add(finding_c)
    await db.commit()

    outcome_c = await sync_alerts(db, now=t1)
    assert outcome_c.opened == 1  # brand new alert, not a dedup sibling of alert_a

    t2 = t1 + timedelta(minutes=5)
    finding_c.closed_at = t2
    await db.commit()

    outcome_close = await sync_alerts(db, now=t2)
    assert outcome_close.closed == 1
    assert outcome_close.revived == 0

    await db.refresh(alert_a)
    assert alert_a.status == AlertStatus.CLOSED
    assert alert_a.closed_reason == "work_order"


# --- savings_ils exposure (Plan 6 Task 4) --------------------------------------


@pytest.mark.asyncio
async def test_service_call_response_savings_ils_null_before_done(client, db):
    branch = await make_branch(db, Region.CENTER)
    eq = await make_equipment(db, branch, BuildingSystem.HVAC)
    alert = await make_alert(db, branch, eq)
    await make_assignee(
        db, "קבלן מיזוג ארצי", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.post(f"/api/alerts/{alert.id}/service-call")
    assert resp.status_code == 200
    # freshly created -> status=planned, not yet realized.
    assert resp.json()["savings_ils"] is None


@pytest.mark.asyncio
async def test_patch_done_on_ai_order_exposes_savings_ils(client, db):
    branch = await make_branch(db, Region.CENTER)
    eq = await make_equipment(db, branch, BuildingSystem.HVAC)
    alert = await make_alert(db, branch, eq)  # make_alert always uses severity=warning
    await make_assignee(db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER])
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    sc = await client.post(f"/api/alerts/{alert.id}/service-call")
    wo_id = sc.json()["id"]
    assert sc.json()["savings_ils"] is None

    await client.patch(f"/api/work-orders/{wo_id}", json={"status": "in_progress"})
    done = await client.patch(
        f"/api/work-orders/{wo_id}", json={"status": "done", "execution_notes": "תוקן"}
    )
    assert done.status_code == 200
    assert done.json()["savings_ils"] == order_savings(AlertSeverity.WARNING)


@pytest.mark.asyncio
async def test_patch_done_on_preventive_order_savings_ils_null(client, db):
    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(
        db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    wo = await make_work_order(db, branch, assignee, type=WorkOrderType.PREVENTIVE,
                                status=WorkOrderStatus.IN_PROGRESS)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.patch(
        f"/api/work-orders/{wo.id}", json={"status": "done", "execution_notes": "בוצע"}
    )
    assert resp.status_code == 200
    assert resp.json()["savings_ils"] is None


@pytest.mark.asyncio
async def test_work_plan_shows_savings_ils_for_done_ai_order(client, db):
    branch = await make_branch(db, Region.CENTER)
    eq = await make_equipment(db, branch, BuildingSystem.HVAC)
    alert = await make_alert(db, branch, eq)
    await make_assignee(db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER])
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    sc = await client.post(f"/api/alerts/{alert.id}/service-call")
    wo_id = sc.json()["id"]
    await client.patch(f"/api/work-orders/{wo_id}", json={"status": "in_progress"})
    await client.patch(
        f"/api/work-orders/{wo_id}", json={"status": "done", "execution_notes": "תוקן"}
    )

    day_param = today_il().isoformat()
    body = (await client.get(f"/api/branches/{branch.id}/work-plan?day={day_param}")).json()
    order = next(o for g in body["groups"] for o in g["orders"] if o["id"] == wo_id)
    assert order["savings_ils"] == order_savings(AlertSeverity.WARNING)


# --- GET /api/work-orders (cross-branch manager list) --------------------------


@pytest.mark.asyncio
async def test_list_work_orders_national_sees_all_branches(client, db):
    center = await make_branch(db, Region.CENTER)
    north = await make_branch(db, Region.NORTH)
    a_center = await make_assignee(
        db, "קבלן מרכז", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    a_north = await make_assignee(
        db, "קבלן צפון", disciplines=[Discipline.HVAC], regions=[Region.NORTH]
    )
    await make_work_order(db, center, a_center, day=today_il())
    await make_work_order(db, north, a_north, day=today_il())
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.get("/api/work-orders")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 2
    assert len(body["items"]) == 2
    branch_names = {item["branch_name"] for item in body["items"]}
    assert branch_names == {center.name, north.name}
    item = body["items"][0]
    # carries the extra list fields
    assert "discipline_label" in item
    assert item["discipline_label"] == "מיזוג אוויר"
    assert item["can_update"] is True


@pytest.mark.asyncio
async def test_list_work_orders_regional_scoped_anti_leak(client, db):
    center = await make_branch(db, Region.CENTER)
    north = await make_branch(db, Region.NORTH)
    a_center = await make_assignee(
        db, "קבלן מרכז", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    a_north = await make_assignee(
        db, "קבלן צפון", disciplines=[Discipline.HVAC], regions=[Region.NORTH]
    )
    mine = await make_work_order(db, center, a_center, day=today_il())
    await make_work_order(db, north, a_north, day=today_il())
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז", username="regional")
    resp = await client.get("/api/work-orders")
    assert resp.status_code == 200
    body = resp.json()
    # only the center order is visible — the north order does not leak.
    assert body["total"] == 1
    assert [item["id"] for item in body["items"]] == [mine.id]
    assert body["items"][0]["branch_name"] == center.name


@pytest.mark.asyncio
async def test_list_work_orders_filters(client, db):
    center = await make_branch(db, Region.CENTER)
    other = await make_branch(db, Region.CENTER)
    a_hvac = await make_assignee(
        db, "קבלן מיזוג", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    a_elec = await make_assignee(
        db, "קבלן חשמל", disciplines=[Discipline.ELECTRICAL], regions=[Region.CENTER]
    )
    planned_hvac = await make_work_order(
        db, center, a_hvac, discipline=Discipline.HVAC,
        status=WorkOrderStatus.PLANNED, day=today_il(),
    )
    await make_work_order(
        db, center, a_elec, discipline=Discipline.ELECTRICAL,
        status=WorkOrderStatus.IN_PROGRESS, day=today_il(),
    )
    await make_work_order(
        db, other, a_hvac, discipline=Discipline.HVAC,
        status=WorkOrderStatus.PLANNED, day=today_il(),
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    by_status = (await client.get("/api/work-orders?status=planned")).json()
    assert {i["status"] for i in by_status["items"]} == {"planned"}
    assert by_status["total"] == 2

    by_discipline = (await client.get("/api/work-orders?discipline=electrical")).json()
    assert {i["discipline"] for i in by_discipline["items"]} == {"electrical"}
    assert by_discipline["total"] == 1

    by_branch = (await client.get(f"/api/work-orders?branch_id={center.id}")).json()
    assert {i["branch_id"] for i in by_branch["items"]} == {center.id}
    assert by_branch["total"] == 2

    combined = (
        await client.get(
            f"/api/work-orders?branch_id={center.id}&status=planned&discipline=hvac"
        )
    ).json()
    assert [i["id"] for i in combined["items"]] == [planned_hvac.id]


@pytest.mark.asyncio
async def test_list_work_orders_forbidden_for_technician_and_executive(client, db):
    await db.commit()

    await login_as(client, db, Role.TECHNICIAN, region="מרכז", username="tech")
    assert (await client.get("/api/work-orders")).status_code == 403

    await login_as(client, db, Role.EXECUTIVE, username="exec")
    assert (await client.get("/api/work-orders")).status_code == 403


@pytest.mark.asyncio
async def test_list_assignees_regional_scoped(client, db):
    await make_assignee(
        db, "קבלן מרכז", disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    await make_assignee(
        db, "קבלן צפון", disciplines=[Discipline.HVAC], regions=[Region.NORTH]
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    national = (await client.get("/api/assignees")).json()
    assert {a["name"] for a in national} == {"קבלן מרכז", "קבלן צפון"}

    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז", username="regional")
    regional = (await client.get("/api/assignees")).json()
    assert {a["name"] for a in regional} == {"קבלן מרכז"}


@pytest.mark.asyncio
async def test_list_assignees_forbidden_for_technician(client, db):
    await db.commit()
    await login_as(client, db, Role.TECHNICIAN, region="מרכז", username="tech")
    assert (await client.get("/api/assignees")).status_code == 403
