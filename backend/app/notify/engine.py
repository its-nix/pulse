"""Notification engine: routes Alerts to recipients, writes the delivery log,
renders the sms/email Channel Outbox, and handles quiet hours + mute +
escalation (PRD §6, Plan 5 Task 6 brief).

Wiring (mirrors `app.llm.narrate`'s post-`sync_alerts` hook pattern): three
entry points, each called from `app.main`, each wrapped there in a
try/except so a bug here can never fail a scheduler job:

  * `notify_new_alerts` — called right after `app.engine.alerts.sync_alerts`
    in BOTH `main._run_tick_job` and `main._run_forecast_job`.
  * `release_quiet_hours` and `escalate_overdue` — called from a dedicated
    5-minute scheduler job (`main._run_notify_maintenance_job`).

Task 7 / Task 8 contract (binding — read before touching either):

  * **`NotificationDelivery` rows ARE the outbound queue.** This module never
    pushes to a WebSocket and never calls a Web Push provider. Task 7's
    transports consume `channel IN ('in_app','push') AND status='pending'`
    rows, deliver them, and are responsible for setting
    `status='delivered', delivered_at=now()` (or `'failed'` on a hard
    failure, e.g. an expired push subscription) themselves — this module
    never transitions a row out of `'pending'` except via the quiet-hours
    release job (`'queued_quiet_hours' -> 'pending'`).
  * **`channel='sms'|'email'` rows are ALREADY delivered** the moment this
    module writes them (`status='delivered'`) — the paired `OutboxMessage`
    row (fully rendered Hebrew subject+body) IS the delivery; there is no
    real gateway in this demo (spec §4.4) and Task 7 has nothing further to
    do for these two channels beyond reading `OutboxMessage` for the
    `GET /api/outbox` screen.
  * **Payload shape guidance for Task 7's WS/push transport**: for each
    `pending` `in_app`/`push` row, join back to `Alert` (`alert_id`) for
    `title`/`severity`/`branch_id`/`equipment_id` — this module does not
    duplicate that payload into `meta` (kept empty `{}` today) to avoid two
    sources of truth; `meta` is reserved for Task 7 to record transport-level
    detail (e.g. `{"push_endpoint": ...}`) once it starts writing to these
    rows.
  * **`kind='initial'` vs `'escalation'`**: both are "first sight" for their
    trigger — `'initial'` rows are written by `notify_new_alerts` (covers a
    brand-new alert AND a long-idle re-notify of a still-open alert, see
    below), `'escalation'` rows only by `escalate_overdue`. Task 7/8 can use
    `kind` to pick a different toast style ("still open" banner) for
    escalations if desired; not required by this task.

Notify-on-open detection (self-healing, mirrors `app.llm.narrate`'s
"pick up work by re-querying a predicate" pattern rather than being handed a
batch): an alert needs an `'initial'` notification pass iff, at the moment
`notify_new_alerts` runs:

    (it has zero NotificationDelivery rows at all)
    OR
    (alert.closed_at IS NULL AND newest_delivery.created_at < alert.last_seen_at - 1h)

The first arm covers a brand-new alert. The second arm covers two related
cases with one rule: (a) a **revived** alert (`app.engine.alerts` reopens a
born-closed dedup sibling with `last_seen_at=now`, `closed_at=None`, while
its old deliveries are — by construction — well over an hour stale, so the
gap always exceeds 1h right after revival: it always re-notifies), and (b) a
**long-running, continuously re-dedup'd** condition — `last_seen_at` keeps
advancing to "now" on every dedup hit (see `app.engine.alerts` module
docstring), so once the newest delivery is more than an hour behind
`last_seen_at`, the alert re-notifies. Immediately after that re-notify, the
newest delivery's `created_at` is ~now, so the gap collapses back under 1h —
the alert will not re-notify again until another full hour of continued
activity has passed, i.e. **at most once per dedup window** for any given
stretch of sustained activity. This condition is deliberately independent of
`kind`: an `'escalation'` delivery also counts as "newest delivery" and
pushes the next `'initial'` re-notify further out, which is correct (the
recipients were just re-contacted).

Recipient x channel matrix (Task 6 brief's binding fallback — the design doc
spec §4.4 paraphrases PRD §6.1 rather than tabling it verbatim, e.g. it does
not enumerate exact `info` recipients, so the brief's table is what this
module implements; see task-6-report.md "matrix source" for the reasoning):

    severity  recipients                                          channels
    --------  --------------------------------------------------  ------------------------
    critical  national managers + regional manager(s) of the       in_app, push, sms, email
              alert's branch region + technician(s) of that
              region (on-call placeholder; no contractor
              integration in this project)
    warning   regional manager(s) of the branch's region           in_app, push, email
    info      national managers + regional manager(s) of the       in_app
              branch's region

Quiet hours (22:00-06:30 Asia/Jerusalem): critical always bypasses this
entirely. warning/info deliveries created during quiet hours get
`status='queued_quiet_hours'` (no `OutboxMessage` yet) instead of
`'pending'`/`'delivered'`; `release_quiet_hours` flips them once `now` is
outside the window, rendering the outbox for sms/email at *release* time
(not creation time) since that's when the message is actually "sent".

Mute: `app.engine.alerts` is untouched — a muted equipment's alerts are
still created. This module still computes the full recipient x channel set
for a muted alert (so the matrix itself is exercised and testable) but
writes every row `status='muted'` instead of dispatching it, and creates no
`OutboxMessage` — the row IS the audit trail of what was suppressed. Mute
takes priority over quiet hours (a muted critical alert's rows are
`'muted'`, not `'pending'`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.audit import AuditLog
from app.models.fleet import Branch, Equipment
from app.models.notification import MuteRule, NotificationDelivery, OutboxMessage
from app.models.user import Role, User

IL_TZ = ZoneInfo("Asia/Jerusalem")
_QUIET_START = time(22, 0)
_QUIET_END = time(6, 30)

_STALE_RENOTIFY_WINDOW = timedelta(hours=1)
_ESCALATION_UNACK_WINDOW = timedelta(hours=2)

_SYSTEM_ACTOR = "system"

# Channels per Alert severity (Task 6 brief matrix — see module docstring).
_CHANNELS: dict[AlertSeverity, tuple[str, ...]] = {
    AlertSeverity.CRITICAL: ("in_app", "push", "sms", "email"),
    AlertSeverity.WARNING: ("in_app", "push", "email"),
    AlertSeverity.INFO: ("in_app",),
}
_OUTBOX_CHANNELS = frozenset({"sms", "email"})

# Hebrew severity wording for the outbox body prose (matches
# app.llm.opencode's _SEVERITY_HE convention) — the rest of the rendered
# sms/email body is Hebrew, so the severity word must be too rather than
# leaking the raw English enum value into an otherwise-Hebrew sentence.
_SEVERITY_HE: dict[AlertSeverity, str] = {
    AlertSeverity.CRITICAL: "קריטי",
    AlertSeverity.WARNING: "אזהרה",
    AlertSeverity.INFO: "מידע",
}


@dataclass
class NotifyOutcome:
    """Counts from one `notify_new_alerts` call."""

    alerts_notified: int = 0
    deliveries_created: int = 0


def _audit(db: AsyncSession, action: str, *, entity: str, **details: object) -> None:
    db.add(AuditLog(actor=_SYSTEM_ACTOR, action=action, entity=entity, details=dict(details)))


def in_quiet_hours(now: datetime) -> bool:
    """22:00-06:30 Asia/Jerusalem, wrapping past midnight."""
    local = now.astimezone(IL_TZ).time()
    return local >= _QUIET_START or local < _QUIET_END


async def is_muted(db: AsyncSession, equipment_id: int, now: datetime) -> bool:
    """True iff an active MuteRule covers this equipment at `now`."""
    stmt = select(MuteRule.id).where(
        MuteRule.equipment_id == equipment_id,
        MuteRule.starts_at <= now,
        MuteRule.ends_at > now,
    )
    return (await db.execute(stmt)).first() is not None


async def active_mute(db: AsyncSession, equipment_id: int, now: datetime) -> MuteRule | None:
    """The active MuteRule for this equipment at `now`, if any (for the mute-state API)."""
    stmt = (
        select(MuteRule)
        .where(
            MuteRule.equipment_id == equipment_id,
            MuteRule.starts_at <= now,
            MuteRule.ends_at > now,
        )
        .order_by(MuteRule.ends_at.desc())
        .limit(1)
    )
    return (await db.execute(stmt)).scalars().first()


async def _recipients_for(db: AsyncSession, *, severity: AlertSeverity, region: str) -> list[User]:
    """Distinct recipients for this severity, scoped to the alert's branch region."""
    if severity == AlertSeverity.CRITICAL:
        where = or_(
            User.role == Role.NATIONAL_MANAGER,
            and_(User.role == Role.REGIONAL_MANAGER, User.region == region),
            and_(User.role == Role.TECHNICIAN, User.region == region),
        )
    elif severity == AlertSeverity.WARNING:
        where = and_(User.role == Role.REGIONAL_MANAGER, User.region == region)
    else:
        where = or_(
            User.role == Role.NATIONAL_MANAGER,
            and_(User.role == Role.REGIONAL_MANAGER, User.region == region),
        )
    stmt = select(User).where(where, User.is_active.is_(True)).order_by(User.id)
    return list((await db.execute(stmt)).scalars().all())


