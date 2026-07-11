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
module implements; see task-6-report.md "matrix source" for the reasoning).
**Plan 6 Task 5 update (PRD §6.1 table 7, binding — replaces the immediate
warning/info email of the original Task 6 matrix)**: `info` gains an `email`
channel it never had before (weekly digest); `warning`'s `email` channel is
now a daily digest instead of an immediate send; `sms` stays critical-only,
matching table 7 ("SMS למנהל אזור" is listed only on the critical row):

    severity  recipients                                          channels
    --------  --------------------------------------------------  ------------------------
    critical  national managers + regional manager(s) of the       in_app, push, sms, email
              alert's branch region + technician(s) of that        (all immediate, unchanged)
              region (on-call placeholder; no contractor
              integration in this project)
    warning   regional manager(s) of the branch's region           in_app, push (immediate,
                                                                     batched/queued per quiet
                                                                     hours as before), email
                                                                     (DAILY digest — see below)
    info      national managers + regional manager(s) of the       in_app (immediate), email
              branch's region                                      (WEEKLY digest — see below)

Quiet hours (22:00-06:30 Asia/Jerusalem): critical always bypasses this
entirely. warning/info `in_app`/`push` deliveries created during quiet hours
get `status='queued_quiet_hours'` (no `OutboxMessage` yet) instead of
`'pending'`/`'delivered'`; `release_quiet_hours` flips them once `now` is
outside the window. **`email` rows are NOT subject to quiet hours at all**
(Plan 6 Task 5): a digest's send time is fixed by its own cron schedule
(`render_daily_digest`/`render_weekly_digest`, see below), so queuing an
individual email row for quiet-hours release would be meaningless — the row
goes straight to `status='digest_pending'` the moment it's dispatched,
regardless of the clock. `sms` never queues either (critical-only, and
critical bypasses quiet hours entirely) — so `release_quiet_hours` now only
ever sees `in_app`/`push` rows.

Mute: `app.engine.alerts` is untouched — a muted equipment's alerts are
still created. This module still computes the full recipient x channel set
for a muted alert (so the matrix itself is exercised and testable) but
writes every row `status='muted'` instead of dispatching it, and creates no
`OutboxMessage` — the row IS the audit trail of what was suppressed. Mute
takes priority over quiet hours (a muted critical alert's rows are
`'muted'`, not `'pending'`), and over the digest (a muted alert's email row
is `'muted'`, never `'digest_pending'`, so it never appears in a digest).

Digests (Plan 6 Task 5, PRD §6.1 table 7): `render_daily_digest` (warning)
and `render_weekly_digest` (info) are the only things that ever consume
`status='digest_pending'` rows, called from dedicated cron scheduler jobs
(`app.main`, 07:00 Israel daily / Sunday weekly — quiet-hours release ends
06:30, so an overnight-queued-then-released warning's `in_app`/`push` rows
are already resolved by the time the digest runs, even though its `email`
row was `digest_pending` all along and unaffected by the release). Both
group their pending rows by `user_id` (then by `branch_id` within one user's
body) and render exactly ONE `OutboxMessage` per user per run — never one
per alert, that's the entire point of a digest replacing per-alert email.

