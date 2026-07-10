"""Delivery transports for `NotificationDelivery` rows (Plan 5 Task 7).

`app.notify.engine` (Task 6) writes rows; this module is the *only* place
that ever moves an `in_app`/`push` row out of `'pending'`. See
`app.notify.engine`'s module docstring "Task 7 / Task 8 contract" for the
full handoff — summarized here from this side:

  * `channel='in_app'`, `status='pending'` -> published onto
    `app.notify.bus` for that row's `user_id` and immediately marked
    `'delivered'`. **Decision (binding, per Task 7 brief):** delivery is
    defined as "published to the bus", not "received by a live socket" —
    the WS is best-effort live plumbing (`app.api.notify_ws`); the durable
    in-app surface is the alerts screen (Plan 5 Task 8), and alerts
    themselves already live in the `alerts` table regardless of what this
    module does. A user with no open WebSocket simply never sees the toast
    for that row, but the alert is still there next time they open
    `/alerts` — nothing is "lost".
  * `channel='push'`, `status='pending'`, `alert.severity == critical` ->
    sent immediately via `send_web_push` (each engine/maintenance cycle
    that calls `dispatch_pending`, i.e. every tick, every forecast run, and
    every 5-minute notify-maintenance run — see `app.main` wiring).
  * `channel='push'`, `status='pending'`, `alert.severity == warning` ->
    deliberately left `'pending'` here; `push_warning_batch` (a dedicated
    hourly scheduler job) is the only thing that ever dispatches these,
    batched one summary push per user.
  * `channel` in `('sms', 'email')` -> never touched; those rows are
    already `'delivered'` the moment `app.notify.engine` writes them (the
    paired `OutboxMessage` row IS the delivery).

`send_web_push` talks to a real push service via `pywebpush`, which is a
*synchronous* (`requests`-based) library — every call is wrapped in
`asyncio.to_thread` so it never blocks the event loop the scheduler and
every WebSocket connection share.

No VAPID keys configured (`settings.vapid_private_key`/`vapid_public_key`
empty, the default): push is disabled but must not break the demo. Rows
stay `'pending'` and a single log line is emitted per attempted send; they
will actually deliver once real keys are set (no backlog is lost). This is
verified as the `PushResult.NO_KEYS` branch below.
"""

from __future__ import annotations

import asyncio
import enum
import json
import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from pywebpush import WebPushException, webpush
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.alert import Alert, AlertSeverity
from app.models.fleet import Branch, Equipment
from app.models.notification import NotificationDelivery
from app.models.user import User
from app.notify import bus

logger = logging.getLogger(__name__)

_PENDING_CHANNELS = ("in_app", "push")


class PushResult(enum.Enum):
    """Outcome of one `send_web_push` attempt — deliberately richer than a
    bool so callers can tell "not configured, leave pending" apart from
    "really failed, mark the row failed" apart from "subscription is dead,
    prune it"."""

    SENT = "sent"
    NO_KEYS = "no_keys"  # VAPID not configured -> no-op, row stays pending
    NO_SUBSCRIPTION = "no_subscription"  # user never subscribed -> mark failed
    GONE = "gone"  # 404/410 from the push service -> prune subscription + fail
    FAILED = "failed"  # any other error -> mark failed, log


@dataclass
class DispatchOutcome:
    """Counts from one `dispatch_pending` or `push_warning_batch` call."""

    in_app_delivered: int = 0
    push_sent: int = 0
    push_failed: int = 0
    push_left_pending: int = 0  # warning push rows (dispatch_pending) / no-keys no-ops


def _alert_event(alert: Alert, branch_name: str) -> dict:
    """The `{"type": "alert", ...}` WS frame (see `app.api.notify_ws` module
    docstring for the exact contract Task 8 consumes)."""
    return {
        "type": "alert",
        "alert": {
            "id": alert.id,
            "branch_id": alert.branch_id,
            "branch_name": branch_name,
            "title": alert.title,
            "severity": alert.severity.value,
            "status": alert.status.value,
            "opened_at": alert.opened_at.isoformat(),
            "repeat_count": alert.repeat_count,
        },
    }


