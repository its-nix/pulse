"""Insights API tests (Plan 8 Task 2, RISKY): scoped list + weekly-summary,
convert-to-action (branch/discipline resolution, RBAC, scope guards,
bidirectional link, audit), dismiss (idempotency), and the SLA feed.
"""

import asyncio
from datetime import UTC, date, datetime, time
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.insights import InsightConvertIn, convert_insight
from app.core.security import hash_password, new_totp_secret
from app.models.audit import AuditLog
from app.models.fleet import Branch, BranchSize, Region
from app.models.insight import InsightCard, InsightCategory
from app.models.user import Role, User
from app.models.workorder import (
    Assignee,
    AssigneeKind,
    Discipline,
    WorkOrder,
    WorkOrderStatus,
    WorkOrderType,
)
from tests.helpers import login_as

IL_TZ = ZoneInfo("Asia/Jerusalem")
BASE_NOW = datetime(2026, 7, 11, 9, 0, tzinfo=UTC)


# --- fixtures ----------------------------------------------------------------


async def make_branch(db, region: Region = Region.CENTER) -> Branch:
    branch = Branch(
        name=f"branch-{uuid4()}-{region}", region=region, size=BranchSize.SMALL, address="x"
    )
    db.add(branch)
    await db.flush()
    return branch


async def make_assignee(
    db,
    name: str = "קבלן",
    *,
    disciplines: list[Discipline] | None = None,
    regions: list[Region] | None = None,
    kind: AssigneeKind = AssigneeKind.CONTRACTOR,
) -> Assignee:
    a = Assignee(
        name=name,
        kind=kind,
        disciplines=[d.value for d in (disciplines or [])],
        regions=[r.value for r in (regions or [])],
    )
    db.add(a)
    await db.flush()
    return a


async def make_creator(db) -> int:
    user = User(
        username=f"creator-{uuid4()}",
        password_hash=hash_password("x"),
        totp_secret=new_totp_secret(),
        role=Role.NATIONAL_MANAGER,
        region=None,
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
    type: WorkOrderType = WorkOrderType.PREVENTIVE,  # noqa: A002 matches body field name
    status: WorkOrderStatus = WorkOrderStatus.PLANNED,
    day: date | None = None,
    window_start: time = time(9, 0),
    window_end: time = time(11, 0),
    closed_at: datetime | None = None,
    created_by: int | None = None,
) -> WorkOrder:
    if created_by is None:
        created_by = await make_creator(db)
    wo = WorkOrder(
        branch_id=branch.id,
        day=day or BASE_NOW.date(),
        discipline=discipline,
        type=type,
        status=status,
        window_start=window_start,
        window_end=window_end,
        duration_est_min=120,
        assignee_id=assignee.id,
        closed_at=closed_at,
        created_by=created_by,
    )
    db.add(wo)
    await db.flush()
    return wo


def make_card(
    *,
    category: InsightCategory = InsightCategory.FLEET_TREND,
    branch_id: int | None = None,
    value_ils: int | None = 10000,
    value_label: str | None = None,
    figures: dict | None = None,
    linked_work_order_id: int | None = None,
    dismissed_at: datetime | None = None,
) -> InsightCard:
    return InsightCard(
        category=category,
        title="כותרת",
        body="גוף",
        value_ils=value_ils,
        value_label=value_label,
        figures=figures or {},
        branch_id=branch_id,
        linked_work_order_id=linked_work_order_id,
        dismissed_at=dismissed_at,
    )


# --- GET /api/insights ---------------------------------------------------


@pytest.mark.asyncio
async def test_list_national_sees_fleet_wide_and_all_regions(client, db):
    north = await make_branch(db, Region.NORTH)
    center = await make_branch(db, Region.CENTER)
    db.add(make_card(branch_id=None))
    db.add(make_card(branch_id=north.id))
    db.add(make_card(branch_id=center.id))
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get("/api/insights")
    assert resp.status_code == 200
    assert len(resp.json()["cards"]) == 3