def _render_outbox(
    *, alert: Alert, equipment: Equipment, branch: Branch, user: User, channel: str
) -> tuple[str | None, str]:
    """Fully-rendered Hebrew sms/email body (spec §4.4 "Channel Outbox").

    Deliberately does not depend on `alert.explanation` (LLM narration runs
    *after* this module in the scheduler order and may still be `None`) —
    the deterministic title + equipment/branch context is always available
    and always Hebrew.
    """
    severity_he = _SEVERITY_HE[alert.severity]
    body = f"{branch.name} — {equipment.label}: {alert.title} (חומרה: {severity_he})"
    if alert.explanation:
        body += f". {alert.explanation}"
    if channel == "email":
        subject = f"[{alert.severity.value}] {alert.title} — {branch.name}"
        return subject, body
    return None, body


async def _dispatch(
    db: AsyncSession,
    *,
    alert: Alert,
    equipment: Equipment,
    branch: Branch,
    kind: str,
    now: datetime,
) -> int:
    """Create every NotificationDelivery (+ OutboxMessage) row for one alert/kind.

    Mute takes priority: if the equipment is actively muted, every row is
    written `status='muted'` and no `OutboxMessage` is created. Otherwise,
    critical bypasses quiet hours entirely; warning/info created during
    quiet hours are queued instead of dispatched.
    """
    muted = await is_muted(db, equipment.id, now)
    quiet = alert.severity != AlertSeverity.CRITICAL and in_quiet_hours(now)
    recipients = await _recipients_for(db, severity=alert.severity, region=branch.region.value)
    channels = _CHANNELS[alert.severity]

    created = 0
    for user in recipients:
        for channel in channels:
            if muted:
                status = "muted"
            elif quiet:
                status = "queued_quiet_hours"
            elif channel in _OUTBOX_CHANNELS:
                status = "delivered"
            else:
                status = "pending"

            delivery = NotificationDelivery(
                alert_id=alert.id,
                user_id=user.id,
                channel=channel,
                kind=kind,
                status=status,
                created_at=now,
                delivered_at=now if status == "delivered" else None,
            )
            db.add(delivery)
            created += 1

            if status == "delivered" and channel in _OUTBOX_CHANNELS:
                subject, body = _render_outbox(
                    alert=alert, equipment=equipment, branch=branch, user=user, channel=channel
                )
                db.add(
                    OutboxMessage(
                        alert_id=alert.id,
                        user_id=user.id,
                        channel=channel,
                        recipient=user.username,
                        subject=subject,
                        body=body,
                        created_at=now,
                    )
                )
    return created