async def send_web_push(user: User, payload: dict) -> PushResult:
    """Send one Web Push message to `user`'s stored subscription.

    Never raises — every failure mode is reported via `PushResult` so the
    caller decides what to do to its `NotificationDelivery` row(s) (this
    function does not touch the database at all).
    """
    if not settings.vapid_private_key or not settings.vapid_public_key:
        logger.info(
            "web push disabled (no VAPID keys configured); leaving delivery pending "
            "for user_id=%s",
            user.id,
        )
        return PushResult.NO_KEYS
    if not user.push_subscription:
        logger.warning("push attempted for user_id=%s with no stored subscription", user.id)
        return PushResult.NO_SUBSCRIPTION

    try:
        await asyncio.to_thread(
            webpush,
            subscription_info=user.push_subscription,
            data=json.dumps(payload, ensure_ascii=False),
            vapid_private_key=settings.vapid_private_key,
            vapid_claims={"sub": f"mailto:{settings.vapid_claims_email or 'noreply@example.com'}"},
        )
        return PushResult.SENT
    except WebPushException as exc:
        status_code = getattr(exc.response, "status_code", None)
        if status_code in (404, 410):
            logger.info(
                "push subscription gone for user_id=%s (status=%s); pruning",
                user.id,
                status_code,
            )
            return PushResult.GONE
        logger.warning("push failed for user_id=%s: %s", user.id, exc)
        return PushResult.FAILED
    except Exception:
        logger.exception("push failed unexpectedly for user_id=%s", user.id)
        return PushResult.FAILED


def _critical_push_payload(alert: Alert, branch: Branch, equipment: Equipment) -> dict:
    return {
        "title": alert.title,
        "body": f"{branch.name} — {equipment.label}",
        "severity": alert.severity.value,
        "alert_id": alert.id,
        "branch_id": alert.branch_id,
    }


async def _apply_push_result(
    db: AsyncSession,
    *,
    result: PushResult,
    user: User,
    deliveries: list[NotificationDelivery],
    now: datetime,
    outcome: DispatchOutcome,
) -> None:
    """Shared status-transition logic for one push send covering 1+ rows
    (a single critical row, or a whole batch of warning rows for one user)."""
    if result == PushResult.SENT:
        for d in deliveries:
            d.status = "delivered"
            d.delivered_at = now
        outcome.push_sent += len(deliveries)
    elif result == PushResult.NO_KEYS:
        outcome.push_left_pending += len(deliveries)
        # rows stay 'pending' untouched — they'll deliver once keys arrive.
    else:  # NO_SUBSCRIPTION | GONE | FAILED
        if result == PushResult.GONE:
            user.push_subscription = None
        for d in deliveries:
            d.status = "failed"
        outcome.push_failed += len(deliveries)


def _vapid_configured() -> bool:
    return bool(settings.vapid_private_key and settings.vapid_public_key)