@pytest.mark.asyncio
async def test_list_regional_sees_own_region_and_fleet_wide_only(client, db):
    north = await make_branch(db, Region.NORTH)
    center = await make_branch(db, Region.CENTER)
    db.add(make_card(branch_id=None))
    fleet_wide_id = None
    db.add(make_card(branch_id=north.id))
    center_card = make_card(branch_id=center.id)
    db.add(center_card)
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז")
    resp = await client.get("/api/insights")
    body = resp.json()
    assert len(body["cards"]) == 2
    branch_ids = {c["branch_id"] for c in body["cards"]}
    assert branch_ids == {None, center.id}
    assert fleet_wide_id is None  # sanity: unused sentinel, real assertion above


@pytest.mark.asyncio
async def test_list_excludes_dismissed(client, db):
    db.add(make_card(dismissed_at=BASE_NOW))
    db.add(make_card())
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get("/api/insights")
    assert len(resp.json()["cards"]) == 1


@pytest.mark.asyncio
async def test_list_newest_first(client, db):
    older = make_card(value_ils=1)
    db.add(older)
    await db.flush()
    newer = make_card(value_ils=2)
    db.add(newer)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/insights")).json()
    ids = [c["id"] for c in body["cards"]]
    assert ids == [newer.id, older.id]


@pytest.mark.asyncio
async def test_list_card_shape(client, db):
    db.add(make_card(category=InsightCategory.ENERGY, value_ils=6000, figures={"count": 1}))
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    card = (await client.get("/api/insights")).json()["cards"][0]
    assert set(card.keys()) == {
        "id", "category", "category_label_he", "icon", "title", "body", "value_ils",
        "value_label", "figures", "branch_id", "branch_name", "linked_work_order_id",
        "linked_branch_id", "generated_at",
    }
    assert card["category"] == "energy"
    assert card["category_label_he"] == "אנרגיה"
    assert card["icon"] == "energy"


@pytest.mark.asyncio
async def test_weekly_summary_math(client, db):
    # actionable: value_ils=10000, not converted, not dismissed
    db.add(make_card(value_ils=10000))
    # actionable: value_label only (no value_ils) -> counted, contributes 0
    db.add(make_card(value_ils=None, value_label="70% SLA"))
    # NOT actionable: already converted
    branch = await make_branch(db)
    assignee = await make_assignee(
        db, disciplines=[Discipline.HVAC], regions=[Region.CENTER]
    )
    wo = await make_work_order(db, branch, assignee)
    db.add(make_card(value_ils=99999, linked_work_order_id=wo.id))
    # NOT in result at all: dismissed
    db.add(make_card(value_ils=50000, dismissed_at=BASE_NOW))
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    summary = (await client.get("/api/insights")).json()["weekly_summary"]
    assert summary == {"actionable_count": 2, "total_potential_ils": 10000}


# --- POST /api/insights/{id}/convert -------------------------------------


@pytest.mark.asyncio
async def test_convert_planned_creates_work_order_and_links(client, db):
    branch = await make_branch(db, Region.CENTER)
    await make_assignee(db, "קבלן מיזוג", disciplines=[Discipline.HVAC], regions=[Region.CENTER])
    card = make_card(
        category=InsightCategory.FLEET_TREND,
        branch_id=branch.id,
        figures={"parameter": "vibration_rms"},
    )
    db.add(card)
    await db.commit()
    card_id = card.id

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.post(f"/api/insights/{card_id}/convert", json={"mode": "planned"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["work_order"]["type"] == "preventive"
    assert body["work_order"]["status"] == "planned"
    assert body["work_order"]["discipline"] == "hvac"
    assert body["work_order"]["branch_id"] == branch.id
    assert body["work_order"]["alert_id"] is None
    assert body["insight"]["linked_work_order_id"] == body["work_order"]["id"]

    await db.refresh(card)
    assert card.linked_work_order_id == body["work_order"]["id"]

    wo = (
        await db.execute(select(WorkOrder).where(WorkOrder.id == body["work_order"]["id"]))
    ).scalar_one()
    assert wo.branch_id == branch.id
    assert wo.discipline == Discipline.HVAC

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "insight_converted"))
    ).scalars().all()
    assert len(audit) == 1
    assert audit[0].details["insight_id"] == card_id
    assert audit[0].details["mode"] == "planned"
    assert audit[0].details["work_order_id"] == wo.id