async def notify_new_alerts(db: AsyncSession, *, now: datetime) -> NotifyOutcome:
    """Dispatch `kind='initial'` deliveries for every OPEN alert that needs one.

    See module docstring "Notify-on-open detection" for the exact predicate.
    Idempotent within a single call to the extent the predicate is: an alert
    just dispatched has a brand-new `created_at` (`now`), so it will not
    match the predicate again until either an hour of continued dedup
    activity passes or it is revived after closing.
    """
    deliv_agg = (
        select(
            NotificationDelivery.alert_id.label("alert_id"),
            func.count().label("cnt"),
            func.max(NotificationDelivery.created_at).label("newest"),
        )
        .group_by(NotificationDelivery.alert_id)
        .subquery()
    )
    stmt = (
        select(Alert, Equipment, Branch, deliv_agg.c.cnt, deliv_agg.c.newest)
        .join(Equipment, Alert.equipment_id == Equipment.id)
        .join(Branch, Alert.branch_id == Branch.id)
        .outerjoin(deliv_agg, deliv_agg.c.alert_id == Alert.id)
        .where(Alert.status == AlertStatus.OPEN)
    )
    rows = (await db.execute(stmt)).all()

    outcome = NotifyOutcome()
    for alert, equipment, branch, cnt, newest in rows:
        needs_notify = cnt is None or (
            newest is not None and newest < alert.last_seen_at - _STALE_RENOTIFY_WINDOW
        )
        if not needs_notify:
            continue
        created = await _dispatch(db, alert=alert, equipment=equipment, branch=branch,
                                   kind="initial", now=now)
        outcome.alerts_notified += 1
        outcome.deliveries_created += created

    await db.commit()
    return outcome


