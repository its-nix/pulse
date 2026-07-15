"""Work-plan module API: service-call flow + day-strip work plan + manual work
orders + status transitions (PRD §4.3, §5.2; Plan 6 Task 3).

Scope-guard conventions mirror `app.api.alerts`/`app.api.branch_detail`:
identical 404 for a missing id and an out-of-scope one, via a local
`_scoped_*` helper per resource (this module doesn't import those modules'
private helpers — same duplication pattern every API module in this codebase
already uses).

**Technician visibility decision (binding, per brief):** `GET
.../work-plan` is branch-scoped for national/regional/executive (they see
every order for that branch/day). A technician calling the same endpoint is
NOT scope-guarded by region — their "scope" *is* their assignment — and the
ENTIRE response (day strip counts, chips, discipline groups) is filtered to
orders whose `Assignee.user_id == their id`. This keeps `can_update` trivial:
whichever rows a technician's response contains are always theirs, so
`can_update` is `True` for every row a technician sees and `False` only for
`executive` (view-only everywhere, PRD §7 item 4).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.api.rbac import region_filter, require_roles
from app.core.db import get_db
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.audit import AuditLog
from app.models.fleet import Branch, Equipment
from app.models.user import Role, User
from app.models.workorder import (
    DISCIPLINE_LABELS,
    SYSTEM_TO_DISCIPLINE,
    Assignee,
    Discipline,
    WorkOrder,
    WorkOrderStatus,
    WorkOrderType,
)
from app.scoring.savings import order_savings

router = APIRouter(prefix="/api")

IL_TZ = ZoneInfo("Asia/Jerusalem")

# Demo defaults (documented, per brief): a service call always books a 2h
# window starting at the next full hour, Israel time.
_AI_DURATION_MIN = 120
_AI_WINDOW_HOURS = 2

_STRIP_BACK_DAYS = 3
_STRIP_FORWARD_DAYS = 3

# Hebrew weekday label, indexed by `date.weekday()` (Monday=0..Sunday=6) —
# the Israeli week starts Sunday (א׳) so this list is deliberately NOT in
# calendar order.
_WEEKDAY_HE = ["יום ב׳", "יום ג׳", "יום ד׳", "יום ה׳", "יום ו׳", "יום ש׳", "יום א׳"]

_SERVICE_CALL_ROLES = (Role.NATIONAL_MANAGER, Role.REGIONAL_MANAGER)
_MANUAL_CREATE_ROLES = (Role.NATIONAL_MANAGER, Role.REGIONAL_MANAGER)
_PATCH_ROLES = (Role.NATIONAL_MANAGER, Role.REGIONAL_MANAGER, Role.TECHNICIAN)
# The cross-branch manager work-plan screen (list + assignee pool) is
# manager-only: national sees the whole fleet, regional is region-scoped via
# `region_filter` (an executive is view-only elsewhere and never builds the plan).
_MANAGER_LIST_ROLES = (Role.NATIONAL_MANAGER, Role.REGIONAL_MANAGER)

_VALID_TRANSITIONS: set[tuple[WorkOrderStatus, WorkOrderStatus]] = {
    (WorkOrderStatus.PLANNED, WorkOrderStatus.IN_PROGRESS),
    (WorkOrderStatus.IN_PROGRESS, WorkOrderStatus.DONE),
}


# --- response/request models --------------------------------------------------


class WorkOrderOut(BaseModel):
    id: int
    branch_id: int
    branch_name: str | None = None
    day: date
    discipline: str
    discipline_label: str
    type: str
    status: str
    window_start: time
    window_end: time
    duration_est_min: int
    assignee_id: int
    assignee_name: str
    supervisor: str | None
    execution_notes: str | None
    alert_id: int | None
    alert_title: str | None = None
    can_update: bool = False
    created_by: int
    created_at: datetime
    closed_at: datetime | None
    savings_ils: int | None


class WorkPlanOrderOut(BaseModel):
    id: int
    type: str
    status: str
    window_start: time
    window_end: time
    duration_est_min: int
    assignee_name: str
    supervisor: str | None
    execution_notes: str | None
    alert_id: int | None
    alert_title: str | None
    can_update: bool
    savings_ils: int | None


class DisciplineGroupOut(BaseModel):
    discipline: str
    label_he: str
    orders: list[WorkPlanOrderOut]


class StripDayOut(BaseModel):
    day: date
    weekday_he: str
    count: int


class ChipsOut(BaseModel):
    done: int
    in_progress: int
    planned: int


class WorkPlanOut(BaseModel):
    day: date
    strip: list[StripDayOut]
    chips: ChipsOut
    groups: list[DisciplineGroupOut]


class WorkOrderCreateIn(BaseModel):
    branch_id: int
    day: date
    discipline: Discipline
    type: Literal["preventive", "inspection"]
    window_start: time
    window_end: time
    duration_est_min: int = Field(gt=0)
    assignee_id: int
    supervisor: str | None = None


class WorkOrderPatchIn(BaseModel):
    status: Literal["planned", "in_progress", "done"]
    execution_notes: str | None = None


# --- shared scope helpers -------------------------------------------------


async def _scoped_branch(db: AsyncSession, branch_id: int, user: User) -> Branch:
    """Fetch the branch scoped to the caller's region; 404 if missing or out of scope."""
    stmt = select(Branch).where(Branch.id == branch_id)
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(scope)
    branch = (await db.execute(stmt)).scalar_one_or_none()
    if branch is None:
        raise HTTPException(status_code=404, detail="not_found")
    return branch