@pytest.mark.asyncio
async def test_convert_service_call_creates_ai_work_order(client, db):
    branch = await make_branch(db, Region.CENTER)
    await make_assignee(db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER])
    card = make_card(
        category=InsightCategory.ENERGY, branch_id=branch.id, figures={"count": 1},
    )
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    resp = await client.post(f"/api/insights/{card.id}/convert", json={"mode": "service_call"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["work_order"]["type"] == "ai"
    assert body["work_order"]["discipline"] == "hvac"  # energy always derives HVAC


@pytest.mark.asyncio
async def test_convert_double_convert_sequential_409(client, db):
    """Sequential-path check (relabelled from the original
    `test_convert_double_convert_409`): both POSTs run one after another,
    awaited in order, on the single shared session the `client` fixture
    pins every request to — the first fully commits before the second
    starts, so this can only ever prove the post-commit re-check works,
    never the actual race window. See
    `test_convert_concurrent_race_returns_409_not_second_work_order` below
    for the real regression test (task-2 re-review HIGH finding).
    """
    branch = await make_branch(db, Region.CENTER)
    await make_assignee(db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER])
    card = make_card(
        category=InsightCategory.ENERGY, branch_id=branch.id, figures={"count": 1},
    )
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    first = await client.post(f"/api/insights/{card.id}/convert", json={"mode": "planned"})
    assert first.status_code == 200

    second = await client.post(f"/api/insights/{card.id}/convert", json={"mode": "planned"})
    assert second.status_code == 409
    assert second.json()["detail"] == "already_converted"


@pytest.mark.asyncio
async def test_convert_concurrent_race_returns_409_not_second_work_order(client, db, db_url):
    """Regression for the task-2 re-review's HIGH TOCTOU finding
    (`.superpowers/sdd/task-2-rereview.md`): two concurrent `convert`
    calls on the same unconverted insight must not both create a
    `WorkOrder` — the fix is a `SELECT ... FOR UPDATE` on the `InsightCard`
    row (see `_scoped_insight(..., for_update=True)`), so exactly one
    caller wins and the other blocks-then-409s once it re-reads under its
    own lock.

    True concurrency, for real — not a monkeypatch simulation: unlike
    `test_service_call_concurrent_race_returns_409_not_500` (which fakes
    its race via a monkeypatch injection point, because that test drives
    both "requests" through the single shared `db` session the `client`
    fixture pins every HTTP request to — see `conftest.py`), this test
    calls `convert_insight` directly, twice, each on its own independent
    `AsyncSession`/connection against the same test database (same
    `engine`/`maker` pattern the service-call test already uses for its
    second "other" session), scheduled together via `asyncio.gather`.
    Because both calls are genuinely concurrent coroutines on separate
    connections, the loser's own `FOR UPDATE` really blocks on Postgres's
    row lock until the winner commits — not a simulated ordering.

    Bypassing the FastAPI/HTTP layer here (calling the route handler
    function directly rather than `client.post`) is deliberate, not a
    shortcut: going through `client` would either serialize both
    "requests" on the one shared session (masking the race entirely) or
    require popping the app's global `dependency_overrides[get_db]` —
    which doesn't work in this harness, because `app.main`/`app.core.db`
    get imported by *other* test modules (e.g. `test_health.py`,
    `from app.main import app` at module scope) during pytest collection,
    before the session-scoped `db_url` fixture ever sets `DATABASE_URL` —
    so `app.core.db`'s module-level `engine` is permanently bound to the
    default, non-test URL and can't be relied on once the override is
    removed. Calling `convert_insight` directly sidesteps that while still
    exercising the real lock this fix adds, on two real independent
    connections.
    """
    branch = await make_branch(db, Region.CENTER)
    await make_assignee(db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER])
    card = make_card(
        category=InsightCategory.ENERGY, branch_id=branch.id, figures={"count": 1},
    )
    db.add(card)
    manager = User(
        username=f"national-{uuid4()}",
        password_hash=hash_password("x"),
        totp_secret=new_totp_secret(),
        role=Role.NATIONAL_MANAGER,
        region=None,
        display_name="מנהל",
    )
    db.add(manager)
    await db.commit()
    card_id, manager_id, branch_id = card.id, manager.id, branch.id

    engine = create_async_engine(db_url, poolclass=None)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def _convert_on_own_session() -> tuple[int, object]:
        async with maker() as session:
            user = (
                await session.execute(select(User).where(User.id == manager_id))
            ).scalar_one()
            try:
                out = await convert_insight(
                    card_id, InsightConvertIn(mode="planned"), user, session,
                )
                return 200, out.work_order.id
            except HTTPException as exc:
                return exc.status_code, exc.detail

    results = await asyncio.gather(_convert_on_own_session(), _convert_on_own_session())

    statuses = sorted(r[0] for r in results)
    assert statuses == [200, 409]
    winner = next(r for r in results if r[0] == 200)
    loser = next(r for r in results if r[0] == 409)
    assert loser[1] == "already_converted"

    work_orders = (
        await db.execute(select(WorkOrder.id).where(WorkOrder.branch_id == branch_id))
    ).scalars().all()
    assert len(work_orders) == 1
    assert work_orders[0] == winner[1]

    # `card` is still tracked in this session's identity map from the setup
    # above -- a plain `select` would return that same cached object without
    # re-fetching attributes, masking the other session's committed write.
    # `refresh()` forces a real read.
    await db.refresh(card)
    assert card.linked_work_order_id == winner[1]

    audit_rows = (
        await db.execute(select(AuditLog).where(AuditLog.action == "insight_converted"))
    ).scalars().all()
    assert len(audit_rows) == 1
    assert audit_rows[0].details["work_order_id"] == winner[1]

    await engine.dispose()