async def release_quiet_hours(db: AsyncSession, *, now: datetime) -> int:
    """Flip `queued_quiet_hours` deliveries once `now` is outside quiet hours.

    in_app/push -> `status='pending'` (Task 7's transports pick these up).
    sms/email -> rendered to `OutboxMessage` right now and `status='delivered'`
    (release time IS send time for these two channels — see module
    docstring "Quiet hours" section). Returns the count released; a no-op
    (returns 0) while still inside quiet hours.

    Plan 5 final review F2: a row queued at (say) 23:00 for an alert that
    hysteresis-closes overnight must NOT deliver at the ~06:30 release —
    that would render a fresh sms/email `OutboxMessage` and surface a
    toast/push for an issue that no longer exists. So this join also loads
    the parent `Alert` and checks `status == OPEN` at release time: a row
    whose alert is no longer open is moved to the terminal `status='stale'`
    instead (`meta={"reason": "alert_closed_before_release"}`) — no
    `OutboxMessage` is rendered and it is never flipped to `'pending'`. Only
    still-open alerts' rows release normally. `'stale'` rows are terminal
    (like `'delivered'`/`'muted'`) and are not picked up by any later pass.
    """
    if in_quiet_hours(now):
        return 0

    stmt = (
        select(NotificationDelivery, Alert, Equipment, Branch, User)
        .join(Alert, NotificationDelivery.alert_id == Alert.id)
        .join(Equipment, Alert.equipment_id == Equipment.id)
        .join(Branch, Alert.branch_id == Branch.id)
        .join(User, NotificationDelivery.user_id == User.id)
        .where(NotificationDelivery.status == "queued_quiet_hours")
    )
    rows = (await db.execute(stmt)).all()
    released = 0
    for delivery, alert, equipment, branch, user in rows:
        if alert.status != AlertStatus.OPEN:
            delivery.status = "stale"
            delivery.meta = {"reason": "alert_closed_before_release"}
            continue

        if delivery.channel in _OUTBOX_CHANNELS:
            delivery.status = "delivered"
            delivery.delivered_at = now
            subject, body = _render_outbox(
                alert=alert, equipment=equipment, branch=branch, user=user, channel=delivery.channel
            )
            db.add(
                OutboxMessage(
                    alert_id=alert.id,
                    user_id=user.id,
                    channel=delivery.channel,
                    recipient=user.username,
                    subject=subject,
                    body=body,
                    created_at=now,
                )
            )
        else:
            delivery.status = "pending"
        released += 1

    await db.commit()
    return released