async def _scoped_open_alert(
    db: AsyncSession, alert_id: int, user: User
) -> tuple[Alert, Branch, Equipment]:
    """Fetch (Alert, Branch, Equipment) scoped to caller's region; 404 for missing/out of scope."""
    stmt = (
        select(Alert, Branch, Equipment)
        .join(Branch, Alert.branch_id == Branch.id)
        .join(Equipment, Alert.equipment_id == Equipment.id)
        .where(Alert.id == alert_id)
    )
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(scope)
    row = (await db.execute(stmt)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="not_found")
    return row[0], row[1], row[2]


def _savings_for(work_order: WorkOrder, alert_severity: AlertSeverity | None) -> int | None:
    """The realized-savings estimate for this order (spec §4.3), or `None`
    when there isn't one yet: non-ai orders never carry a savings figure
    (only an alert-triggered service call has an avoided-cost story), and an
    ai order not yet `done` hasn't realized anything -- only a closed order
    contributes (`app.scoring.savings.monthly_savings` sums exactly this
    same `type=ai, status=done` set). `None` (not `0`) distinguishes
    "not applicable/not yet realized" from a genuine `info`-severity zero.
    """
    if work_order.type != WorkOrderType.AI or work_order.status != WorkOrderStatus.DONE:
        return None
    if alert_severity is None:
        return None
    return order_savings(alert_severity)


def _work_order_out(
    work_order: WorkOrder,
    assignee_name: str,
    alert_severity: AlertSeverity | None = None,
    *,
    branch_name: str | None = None,
    alert_title: str | None = None,
    can_update: bool = False,
) -> WorkOrderOut:
    return WorkOrderOut(
        id=work_order.id,
        branch_id=work_order.branch_id,
        branch_name=branch_name,
        day=work_order.day,
        discipline=work_order.discipline.value,
        discipline_label=DISCIPLINE_LABELS[work_order.discipline],
        type=work_order.type.value,
        status=work_order.status.value,
        window_start=work_order.window_start,
        window_end=work_order.window_end,
        duration_est_min=work_order.duration_est_min,
        assignee_id=work_order.assignee_id,
        assignee_name=assignee_name,
        supervisor=work_order.supervisor,
        execution_notes=work_order.execution_notes,
        alert_id=work_order.alert_id,
        alert_title=alert_title,
        can_update=can_update,
        created_by=work_order.created_by,
        created_at=work_order.created_at,
        closed_at=work_order.closed_at,
        savings_ils=_savings_for(work_order, alert_severity),
    )


# --- POST /api/alerts/{alert_id}/service-call ------------------------------