@pytest.mark.asyncio
async def test_convert_forbidden_for_technician_and_executive(client, db):
    branch = await make_branch(db, Region.CENTER)
    card = make_card(category=InsightCategory.ENERGY, branch_id=branch.id)
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.TECHNICIAN, region="מרכז", username="tech")
    resp_tech = await client.post(f"/api/insights/{card.id}/convert", json={"mode": "planned"})
    assert resp_tech.status_code == 403

    await login_as(client, db, Role.EXECUTIVE, username="exec")
    resp_exec = await client.post(f"/api/insights/{card.id}/convert", json={"mode": "planned"})
    assert resp_exec.status_code == 403


@pytest.mark.asyncio
async def test_convert_fleet_wide_without_branch_id_422(client, db):
    card = make_card(category=InsightCategory.ENERGY, branch_id=None, figures={"count": 1})
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post(f"/api/insights/{card.id}/convert", json={"mode": "planned"})
    assert resp.status_code == 422
    assert resp.json()["detail"] == "branch_id_required"


@pytest.mark.asyncio
async def test_convert_fleet_wide_with_branch_id_succeeds(client, db):
    branch = await make_branch(db, Region.CENTER)
    await make_assignee(db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER])
    card = make_card(category=InsightCategory.ENERGY, branch_id=None, figures={"count": 1})
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post(
        f"/api/insights/{card.id}/convert",
        json={"mode": "planned", "branch_id": branch.id},
    )
    assert resp.status_code == 200
    assert resp.json()["work_order"]["branch_id"] == branch.id


@pytest.mark.asyncio
async def test_convert_response_reports_linked_branch_id(client, db):
    """The convert response's own `insight.linked_branch_id` (not just the
    session-local `work_order.branch_id` the frontend used to fall back on)
    matches the created order's branch immediately, same-request."""
    branch = await make_branch(db, Region.CENTER)
    await make_assignee(db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER])
    card = make_card(category=InsightCategory.ENERGY, branch_id=None, figures={"count": 1})
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post(
        f"/api/insights/{card.id}/convert",
        json={"mode": "planned", "branch_id": branch.id},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["insight"]["linked_branch_id"] == branch.id
    assert body["work_order"]["branch_id"] == branch.id


@pytest.mark.asyncio
async def test_list_reports_linked_branch_id_for_fleet_wide_converted_card(client, db):
    """Plan 8 Task 6 fold-in (Task 4 frontend review): a fleet-wide
    (`branch_id IS NULL`) insight's work-plan link must survive reload —
    `GET /api/insights` (a fresh request, not the in-session convert
    response) must itself report the converted work order's branch via
    `linked_branch_id`, not leave the frontend to remember it from the
    convert call."""
    branch = await make_branch(db, Region.CENTER)
    await make_assignee(db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.CENTER])
    card = make_card(category=InsightCategory.ENERGY, branch_id=None, figures={"count": 1})
    db.add(card)
    await db.commit()
    card_id = card.id

    await login_as(client, db, Role.NATIONAL_MANAGER)
    convert_resp = await client.post(
        f"/api/insights/{card_id}/convert",
        json={"mode": "planned", "branch_id": branch.id},
    )
    assert convert_resp.status_code == 200

    # Fresh GET — simulates a reload / different request entirely, no
    # reliance on any client-side state from the convert response above.
    list_resp = await client.get("/api/insights")
    assert list_resp.status_code == 200
    listed = next(c for c in list_resp.json()["cards"] if c["id"] == card_id)
    assert listed["branch_id"] is None  # still fleet-wide by definition
    assert listed["linked_work_order_id"] is not None
    assert listed["linked_branch_id"] == branch.id