Closed-alert handling is deliberately ASYMMETRIC between the two digests
(Plan 6 final review I-2): the DAILY (warning) digest skips a row whose
alert is no longer `AlertStatus.OPEN` by render time — flipped straight to
`status='stale'` (`meta={"reason": "alert_closed_before_digest"}`),
mirroring `release_quiet_hours`' F2 stale-handling, because a warning
resolved before its next-morning digest needs no action email. The WEEKLY
(info) digest does NOT skip closed alerts: T1's INFO aging closes every
open INFO finding within ~1 day, so on a 7-day cadence almost every info
row would otherwise be stale-skipped before ever digesting, leaving the
"סיכום שבועי" (PRD §6.1 table 7) structurally near-empty. The weekly digest
is a retrospective summary of the week's informational events, not an
actionable queue, so closed info rows are still rendered — annotated with a
"· נסגר" suffix — and marked `'delivered'` like any other row; they are
never stale-marked. See `_render_digest` for the implementation. Idempotent:
once a run processes every `digest_pending` row for its severity, a second
run in the same period finds none and sends nothing (returns 0).
"""

from __future__ import annotations

from collections import defaultdict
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

# Channels per Alert severity (Task 6 brief matrix, updated by Plan 6 Task 5
# per PRD §6.1 table 7 — see module docstring "Recipient x channel matrix").
_CHANNELS: dict[AlertSeverity, tuple[str, ...]] = {
    AlertSeverity.CRITICAL: ("in_app", "push", "sms", "email"),
    AlertSeverity.WARNING: ("in_app", "push", "email"),
    AlertSeverity.INFO: ("in_app", "email"),
}
_OUTBOX_CHANNELS = frozenset({"sms", "email"})
# Severities whose `email` channel is a digest (Plan 6 Task 5) rather than an
# immediate send — `sms` is critical-only and always immediate; `critical`'s
# own `email` is also always immediate (see `_dispatch`).
_DIGEST_SEVERITIES = frozenset({AlertSeverity.WARNING, AlertSeverity.INFO})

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
    written `status='muted'` and no `OutboxMessage` is created. Otherwise:
      * `email` on a `warning`/`info` alert (Plan 6 Task 5) -> always
        `'digest_pending'`, independent of quiet hours (its send time is the
        digest cron, not "now") — checked BEFORE the quiet-hours branch so
        it never falls into `queued_quiet_hours`.
      * critical bypasses quiet hours entirely for every other channel too.
      * warning/info `in_app`/`push` created during quiet hours are queued
        instead of dispatched.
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
            elif channel == "email" and alert.severity in _DIGEST_SEVERITIES:
                status = "digest_pending"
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


async def release_quiet_hours(db: AsyncSession, *, now: datetime, force: bool = False) -> int:
    """Flip `queued_quiet_hours` deliveries once `now` is outside quiet hours.

    -> `status='pending'` (Task 7's transports pick these up). Returns the
    count released; a no-op (returns 0) while still inside quiet hours.

    `force` (Plan 7 Task 4, demo panel "שחרר תור התראות" button): bypasses
    the `in_quiet_hours(now)` guard entirely so a presenter can release the
    queue on demand regardless of the actual wall-clock — a demo running at
    2pm still needs to show what an evening quiet-hours release looks like.
    Every other rule below (alert-closed-before-release -> `'stale'`, only
    `queued_quiet_hours` rows touched) applies identically whether the call
    is clock-driven or forced; only the entry guard differs.

    Plan 6 Task 5 simplification: since `_dispatch` now routes `email` on
    warning/info straight to `'digest_pending'` (never `'queued_quiet_hours'`,
    see module docstring "Quiet hours") and `sms` is critical-only (always
    bypasses quiet hours), the only channels that can ever be
    `'queued_quiet_hours'` are `in_app`/`push` — this function no longer
    renders any `OutboxMessage` at release time (that used to happen for the
    old immediate warning email; digests own all email rendering now).

    Plan 5 final review F2 (still binding): a row queued at (say) 23:00 for
    an alert that hysteresis-closes overnight must NOT flip to `'pending'`
    at the ~06:30 release — that would surface a toast/push for an issue
    that no longer exists. So this join also loads the parent `Alert` and
    checks `status == OPEN` at release time: a row whose alert is no longer
    open is moved to the terminal `status='stale'` instead
    (`meta={"reason": "alert_closed_before_release"}`). Only still-open
    alerts' rows release normally. `'stale'` rows are terminal (like
    `'delivered'`/`'muted'`) and are not picked up by any later pass.
    """
    if not force and in_quiet_hours(now):
        return 0

    stmt = (
        select(NotificationDelivery, Alert)
        .join(Alert, NotificationDelivery.alert_id == Alert.id)
        .where(NotificationDelivery.status == "queued_quiet_hours")
    )
    rows = (await db.execute(stmt)).all()
    released = 0
    for delivery, alert in rows:
        if alert.status != AlertStatus.OPEN:
            delivery.status = "stale"
            delivery.meta = {"reason": "alert_closed_before_release"}
            continue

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


# --- digests (Plan 6 Task 5, PRD §6.1 table 7) --------------------------------


def _digest_line(alert: Alert, equipment: Equipment) -> str:
    """One per-alert line inside a digest body: title, equipment, time, severity word."""
    ts = alert.opened_at.astimezone(IL_TZ).strftime("%d/%m %H:%M")
    return f"{alert.title} | {equipment.label} | {ts} | חומרה: {_SEVERITY_HE[alert.severity]}"


def _digest_header(kind: str, now: datetime) -> str:
    if kind == "daily":
        date_str = now.astimezone(IL_TZ).strftime("%d/%m/%Y")
        return f"סיכום התראות יומי — {date_str}"
    return "סיכום התראות שבועי"


async def _render_digest(
    db: AsyncSession, *, now: datetime, severity: AlertSeverity, kind: str
) -> int:
    """Shared implementation of `render_daily_digest`/`render_weekly_digest` —
    see module docstring "Digests" section for the full contract. Collects
    every `status='digest_pending', channel='email'` row of `severity`,
    groups by user (then by branch within one user's body), renders ONE
    `OutboxMessage` per user, and marks those rows `'delivered'`. Returns the
    number of digest emails sent (i.e. distinct users with at least one
    rendered row) — 0 is a valid idempotent no-op when rerun with nothing
    left pending.

    Plan 6 final review I-2 (deliberate asymmetry, `kind == "daily"` vs
    `"weekly"`): the DAILY (warning) digest keeps skip-if-closed — a row
    whose alert already closed is dropped from the body and marked
    `'stale'` (`reason="alert_closed_before_digest"`), because a warning
    resolved before its next-morning digest needs no action email. The
    WEEKLY (info) digest does NOT skip closed alerts: T1's INFO aging closes
    every open INFO finding at Israel-day rollover (max lifetime ~1 day),
    so with a 7-day digest cadence nearly every info row would otherwise be
    `alert_closed_before_digest`-skipped before the weekly run ever sees it,
    making the "סיכום שבועי" (PRD §6.1 table 7) structurally near-empty. The
    weekly digest is a *retrospective* summary of what happened that week,
    not an actionable queue, so a closed info alert still belongs in the
    body — it is included and annotated with a "· נסגר" suffix (see
    `_digest_line` call below) instead of being stale-marked. Only the daily
    digest's closed rows are ever written as `'stale'`; every weekly row is
    always `'delivered'` (either rendered as-is or with the closed
    annotation), so INFO rows are never stale-marked by the digest — only
    delivered.

    `OutboxMessage.alert_id` is a non-null FK to a single alert, but a digest
    summarizes many; the schema wasn't extended for a multi-alert message
    (Task 5 scope keeps `models/notification.py` to a docstring-only change),
    so the lowest alert id among the digest's contents is stored as a
    representative reference — traceability only, the full list lives in
    `body`.

    **Double-send guard (Plan 8 Task 6 / P7 mandate 5, binding):** the manual
    "run digest now" demo endpoints (`app.api.demo`) call this exact function
    with a caller-supplied `now`, and can therefore land in the same minute
    as the cron-scheduled call — two ~concurrent runs racing to claim the
    same `digest_pending` rows. This was NOT atomic before this fix: a plain
    `SELECT` here let two overlapping transactions both read the same rows
    while still `digest_pending` (neither had committed yet), both render an
    `OutboxMessage`, and both mark the rows `'delivered'` — a genuine
    double-send, invisible to `test_daily_digest_idempotent_rerun_sends_nothing`
    because that test's two calls are sequential, not concurrent. Fixed with
    `.with_for_update(of=NotificationDelivery)` on the claiming `SELECT` —
    the same row-lock pattern `app.api.insights._scoped_insight` already
    uses for `convert_insight`'s TOCTOU fix. `of=NotificationDelivery` scopes
    the lock to just that table (the other four are all INNER JOINs here, so
    locking them too would be both unsupported by Postgres in some plans and
    needlessly contentious — e.g. it would fight `app.engine.alerts`'
    dedup/close writes on the same `Alert` rows for no reason). Under
    PostgreSQL READ COMMITTED (this project's default, see `tests/conftest.py`
    — a real Postgres via testcontainers, not sqlite), a second transaction
    blocked on a `FOR UPDATE` row a first transaction already committed a
    status change to will, once unblocked, **re-check this query's WHERE
    clause against the now-committed row** and silently drop it from the
    result set if it no longer matches (i.e. is no longer `digest_pending`)
    — so the loser's claim comes back empty for every row the winner already
    took, and it renders nothing for those rows. See
    `test_render_digest_concurrent_calls_do_not_double_send` (mirrors
    `test_convert_concurrent_race_returns_409_not_second_work_order`'s
    two-independent-session pattern) for the regression proof.
    """
    stmt = (
        select(NotificationDelivery, Alert, Equipment, Branch, User)
        .join(Alert, NotificationDelivery.alert_id == Alert.id)
        .join(Equipment, Alert.equipment_id == Equipment.id)
        .join(Branch, Alert.branch_id == Branch.id)
        .join(User, NotificationDelivery.user_id == User.id)
        .where(
            NotificationDelivery.status == "digest_pending",
            NotificationDelivery.channel == "email",
            Alert.severity == severity,
        )
        .order_by(User.id, Branch.name, Alert.opened_at)
        .with_for_update(of=NotificationDelivery)
    )
    rows = (await db.execute(stmt)).all()

    Row = tuple[NotificationDelivery, Alert, Equipment, Branch, User]
    by_user: dict[int, list[Row]] = defaultdict(list)
    for delivery, alert, equipment, branch, user in rows:
        if kind == "daily" and alert.status != AlertStatus.OPEN:
            delivery.status = "stale"
            delivery.meta = {"reason": "alert_closed_before_digest"}
            continue
        by_user[user.id].append((delivery, alert, equipment, branch, user))

    header = _digest_header(kind, now)
    sent = 0
    for items in by_user.values():
        user = items[0][4]
        by_branch: dict[int, list[Row]] = defaultdict(list)
        for item in items:
            by_branch[item[3].id].append(item)

        lines = [header, ""]
        for branch_items in by_branch.values():
            branch = branch_items[0][3]
            lines.append(f"{branch.name}:")
            for delivery, alert, equipment, _branch, _user in branch_items:
                line = _digest_line(alert, equipment)
                if alert.status != AlertStatus.OPEN:
                    # Weekly-only path (daily's closed rows were skipped
                    # above): annotate rather than hide (I-2).
                    line += " · נסגר"
                lines.append(f"  • {line}")
                delivery.status = "delivered"
                delivery.delivered_at = now
            lines.append("")
        lines.append(f'סה"כ {len(items)} התראות.')
        body = "\n".join(lines)

        representative_alert_id = min(alert.id for _d, alert, _e, _b, _u in items)
        db.add(
            OutboxMessage(
                alert_id=representative_alert_id,
                user_id=user.id,
                channel="email",
                recipient=user.username,
                subject=header,
                body=body,
                created_at=now,
            )
        )
        sent += 1

    await db.commit()
    return sent


async def render_daily_digest(db: AsyncSession, *, now: datetime) -> int:
    """Daily per-user WARNING digest email (PRD §6.1 table 7 "סיכום יומי
    במייל"). Own cron cadence (`app.main`, 07:00 Israel) — idempotent, see
    module docstring "Digests" section.
    """
    return await _render_digest(db, now=now, severity=AlertSeverity.WARNING, kind="daily")


async def render_weekly_digest(db: AsyncSession, *, now: datetime) -> int:
    """Weekly per-user INFO digest email (PRD §6.1 table 7 "סיכום שבועי").
    Own cron cadence (`app.main`, Sunday 07:00 Israel) — idempotent, see
    module docstring "Digests" section.
    """
    return await _render_digest(db, now=now, severity=AlertSeverity.INFO, kind="weekly")
