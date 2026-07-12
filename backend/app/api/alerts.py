"""Alerts-center API: list/ack/badge (PRD §5.1/§5.2), equipment mute (§6.2),
and the national-only Channel Outbox screen (§4.4) (Plan 5 Task 6).

Region scoping mirrors `branch_detail.py`/`branches.py`: a single query with
a region predicate, identical 404 for a missing id and an out-of-scope one
(no information leak about which reason applies).

Role guard (least-privilege, management-only mutations): every *mutating*
endpoint here (`ack`, `mute`, `unmute`) carries
`dependencies=[require_roles(*_MANAGER_ROLES)]` (national/regional manager
only), the same `require_roles`/403 mechanism `GET /api/outbox` uses to
restrict itself to national managers. Executive is view-only (spec §7 item
4) and technician is excluded too: `ack` sets `acknowledged_at`, which stops
the 2h escalation-to-national safety net (see `notify/engine.py`
`escalate_overdue`), and `mute` silences an equipment's alerts for up to 7
days (§6.2, visible to all, audited) — both management decisions. A
technician's actual workflow is updating their assigned work orders
(start/done/execution notes) via `PATCH /api/work-orders/{id}`, a separate,
unaffected endpoint. GET endpoints (`list_alerts`, `alerts_badge`,
`get_mute_state`) stay open to every authenticated role, including
executive and technician.

Mute-state shape (documented choice for Task 8's UI, per the brief's "pick
the lightest" call): rather than embedding mute info into every alerts-list
item (which would require a per-item subquery/join on every list request,
most of which show zero muted equipment), a dedicated
`GET /api/equipment/{id}/mute` returns the current state on demand — Task 8
calls it when rendering the equipment detail / mute button, not on every
alert row. `POST .../mute` and `POST .../unmute` return the same shape so
the UI can update from the mutation response without a second round trip.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.api.rbac import region_filter, require_roles
from app.core.db import get_db
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.audit import AuditLog
from app.models.fleet import Branch, Equipment
from app.models.notification import MuteRule, OutboxMessage
from app.models.user import Role, User
from app.notify.engine import active_mute

router = APIRouter(prefix="/api")

_IS_NEW_WINDOW = timedelta(seconds=60)
_DEFAULT_LIMIT = 50
_MAX_LIMIT = 200
_OUTBOX_CAP = 100
_MUTE_MAX_DAYS = 7

_SEVERITY_FILTERS = {
    "critical": AlertSeverity.CRITICAL,
    "warning": AlertSeverity.WARNING,
    "info": AlertSeverity.INFO,
}


class AlertOut(BaseModel):
    id: int
    branch_id: int
    branch_name: str
    title: str
    severity: str
    status: str
    explanation: str | None
    recommended_action: str | None
    repeat_count: int
    opened_at: datetime
    last_seen_at: datetime
    acknowledged_at: datetime | None
    equipment_label: str
    system: str
    is_new: bool


class AlertListOut(BaseModel):
    """Plan 6 Task 5: `GET /api/alerts` pagination envelope. `total` is the
    count over the SAME filtered scope as `items` (region + status/severity
    predicates), independent of `limit`/`offset`, so the frontend can always
    tell whether more pages exist (`items.length < total`) regardless of
    which page it's currently showing.
    """

    items: list[AlertOut]
    total: int


class BadgeOut(BaseModel):
    open: int


class MuteCreateIn(BaseModel):
    days: int = Field(ge=1, le=_MUTE_MAX_DAYS)
    reason: str = Field(min_length=1)


class MuteInfoOut(BaseModel):
    id: int
    reason: str
    starts_at: datetime
    ends_at: datetime
    created_by: int
    created_by_username: str


class MuteStateOut(BaseModel):
    muted: bool
    mute: MuteInfoOut | None


class OutboxOut(BaseModel):
    id: int
    alert_id: int
    user_id: int
    channel: str
    recipient: str
    subject: str | None
    body: str
    created_at: datetime


def _alert_out(alert: Alert, branch_name: str, equipment_label: str, system: str,
               now: datetime) -> AlertOut:
    return AlertOut(
        id=alert.id,
        branch_id=alert.branch_id,
        branch_name=branch_name,
        title=alert.title,
        severity=alert.severity.value,
        status=alert.status.value,
        explanation=alert.explanation,
        recommended_action=alert.recommended_action,
        repeat_count=alert.repeat_count,
        opened_at=alert.opened_at,
        last_seen_at=alert.last_seen_at,
        acknowledged_at=alert.acknowledged_at,
        equipment_label=equipment_label,
        system=system,
        is_new=(now - alert.opened_at) <= _IS_NEW_WINDOW,
    )


@router.get("/alerts", response_model=AlertListOut)
async def list_alerts(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    filter: Annotated[  # noqa: A002 (matches the brief's query param name)
        Literal["all", "open", "critical", "warning", "info"], Query()
    ] = "open",
    limit: Annotated[int, Query(ge=1, le=_MAX_LIMIT)] = _DEFAULT_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AlertListOut:
    """Plan 6 Task 5: paginated (`limit`/`offset`, default 50 / max 200) with
    a `total` count over the same filtered (region + status/severity) scope,
    independent of the page window — see `AlertListOut` docstring. `total`
    is computed via a second `count()` query over the identical predicate
    set (built once, reused for both the page query and the count) rather
    than a window function, since this table is demo-scale and a second
    simple query keeps the two queries trivially easy to reason about
    independently.
    """
    base_stmt = (
        select(Alert, Branch.name, Equipment.label, Equipment.system)
        .join(Branch, Alert.branch_id == Branch.id)
        .join(Equipment, Alert.equipment_id == Equipment.id)
    )
    scope = region_filter(user)
    if scope is not None:
        base_stmt = base_stmt.where(scope)

    if filter == "open":
        # Plan 6 final review I-1: "open" here means "in the active queue",
        # not strictly status==OPEN. A service_call_created alert is being
        # handled (its "קריאה נפתחה (משויכת)" badge is a *displayed*
        # lifecycle stage per PRD table 6) and must not silently vanish from
        # the default list on the next 60s/WS refetch just because a manager
        # acted on it. Deliberately asymmetric with the badge/KPI counts
        # (`alerts_badge` below, the notify WS badge frame in `notify_ws.py`,
        # and the overview `open_critical` KPI), which stay strictly
        # status==OPEN — those answer "how many need attention right now",
        # while this list answers "what's still active on the board".
        base_stmt = base_stmt.where(
            Alert.status.in_((AlertStatus.OPEN, AlertStatus.SERVICE_CALL_CREATED))
        )
    elif filter in _SEVERITY_FILTERS:
        # severity filters imply the "open" queue (PRD §5.1 chips context) ->
        # same OPEN + SERVICE_CALL_CREATED scope as filter=open, see above.
        base_stmt = base_stmt.where(
            Alert.status.in_((AlertStatus.OPEN, AlertStatus.SERVICE_CALL_CREATED)),
            Alert.severity == _SEVERITY_FILTERS[filter],
        )
    # filter == "all" -> no status/severity predicate.

    count_stmt = select(func.count()).select_from(base_stmt.with_only_columns(Alert.id).subquery())
    total = (await db.execute(count_stmt)).scalar_one()

    page_stmt = base_stmt.order_by(Alert.opened_at.desc()).limit(limit).offset(offset)
    rows = (await db.execute(page_stmt)).all()

    now = datetime.now(UTC)
    items = [
        _alert_out(alert, branch_name, equipment_label, system.value, now)
        for alert, branch_name, equipment_label, system in rows
    ]
    return AlertListOut(items=items, total=total)


async def _scoped_alert(db: AsyncSession, alert_id: int, user: User) -> tuple[Alert, str, str, str]:
    """Fetch (Alert, branch_name, equipment_label, system) scoped to caller's region.

    404 for both a nonexistent id and an out-of-scope one.
    """
    stmt = (
        select(Alert, Branch.name, Equipment.label, Equipment.system)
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
    alert, branch_name, equipment_label, system = row
    return alert, branch_name, equipment_label, system.value


_MANAGER_ROLES = (Role.NATIONAL_MANAGER, Role.REGIONAL_MANAGER)


@router.post(
    "/alerts/{alert_id}/ack",
    response_model=AlertOut,
    dependencies=[require_roles(*_MANAGER_ROLES)],
)
async def ack_alert(
    alert_id: int,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AlertOut:
    alert, branch_name, equipment_label, system = await _scoped_alert(db, alert_id, user)

    now = datetime.now(UTC)
    if alert.acknowledged_at is None:
        alert.acknowledged_at = now
        db.add(
            AuditLog(
                actor=user.username,
                action="alert_acknowledged",
                entity="alert",
                details={"alert_id": alert.id},
            )
        )
        await db.commit()
    else:
        await db.commit()
    return _alert_out(alert, branch_name, equipment_label, system, now)


@router.get("/alerts/badge", response_model=BadgeOut)
async def alerts_badge(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BadgeOut:
    """Plan 6 final review I-1 (deliberate asymmetry): unlike `filter=open`
    on `GET /api/alerts` (which now also includes `service_call_created` so
    a handled alert doesn't vanish from the list), the tab badge stays
    strictly `status==OPEN` — it means "needs attention", and a
    service-called alert is already being handled. Mirrored in the
    notify WS badge frame (`app.api.notify_ws._scoped_open_count`).
    """
    stmt = (
        select(Alert.id)
        .join(Branch, Alert.branch_id == Branch.id)
        .where(Alert.status == AlertStatus.OPEN)
    )
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(scope)
    count = len((await db.execute(stmt)).all())
    return BadgeOut(open=count)


async def _scoped_equipment(db: AsyncSession, equipment_id: int, user: User) -> Equipment:
    """Fetch equipment scoped to caller's region (via its branch); 404 if missing/out of scope."""
    stmt = (
        select(Equipment)
        .join(Branch, Equipment.branch_id == Branch.id)
        .where(Equipment.id == equipment_id)
    )
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(scope)
    equipment = (await db.execute(stmt)).scalar_one_or_none()
    if equipment is None:
        raise HTTPException(status_code=404, detail="not_found")
    return equipment


def _mute_info_out(mute: MuteRule, username: str) -> MuteInfoOut:
    return MuteInfoOut(
        id=mute.id,
        reason=mute.reason,
        starts_at=mute.starts_at,
        ends_at=mute.ends_at,
        created_by=mute.created_by,
        created_by_username=username,
    )


@router.get("/equipment/{equipment_id}/mute", response_model=MuteStateOut)
async def get_mute_state(
    equipment_id: int,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MuteStateOut:
    await _scoped_equipment(db, equipment_id, user)
    now = datetime.now(UTC)
    mute = await active_mute(db, equipment_id, now)
    if mute is None:
        return MuteStateOut(muted=False, mute=None)
    creator = await db.get(User, mute.created_by)
    return MuteStateOut(muted=True, mute=_mute_info_out(mute, creator.username if creator else ""))


@router.post(
    "/equipment/{equipment_id}/mute",
    response_model=MuteStateOut,
    dependencies=[require_roles(*_MANAGER_ROLES)],
)
async def mute_equipment(
    equipment_id: int,
    body: MuteCreateIn,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MuteStateOut:
    await _scoped_equipment(db, equipment_id, user)
    now = datetime.now(UTC)
    mute = MuteRule(
        equipment_id=equipment_id,
        created_by=user.id,
        reason=body.reason,
        starts_at=now,
        ends_at=now + timedelta(days=body.days),
    )
    db.add(mute)
    await db.flush()
    db.add(
        AuditLog(
            actor=user.username,
            action="equipment_muted",
            entity="equipment",
            details={
                "equipment_id": equipment_id,
                "mute_rule_id": mute.id,
                "days": body.days,
                "reason": body.reason,
            },
        )
    )
    await db.commit()
    return MuteStateOut(muted=True, mute=_mute_info_out(mute, user.username))


@router.post(
    "/equipment/{equipment_id}/unmute",
    response_model=MuteStateOut,
    dependencies=[require_roles(*_MANAGER_ROLES)],
)
async def unmute_equipment(
    equipment_id: int,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MuteStateOut:
    await _scoped_equipment(db, equipment_id, user)
    now = datetime.now(UTC)
    mute = await active_mute(db, equipment_id, now)
    if mute is None:
        raise HTTPException(status_code=404, detail="not_muted")
    mute.ends_at = now
    db.add(
        AuditLog(
            actor=user.username,
            action="equipment_unmuted",
            entity="equipment",
            details={"equipment_id": equipment_id, "mute_rule_id": mute.id},
        )
    )
    await db.commit()
    return MuteStateOut(muted=False, mute=None)


@router.get(
    "/outbox",
    response_model=list[OutboxOut],
    dependencies=[require_roles(Role.NATIONAL_MANAGER)],
)
async def list_outbox(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[OutboxOut]:
    stmt = select(OutboxMessage).order_by(OutboxMessage.created_at.desc()).limit(_OUTBOX_CAP)
    rows = (await db.execute(stmt)).scalars().all()
    return [
        OutboxOut(
            id=m.id,
            alert_id=m.alert_id,
            user_id=m.user_id,
            channel=m.channel,
            recipient=m.recipient,
            subject=m.subject,
            body=m.body,
            created_at=m.created_at,
        )
        for m in rows
    ]