@pytest.mark.asyncio
async def test_list_reports_null_linked_branch_id_before_conversion(client, db):
    db.add(make_card(category=InsightCategory.ENERGY, branch_id=None, figures={"count": 1}))
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    card = (await client.get("/api/insights")).json()["cards"][0]
    assert card["linked_work_order_id"] is None
    assert card["linked_branch_id"] is None


@pytest.mark.asyncio
async def test_convert_out_of_scope_branch_id_identical_404(client, db):
    north = await make_branch(db, Region.NORTH)
    card = make_card(category=InsightCategory.ENERGY, branch_id=None, figures={"count": 1})
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז")
    resp = await client.post(
        f"/api/insights/{card.id}/convert",
        json={"mode": "planned", "branch_id": north.id},
    )
    assert resp.status_code == 404

    resp_missing = await client.post(
        "/api/insights/999999/convert", json={"mode": "planned"}
    )
    assert resp_missing.status_code == 404
    assert resp_missing.json()["detail"] == resp.json()["detail"]


@pytest.mark.asyncio
async def test_convert_insight_out_of_region_identical_404(client, db):
    north = await make_branch(db, Region.NORTH)
    card = make_card(category=InsightCategory.ENERGY, branch_id=north.id)
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז")
    resp = await client.post(f"/api/insights/{card.id}/convert", json={"mode": "planned"})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_convert_discipline_derivation_fleet_trend(client, db):
    branch = await make_branch(db, Region.CENTER)
    await make_assignee(db, "קבלן UPS", disciplines=[Discipline.UPS], regions=[Region.CENTER])
    card = make_card(
        category=InsightCategory.FLEET_TREND,
        branch_id=branch.id,
        figures={"parameter": "ups_impedance"},
    )
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post(f"/api/insights/{card.id}/convert", json={"mode": "planned"})
    assert resp.status_code == 200
    assert resp.json()["work_order"]["discipline"] == "ups"


@pytest.mark.asyncio
async def test_convert_discipline_derivation_bulk_procurement(client, db):
    branch = await make_branch(db, Region.CENTER)
    await make_assignee(
        db, "קבלן חשמל", disciplines=[Discipline.ELECTRICAL], regions=[Region.CENTER]
    )
    card = make_card(
        category=InsightCategory.BULK_PROCUREMENT,
        branch_id=branch.id,
        figures={"discipline": "electrical", "type": "preventive"},
    )
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post(f"/api/insights/{card.id}/convert", json={"mode": "planned"})
    assert resp.status_code == 200
    assert resp.json()["work_order"]["discipline"] == "electrical"


@pytest.mark.asyncio
async def test_convert_discipline_required_for_contractor_management(client, db):
    branch = await make_branch(db, Region.CENTER)
    card = make_card(
        category=InsightCategory.CONTRACTOR_MANAGEMENT,
        branch_id=branch.id,
        value_ils=None,
        value_label="70% SLA",
        figures={"assignee_id": 1, "on_time": 7, "total": 10, "pct": 70.0},
    )
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post(f"/api/insights/{card.id}/convert", json={"mode": "planned"})
    assert resp.status_code == 422
    assert resp.json()["detail"] == "discipline_required"