async def escalate_overdue(db: AsyncSession, *, now: datetime) -> int:
    """Escalate every critical alert unacknowledged for >2h, exactly once.

    "Original recipients + national managers": the critical recipient
    formula (`_recipients_for(severity=CRITICAL, ...)`) already always
    includes national managers, so re-running it for the escalation dispatch
    satisfies both halves of that phrase in one call. Escalation still
    routes through `_dispatch`, so a muted equipment's escalation rows are
    `status='muted'` too (an already-suppressed alert should not suddenly
    start paging people just because it aged past 2h unacknowledged).

    Guarded to fire once per alert via "no prior *real* `kind='escalation'`
    row" — deliberately **excluding** `status='muted'` escalation rows from
    that guard. A `'muted'` row is a suppression record, not a notification:
    if the equipment was muted when the alert first aged past 2h, the guard
    must not latch permanently, otherwise a later mute expiry (mutes are
    capped at 7 days) leaves a still-open, still-unacknowledged critical
    alert with escalation silently disabled for the rest of its lifetime
    (see task-6-review.md Important #2). Once the mute expires, this
    predicate correctly makes the alert eligible again and it escalates for
    real.

    `status='failed'` rows are deliberately NOT excluded (they still count
    as "already escalated"): `'failed'` can only ever be written later by
    Task 7's transport for the `in_app`/`push` rows of a *non-muted*
    escalation dispatch (this module itself only ever writes
    `'muted'`/`'pending'`/`'delivered'` — never `'failed'` — since critical
    alerts always bypass quiet hours, see `_dispatch`). A non-muted
    escalation dispatch always also writes `'delivered'` `sms`/`email` rows
    in the same batch (as long as any recipient exists, which the critical
    matrix guarantees whenever an active national manager exists), so a real
    escalation is already guard-satisfied by those `'delivered'` rows
    regardless of what later happens to the `in_app`/`push` ones. Treating a
    transport-level `'failed'` as "not yet escalated" would therefore be
    both unnecessary and wrong: the recipient *was* genuinely paged for this
    escalation (via sms/email at minimum); only `'muted'` means "no one was
    ever actually contacted."
    """
    cutoff = now - _ESCALATION_UNACK_WINDOW
    already_escalated = select(NotificationDelivery.alert_id).where(
        NotificationDelivery.kind == "escalation",
        NotificationDelivery.status != "muted",
    )
    stmt = (
        select(Alert, Equipment, Branch)
        .join(Equipment, Alert.equipment_id == Equipment.id)
        .join(Branch, Alert.branch_id == Branch.id)
        .where(
            Alert.severity == AlertSeverity.CRITICAL,
            Alert.status == AlertStatus.OPEN,
            Alert.acknowledged_at.is_(None),
            Alert.opened_at < cutoff,
            Alert.id.not_in(already_escalated),
        )
    )
    rows = (await db.execute(stmt)).all()
    count = 0
    for alert, equipment, branch in rows:
        await _dispatch(db, alert=alert, equipment=equipment, branch=branch,
                         kind="escalation", now=now)
        _audit(db, "alert_escalated", entity="alert", alert_id=alert.id,
               opened_at=alert.opened_at.isoformat())
        count += 1

    await db.commit()
    return count