def _next_full_hour_window(now_il: datetime) -> tuple[time, time]:
    """Next full hour -> +2h, both wall-clock hours on the Israel clock.

    Documented demo default (brief): a rare late-night call (e.g. 23:40) rolls
    the window past midnight (`window_end` < `window_start` as wall-clock
    values) while `WorkOrder.day` stays "today" — acceptable for a demo
    scenario, the fields exist for display only (PRD table 5 "time window"),
    not for any scheduling arithmetic elsewhere in the codebase.
    """
    hour = now_il.hour
    if now_il.minute or now_il.second or now_il.microsecond:
        hour += 1
    start_hour = hour % 24
    end_hour = (hour + _AI_WINDOW_HOURS) % 24
    return time(start_hour, 0), time(end_hour, 0)


async def _pick_assignee(
    db: AsyncSession, discipline: Discipline, region_value: str
) -> Assignee | None:
    """Deterministic pick: first Assignee (by id) covering discipline+region."""
    assignees = (await db.execute(select(Assignee).order_by(Assignee.id))).scalars().all()
    for a in assignees:
        if discipline.value in a.disciplines and region_value in a.regions:
            return a
    return None


@router.post(
    "/alerts/{alert_id}/service-call",
    response_model=WorkOrderOut,
    dependencies=[require_roles(*_SERVICE_CALL_ROLES)],
)
async def create_service_call(
    alert_id: int,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> WorkOrderOut:
    alert, branch, equipment = await _scoped_open_alert(db, alert_id, user)

    if alert.status != AlertStatus.OPEN:
        raise HTTPException(status_code=409, detail="alert_not_open")

    # Fast-path guard: catches the overwhelming majority of duplicate calls
    # (including the "natural" second click after `alert.status` has already
    # flipped) with a friendly, pre-insert check.
    existing = (
        await db.execute(select(WorkOrder.id).where(WorkOrder.alert_id == alert.id))
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="alert_already_has_work_order")

    discipline = SYSTEM_TO_DISCIPLINE[equipment.system]
    assignee = await _pick_assignee(db, discipline, branch.region.value)
    if assignee is None:
        raise HTTPException(status_code=409, detail="no_assignee_available")

    now_il = datetime.now(UTC).astimezone(IL_TZ)
    window_start, window_end = _next_full_hour_window(now_il)

    work_order = WorkOrder(
        branch_id=branch.id,
        day=now_il.date(),
        discipline=discipline,
        type=WorkOrderType.AI,
        status=WorkOrderStatus.PLANNED,
        window_start=window_start,
        window_end=window_end,
        duration_est_min=_AI_DURATION_MIN,
        assignee_id=assignee.id,
        supervisor=None,
        alert_id=alert.id,
        created_by=user.id,
    )
    # Slow-path guard: the pre-check above is a classic TOCTOU window under
    # real per-request pooled sessions (two concurrent requests can both pass
    # it before either commits — see task-3 review, "concurrent service-call
    # race"). The DB's unique `work_orders_alert_id_key` constraint on
    # `WorkOrder.alert_id` is the actual backstop; translate the loser's
    # `IntegrityError` into the same clean 409 the fast path returns instead
    # of letting it surface as an unhandled 500. `alert.status` and the audit
    # row are only ever set *after* this flush succeeds, so a caught
    # violation here leaves nothing user-visible to roll back beyond the
    # failed insert itself — the explicit `rollback()` just returns the
    # session to a clean state for any error-handling middleware/logging.
    db.add(work_order)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        if "work_orders_alert_id_key" not in str(exc.orig):
            raise
        raise HTTPException(status_code=409, detail="alert_already_has_work_order") from None

    alert.status = AlertStatus.SERVICE_CALL_CREATED

    db.add(
        AuditLog(
            actor=user.username,
            action="service_call_created",
            entity="alert",
            details={"alert_id": alert.id, "work_order_id": work_order.id},
        )
    )
    await db.commit()

    return _work_order_out(work_order, assignee.name, alert.severity)


# --- GET /api/branches/{branch_id}/work-plan --------------------------------


def _can_update_for(user: User) -> bool:
    """Whether the caller may PATCH the orders this response returns.

    National/regional/technician all get True: national and regional are
    scoped by branch already (any order returned is theirs to manage);
    technician responses are pre-filtered to only their own assigned orders
    (see module docstring). Executive is view-only everywhere -> False.
    """
    return user.role in _PATCH_ROLES


async def _technician_assignee_ids(db: AsyncSession, user: User) -> list[int]:
    return list(
        (await db.execute(select(Assignee.id).where(Assignee.user_id == user.id))).scalars().all()
    )


@router.get("/branches/{branch_id}/work-plan", response_model=WorkPlanOut)
async def get_work_plan(
    branch_id: int,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    day: Annotated[date | None, Query()] = None,
) -> WorkPlanOut:
    branch = await _scoped_branch(db, branch_id, user)
    target_day = day or datetime.now(UTC).astimezone(IL_TZ).date()
    strip_days = [
        target_day + timedelta(days=offset)
        for offset in range(-_STRIP_BACK_DAYS, _STRIP_FORWARD_DAYS + 1)
    ]

    technician_assignee_ids: list[int] | None = None
    if user.role == Role.TECHNICIAN:
        technician_assignee_ids = await _technician_assignee_ids(db, user)
        if not technician_assignee_ids:
            # No linked Assignee row at all: nothing this technician can ever
            # see for this branch. Short-circuit rather than run `.in_([])`
            # queries.
            return WorkPlanOut(
                day=target_day,
                strip=[
                    StripDayOut(day=d, weekday_he=_WEEKDAY_HE[d.weekday()], count=0)
                    for d in strip_days
                ],
                chips=ChipsOut(done=0, in_progress=0, planned=0),
                groups=[],
            )

    count_stmt = (
        select(WorkOrder.day, func.count(WorkOrder.id))
        .where(WorkOrder.branch_id == branch.id, WorkOrder.day.in_(strip_days))
        .group_by(WorkOrder.day)
    )
    if technician_assignee_ids is not None:
        count_stmt = count_stmt.where(WorkOrder.assignee_id.in_(technician_assignee_ids))
    counts = {d: c for d, c in (await db.execute(count_stmt)).all()}
    strip = [
        StripDayOut(day=d, weekday_he=_WEEKDAY_HE[d.weekday()], count=counts.get(d, 0))
        for d in strip_days
    ]

    orders_stmt = (
        select(WorkOrder, Assignee.name, Alert.title, Alert.severity)
        .join(Assignee, WorkOrder.assignee_id == Assignee.id)
        .outerjoin(Alert, WorkOrder.alert_id == Alert.id)
        .where(WorkOrder.branch_id == branch.id, WorkOrder.day == target_day)
        .order_by(WorkOrder.window_start, WorkOrder.id)
    )
    if technician_assignee_ids is not None:
        orders_stmt = orders_stmt.where(WorkOrder.assignee_id.in_(technician_assignee_ids))
    rows = (await db.execute(orders_stmt)).all()

    can_update = _can_update_for(user)
    chips = ChipsOut(done=0, in_progress=0, planned=0)
    by_discipline: dict[Discipline, list[WorkPlanOrderOut]] = {}
    for wo, assignee_name, alert_title, alert_severity in rows:
        if wo.status == WorkOrderStatus.DONE:
            chips.done += 1
        elif wo.status == WorkOrderStatus.IN_PROGRESS:
            chips.in_progress += 1
        else:
            chips.planned += 1
        by_discipline.setdefault(wo.discipline, []).append(
            WorkPlanOrderOut(
                id=wo.id,
                type=wo.type.value,
                status=wo.status.value,
                window_start=wo.window_start,
                window_end=wo.window_end,
                duration_est_min=wo.duration_est_min,
                assignee_name=assignee_name,
                supervisor=wo.supervisor,
                execution_notes=wo.execution_notes,
                alert_id=wo.alert_id,
                alert_title=alert_title,
                can_update=can_update,
                savings_ils=_savings_for(wo, alert_severity),
            )
        )

    groups = [
        DisciplineGroupOut(
            discipline=d.value, label_he=DISCIPLINE_LABELS[d], orders=by_discipline[d]
        )
        for d in Discipline
        if d in by_discipline
    ]

    return WorkPlanOut(day=target_day, strip=strip, chips=chips, groups=groups)


# --- POST /api/work-orders --------------------------------------------------


@router.post(
    "/work-orders",
    response_model=WorkOrderOut,
    dependencies=[require_roles(*_MANUAL_CREATE_ROLES)],
)
async def create_work_order(
    body: WorkOrderCreateIn,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> WorkOrderOut:
    branch = await _scoped_branch(db, body.branch_id, user)

    if body.window_end <= body.window_start:
        raise HTTPException(status_code=422, detail="window_end_must_be_after_window_start")

    assignee = await db.get(Assignee, body.assignee_id)
    if (
        assignee is None
        or body.discipline.value not in assignee.disciplines
        or branch.region.value not in assignee.regions
    ):
        raise HTTPException(status_code=422, detail="assignee_does_not_cover_discipline_region")

    work_order = WorkOrder(
        branch_id=branch.id,
        day=body.day,
        discipline=body.discipline,
        type=WorkOrderType(body.type),
        status=WorkOrderStatus.PLANNED,
        window_start=body.window_start,
        window_end=body.window_end,
        duration_est_min=body.duration_est_min,
        assignee_id=assignee.id,
        supervisor=body.supervisor,
        created_by=user.id,
    )
    db.add(work_order)
    await db.flush()

    db.add(
        AuditLog(
            actor=user.username,
            action="work_order_created",
            entity="work_order",
            details={
                "work_order_id": work_order.id,
                "branch_id": branch.id,
                "discipline": body.discipline.value,
                "type": body.type,
            },
        )
    )
    await db.commit()

    return _work_order_out(work_order, assignee.name)


# --- GET /api/work-orders (cross-branch manager list) -----------------------


class WorkOrderListOut(BaseModel):
    items: list[WorkOrderOut]
    total: int


class AssigneeOut(BaseModel):
    id: int
    name: str
    kind: str
    disciplines: list[str]
    regions: list[str]


@router.get(
    "/work-orders",
    response_model=WorkOrderListOut,
    dependencies=[require_roles(*_MANAGER_LIST_ROLES)],
)
async def list_work_orders(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    status: Annotated[WorkOrderStatus | None, Query()] = None,
    branch_id: Annotated[int | None, Query()] = None,
    discipline: Annotated[Discipline | None, Query()] = None,
) -> WorkOrderListOut:
    """Cross-branch work-order list for the manager work-plan screen.

    Region-scoped via `region_filter`: a national manager sees the whole
    fleet, a regional manager only their region (the join onto `Branch` is
    what the `Branch.region` predicate filters on — anti-leak). Newest day
    first, then soonest window. All three query filters are optional.
    `can_update` is uniformly true here: every row a manager sees is theirs to
    manage (`PATCH /api/work-orders/{id}` applies the same region scope).
    """
    stmt = (
        select(WorkOrder, Assignee.name, Branch.name, Alert.title, Alert.severity)
        .join(Assignee, WorkOrder.assignee_id == Assignee.id)
        .join(Branch, WorkOrder.branch_id == Branch.id)
        .outerjoin(Alert, WorkOrder.alert_id == Alert.id)
        .order_by(WorkOrder.day.desc(), WorkOrder.window_start, WorkOrder.id)
    )
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(scope)
    if status is not None:
        stmt = stmt.where(WorkOrder.status == status)
    if branch_id is not None:
        stmt = stmt.where(WorkOrder.branch_id == branch_id)
    if discipline is not None:
        stmt = stmt.where(WorkOrder.discipline == discipline)

    rows = (await db.execute(stmt)).all()
    can_update = _can_update_for(user)
    items = [
        _work_order_out(
            wo,
            assignee_name,
            alert_severity,
            branch_name=branch_name,
            alert_title=alert_title,
            can_update=can_update,
        )
        for wo, assignee_name, branch_name, alert_title, alert_severity in rows
    ]
    return WorkOrderListOut(items=items, total=len(items))


@router.get(
    "/assignees",
    response_model=list[AssigneeOut],
    dependencies=[require_roles(*_MANAGER_LIST_ROLES)],
)
async def list_assignees(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[AssigneeOut]:
    """Assignee pool for the create-work-order form's dropdown.

    A regional manager only sees assignees covering their own region (the
    create endpoint rejects an out-of-region assignee anyway — this keeps the
    picker from offering choices that would 422). A national manager (region
    `None`) sees the whole pool.
    """
    assignees = (await db.execute(select(Assignee).order_by(Assignee.id))).scalars().all()
    if user.region is not None:
        assignees = [a for a in assignees if user.region in a.regions]
    return [
        AssigneeOut(
            id=a.id,
            name=a.name,
            kind=a.kind.value,
            disciplines=a.disciplines,
            regions=a.regions,
        )
        for a in assignees
    ]


# --- PATCH /api/work-orders/{work_order_id} ---------------------------------


async def _scoped_work_order(
    db: AsyncSession, work_order_id: int, user: User
) -> tuple[WorkOrder, Assignee, Branch]:
    """Fetch (WorkOrder, Assignee, Branch) scoped to the caller's permissions.

    national: unrestricted. regional: branch.region == their region.
    technician: assignee.user_id == their id. Executive never reaches here
    (blocked by `require_roles` at the route level). 404 for missing,
    out-of-region, or (for technicians) not-assigned-to-them — no
    information leak about which reason applies.
    """
    stmt = (
        select(WorkOrder, Assignee, Branch)
        .join(Assignee, WorkOrder.assignee_id == Assignee.id)
        .join(Branch, WorkOrder.branch_id == Branch.id)
        .where(WorkOrder.id == work_order_id)
    )
    if user.role == Role.REGIONAL_MANAGER:
        stmt = stmt.where(Branch.region == user.region)
    elif user.role == Role.TECHNICIAN:
        stmt = stmt.where(Assignee.user_id == user.id)
    row = (await db.execute(stmt)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="not_found")
    return row[0], row[1], row[2]


@router.patch(
    "/work-orders/{work_order_id}",
    response_model=WorkOrderOut,
    dependencies=[require_roles(*_PATCH_ROLES)],
)
async def update_work_order(
    work_order_id: int,
    body: WorkOrderPatchIn,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> WorkOrderOut:
    work_order, assignee, _branch = await _scoped_work_order(db, work_order_id, user)
    target_status = WorkOrderStatus(body.status)

    if (work_order.status, target_status) not in _VALID_TRANSITIONS:
        raise HTTPException(status_code=409, detail="invalid_status_transition")

    if target_status == WorkOrderStatus.DONE and (
        not body.execution_notes or not body.execution_notes.strip()
    ):
        raise HTTPException(status_code=422, detail="execution_notes_required")

    if body.execution_notes is not None:
        work_order.execution_notes = body.execution_notes
    work_order.status = target_status

    now = datetime.now(UTC)
    db.add(
        AuditLog(
            actor=user.username,
            action="work_order_status_changed",
            entity="work_order",
            details={"work_order_id": work_order.id, "status": target_status.value},
        )
    )

    alert_severity: AlertSeverity | None = None
    if target_status == WorkOrderStatus.DONE:
        work_order.closed_at = now
        # ai orders close their linked alert here (the only *manual* alert
        # close path). The underlying Finding is deliberately left open —
        # score recovery follows the physical value dropping back under the
        # hysteresis floor (`app.engine.rules`), not this administrative
        # closure; see `app.models.alert.Alert.closed_reason` docstring and
        # `app.engine.alerts._revive_born_closed_sibling` (which only ever
        # revives `closed_reason == "dedup"` rows, never `"work_order"`).
        # `alert.severity` (captured here regardless of branch below) is also
        # exactly what `_savings_for` needs to price this now-closed order
        # for the response (spec §4.3 realized-savings, Plan 6 Task 4).
        if work_order.type == WorkOrderType.AI and work_order.alert_id is not None:
            alert = await db.get(Alert, work_order.alert_id)
            if alert is not None:
                alert_severity = alert.severity
                alert.status = AlertStatus.CLOSED
                alert.closed_at = now
                alert.closed_reason = "work_order"
                db.add(
                    AuditLog(
                        actor=user.username,
                        action="alert_closed",
                        entity="alert",
                        details={
                            "alert_id": alert.id,
                            "work_order_id": work_order.id,
                            "via": "work_order",
                        },
                    )
                )

    await db.commit()
    return _work_order_out(work_order, assignee.name, alert_severity)