@pytest.mark.asyncio
async def test_convert_discipline_body_override(client, db):
    branch = await make_branch(db, Region.CENTER)
    await make_assignee(
        db, "קבלן אינסטלציה", disciplines=[Discipline.PLUMBING], regions=[Region.CENTER]
    )
    card = make_card(
        category=InsightCategory.CONTRACTOR_MANAGEMENT,
        branch_id=branch.id,
        value_ils=None,
        value_label="70% SLA",
        figures={"assignee_id": 1, "on_time": 7, "total": 10, "pct": 70.0},
    )
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post(
        f"/api/insights/{card.id}/convert",
        json={"mode": "planned", "discipline": "plumbing"},
    )
    assert resp.status_code == 200
    assert resp.json()["work_order"]["discipline"] == "plumbing"


@pytest.mark.asyncio
async def test_convert_no_assignee_available_409(client, db):
    branch = await make_branch(db, Region.CENTER)
    # covers discipline, wrong region
    await make_assignee(db, "קבלן", disciplines=[Discipline.HVAC], regions=[Region.NORTH])
    card = make_card(category=InsightCategory.ENERGY, branch_id=branch.id, figures={"count": 1})
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post(f"/api/insights/{card.id}/convert", json={"mode": "planned"})
    assert resp.status_code == 409
    assert resp.json()["detail"] == "no_assignee_available"


@pytest.mark.asyncio
async def test_convert_invalid_mode_422(client, db):
    branch = await make_branch(db, Region.CENTER)
    card = make_card(category=InsightCategory.ENERGY, branch_id=branch.id)
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post(f"/api/insights/{card.id}/convert", json={"mode": "bogus"})
    assert resp.status_code == 422


# --- POST /api/insights/{id}/dismiss --------------------------------------


@pytest.mark.asyncio
async def test_dismiss_sets_dismissed_at_and_audits(client, db):
    card = make_card()
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.post(f"/api/insights/{card.id}/dismiss")
    assert resp.status_code == 200
    assert resp.json()["id"] == card.id

    await db.refresh(card)
    assert card.dismissed_at is not None

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "insight_dismissed"))
    ).scalars().all()
    assert len(audit) == 1
    assert audit[0].details == {"insight_id": card.id}


@pytest.mark.asyncio
async def test_dismiss_idempotent_200_noop(client, db):
    card = make_card()
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    first = await client.post(f"/api/insights/{card.id}/dismiss")
    assert first.status_code == 200
    first_dismissed_at = first.json()["generated_at"]  # sanity placeholder

    second = await client.post(f"/api/insights/{card.id}/dismiss")
    assert second.status_code == 200
    assert first_dismissed_at is not None

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "insight_dismissed"))
    ).scalars().all()
    assert len(audit) == 1  # no second audit row on the repeat call


@pytest.mark.asyncio
async def test_dismiss_forbidden_for_executive(client, db):
    card = make_card()
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.EXECUTIVE, username="exec")
    resp = await client.post(f"/api/insights/{card.id}/dismiss")
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_dismiss_scope_guard_identical_404(client, db):
    north = await make_branch(db, Region.NORTH)
    card = make_card(branch_id=north.id)
    db.add(card)
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז")
    resp = await client.post(f"/api/insights/{card.id}/dismiss")
    assert resp.status_code == 404

    resp_missing = await client.post("/api/insights/999999/dismiss")
    assert resp_missing.status_code == 404
    assert resp_missing.json()["detail"] == resp.json()["detail"]


# --- GET /api/insights/sla -------------------------------------------------


@pytest.mark.asyncio
async def test_sla_math_on_time_vs_late_and_meets_target(client, db):
    branch = await make_branch(db, Region.CENTER)
    good = await make_assignee(db, "קבלן טוב")
    bad = await make_assignee(db, "קבלן חלש")
    day = date(2026, 7, 1)

    for _ in range(9):
        await make_work_order(
            db, branch, good, status=WorkOrderStatus.DONE, day=day,
            window_start=time(8, 0), window_end=time(10, 0),
            closed_at=datetime(2026, 7, 1, 9, 30, tzinfo=IL_TZ),
        )
    await make_work_order(
        db, branch, good, status=WorkOrderStatus.DONE, day=day,
        window_start=time(8, 0), window_end=time(10, 0),
        closed_at=datetime(2026, 7, 1, 9, 30, tzinfo=IL_TZ),
    )
    # bad: 7/10 on time
    for _ in range(7):
        await make_work_order(
            db, branch, bad, status=WorkOrderStatus.DONE, day=day,
            window_start=time(8, 0), window_end=time(10, 0),
            closed_at=datetime(2026, 7, 1, 9, 30, tzinfo=IL_TZ),
        )
    for _ in range(3):
        await make_work_order(
            db, branch, bad, status=WorkOrderStatus.DONE, day=day,
            window_start=time(8, 0), window_end=time(10, 0),
            closed_at=datetime(2026, 7, 1, 11, 0, tzinfo=IL_TZ),  # late
        )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get("/api/insights/sla")
    assert resp.status_code == 200
    body = resp.json()
    by_key = {g["key"]: g for g in body}

    assert by_key[good.id]["on_time"] == 10
    assert by_key[good.id]["total"] == 10
    assert by_key[good.id]["pct"] == 100.0
    assert by_key[good.id]["meets_target"] is True
    assert by_key[good.id]["label"] == good.name

    assert by_key[bad.id]["on_time"] == 7
    assert by_key[bad.id]["total"] == 10
    assert by_key[bad.id]["pct"] == 70.0
    assert by_key[bad.id]["meets_target"] is False