async def dispatch_pending(db: AsyncSession, *, now: datetime) -> DispatchOutcome:
    """Consume every `status='pending'` `in_app`/`push` row (Task 6's queue).

    in_app -> publish + mark delivered unconditionally (see module
    docstring). push -> sent immediately iff the alert is critical;
    warning push rows are left `'pending'` for `push_warning_batch`.
    Call this after `app.notify.engine.notify_new_alerts` (new rows) and
    also after `release_quiet_hours`/`escalate_overdue` (both can flip or
    create new `'pending'` rows) — see `app.main` wiring.

    Push hardening (Plan 6 Task 5): `in_app` rows still need this query
    regardless of VAPID configuration (they don't touch push at all), so the
    combined SELECT can't be skipped outright — but when VAPID isn't
    configured, every critical `push` row is left `'pending'` WITHOUT ever
    calling `send_web_push` (which would otherwise log once per row, one
    line per pending critical push, forever until keys are set). `now`
    without keys is checked once per call instead, and only a single
    aggregate log line is emitted (only if there was anything to skip).
    """
    outcome = DispatchOutcome()
    vapid_configured = _vapid_configured()
    stmt = (
        select(NotificationDelivery, Alert, Branch, Equipment)
        .join(Alert, NotificationDelivery.alert_id == Alert.id)
        .join(Branch, Alert.branch_id == Branch.id)
        .join(Equipment, Alert.equipment_id == Equipment.id)
        .where(
            NotificationDelivery.status == "pending",
            NotificationDelivery.channel.in_(_PENDING_CHANNELS),
        )
    )
    rows = (await db.execute(stmt)).all()

    skipped_no_vapid = 0
    for delivery, alert, branch, equipment in rows:
        if delivery.channel == "in_app":
            await bus.publish(delivery.user_id, _alert_event(alert, branch.name))
            delivery.status = "delivered"
            delivery.delivered_at = now
            outcome.in_app_delivered += 1
            continue

        # channel == 'push'
        if alert.severity != AlertSeverity.CRITICAL:
            outcome.push_left_pending += 1
            continue  # warning push -> hourly batch job only

        if not vapid_configured:
            outcome.push_left_pending += 1
            skipped_no_vapid += 1
            continue  # left 'pending' untouched; no per-row send/log

        user = await db.get(User, delivery.user_id)
        assert user is not None  # FK guarantees this; narrows the type for mypy
        result = await send_web_push(user, _critical_push_payload(alert, branch, equipment))
        await _apply_push_result(
            db, result=result, user=user, deliveries=[delivery], now=now, outcome=outcome
        )

    if skipped_no_vapid:
        logger.info(
            "web push disabled (no VAPID keys configured); left %d critical push row(s) pending",
            skipped_no_vapid,
        )

    await db.commit()
    return outcome


def _warning_batch_payload(alert_ids: list[int]) -> dict:
    n = len(alert_ids)
    return {
        "title": f"יש לך {n} התראות חדשות",
        "body": "לחצו לצפייה במסך ההתראות",
        "severity": "warning",
        "count": n,
        "alert_ids": alert_ids,
    }


async def push_warning_batch(db: AsyncSession, *, now: datetime) -> DispatchOutcome:
    """Group every pending `push` row of a `warning` alert per user and send
    one summary push each ("יש לך N התראות חדשות"). Own hourly cadence
    (`settings.push_warning_batch_minutes`, see `app.main` wiring) —
    deliberately independent of `dispatch_pending`'s per-tick cadence.

    Push hardening (Plan 6 Task 5): this job is push-only (unlike
    `dispatch_pending`, nothing else shares its query), so when VAPID isn't
    configured it short-circuits BEFORE running the SELECT at all — a single
    log line, zero DB round trip, zero per-row `send_web_push` calls. The
    rows it would have scanned are already `status='pending'` (the default)
    and stay exactly that; nothing is lost, the next run with keys configured
    picks them up normally.
    """
    if not _vapid_configured():
        logger.info(
            "web push disabled (no VAPID keys configured); skipping warning push batch scan"
        )
        return DispatchOutcome()

    outcome = DispatchOutcome()
    stmt = (
        select(NotificationDelivery, Alert)
        .join(Alert, NotificationDelivery.alert_id == Alert.id)
        .where(
            NotificationDelivery.status == "pending",
            NotificationDelivery.channel == "push",
            Alert.severity == AlertSeverity.WARNING,
        )
    )
    rows = (await db.execute(stmt)).all()

    by_user: dict[int, list[NotificationDelivery]] = defaultdict(list)
    for delivery, _alert in rows:
        by_user[delivery.user_id].append(delivery)

    for user_id, deliveries in by_user.items():
        user = await db.get(User, user_id)
        assert user is not None
        payload = _warning_batch_payload([d.alert_id for d in deliveries])
        result = await send_web_push(user, payload)
        await _apply_push_result(
            db, result=result, user=user, deliveries=deliveries, now=now, outcome=outcome
        )

    await db.commit()
    return outcome