@pytest.mark.asyncio
async def test_sla_includes_overdue_in_total(client, db):
    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(db, "קבלן")
    # overdue: window deadline (2026-07-01 10:00 IL) already passed vs "now"
    await make_work_order(
        db, branch, assignee, status=WorkOrderStatus.PLANNED,
        day=date(2026, 7, 1), window_start=time(8, 0), window_end=time(10, 0),
    )
    await db.commit()

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/insights/sla")).json()
    group = next(g for g in body if g["key"] == assignee.id)
    assert group["total"] == 1
    assert group["on_time"] == 0
    assert group["pct"] == 0.0


@pytest.mark.asyncio
async def test_sla_reconciles_with_contractor_management_card(client, db):
    """Task 1's contractor_management card and Task 2's SLA feed must agree on
    the same underlying data (same on-time predicate, reused verbatim).
    """
    from app.insights.generate import regenerate

    branch = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(db, "קבלן חלש")
    day = date(2026, 7, 1)
    for _ in range(7):
        await make_work_order(
            db, branch, assignee, status=WorkOrderStatus.DONE, day=day,
            window_start=time(8, 0), window_end=time(10, 0),
            closed_at=datetime(2026, 7, 1, 9, 30, tzinfo=IL_TZ),
        )
    for _ in range(3):
        await make_work_order(
            db, branch, assignee, status=WorkOrderStatus.DONE, day=day,
            window_start=time(8, 0), window_end=time(10, 0),
            closed_at=datetime(2026, 7, 1, 11, 0, tzinfo=IL_TZ),
        )
    await db.commit()

    await regenerate(db, now=BASE_NOW)
    card = (
        await db.execute(
            select(InsightCard).where(
                InsightCard.category == InsightCategory.CONTRACTOR_MANAGEMENT
            )
        )
    ).scalar_one()
    assert card.figures["pct"] == 70.0

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/insights/sla")).json()
    group = next(g for g in body if g["key"] == assignee.id)
    assert group["pct"] == card.figures["pct"]
    assert group["total"] == card.figures["total"]
    assert group["on_time"] == card.figures["on_time"]


@pytest.mark.asyncio
async def test_sla_scoped_to_region(client, db):
    north = await make_branch(db, Region.NORTH)
    center = await make_branch(db, Region.CENTER)
    assignee = await make_assignee(db, "קבלן ארצי")
    day = date(2026, 7, 1)
    await make_work_order(
        db, north, assignee, status=WorkOrderStatus.DONE, day=day,
        window_start=time(8, 0), window_end=time(10, 0),
        closed_at=datetime(2026, 7, 1, 9, 0, tzinfo=IL_TZ),
    )
    await make_work_order(
        db, center, assignee, status=WorkOrderStatus.DONE, day=day,
        window_start=time(8, 0), window_end=time(10, 0),
        closed_at=datetime(2026, 7, 1, 9, 0, tzinfo=IL_TZ),
    )
    await db.commit()

    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון")
    body = (await client.get("/api/insights/sla")).json()
    group = next(g for g in body if g["key"] == assignee.id)
    assert group["total"] == 1  # only the north branch's order counted


@pytest.mark.asyncio
async def test_sla_empty_fleet_returns_empty_list(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get("/api/insights/sla")
    assert resp.status_code == 200
    assert resp.json() == []
