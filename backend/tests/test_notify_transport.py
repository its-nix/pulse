"""Delivery transport tests (Plan 5 Task 7): bus pub-sub + `dispatch_pending`
+ `push_warning_batch` + `send_web_push` failure handling.
"""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pywebpush import WebPushException
from sqlalchemy import select

from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, Equipment, Region
from app.models.notification import NotificationDelivery
from app.models.user import Role, User
from app.notify import bus
from app.notify.transport import (
    DispatchOutcome,
    PushResult,
    dispatch_pending,
    push_warning_batch,
    send_web_push,
)

BASE_NOW = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)

SUBSCRIPTION = {
    "endpoint": "https://push.example.com/abc",
    "keys": {"p256dh": "p256dh-value", "auth": "auth-value"},
}


# --- fixtures / helpers ------------------------------------------------------


async def make_branch(db, region: Region = Region.CENTER) -> Branch:
    branch = Branch(name=f"branch-{uuid4()}", region=region, size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.flush()
    return branch


async def make_equipment(db, branch: Branch) -> Equipment:
    from app.models.fleet import BuildingSystem

    eq = Equipment(
        branch_id=branch.id, system=BuildingSystem.ELECTRICAL, kind="panel", label="לוח 1",
        baseline={},
    )
    db.add(eq)
    await db.flush()
    return eq


async def make_alert(
    db, branch: Branch, equipment: Equipment, *, severity: AlertSeverity = AlertSeverity.CRITICAL
) -> Alert:
    from app.models.fleet import MonitoringPoint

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
        opened_at=BASE_NOW,
    )
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id,
        branch_id=branch.id,
        equipment_id=equipment.id,
        severity=severity,
        status=AlertStatus.OPEN,
        title="עליית רעידות במדחס — חריגה מסף",
        narration_source="template",
        repeat_count=1,
        opened_at=BASE_NOW,
        last_seen_at=BASE_NOW,
    )
    db.add(alert)
    await db.flush()
    return alert


_counter = 0


async def make_user(db, role: Role = Role.NATIONAL_MANAGER, region: str | None = None) -> User:
    global _counter
    _counter += 1
    user = User(
        username=f"u{_counter}-{uuid4().hex[:6]}",
        password_hash="x",
        totp_secret="x",
        role=role,
        region=region,
        display_name="בדיקה",
    )
    db.add(user)
    await db.flush()
    return user


async def make_delivery(
    db, alert: Alert, user: User, *, channel: str, status: str = "pending", kind: str = "initial"
) -> NotificationDelivery:
    delivery = NotificationDelivery(
        alert_id=alert.id, user_id=user.id, channel=channel, kind=kind, status=status,
        created_at=BASE_NOW,
    )
    db.add(delivery)
    await db.flush()
    return delivery


# --- bus pub-sub ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_bus_publish_reaches_all_subscribers_of_that_user():
    q1 = bus.subscribe(1)
    q2 = bus.subscribe(1)
    other = bus.subscribe(2)
    try:
        await bus.publish(1, {"type": "alert", "alert": {"id": 1}})
        assert q1.get_nowait() == {"type": "alert", "alert": {"id": 1}}
        assert q2.get_nowait() == {"type": "alert", "alert": {"id": 1}}
        assert other.empty()
    finally:
        bus.unsubscribe(1, q1)
        bus.unsubscribe(1, q2)
        bus.unsubscribe(2, other)


@pytest.mark.asyncio
async def test_bus_unsubscribe_stops_delivery_and_is_idempotent():
    queue = bus.subscribe(3)
    bus.unsubscribe(3, queue)
    bus.unsubscribe(3, queue)  # idempotent: no raise on double-unsubscribe
    await bus.publish(3, {"type": "alert"})
    assert queue.empty()


@pytest.mark.asyncio
async def test_bus_bounded_queue_drops_on_full(monkeypatch):
    monkeypatch.setattr(bus, "QUEUE_MAXSIZE", 2)
    queue = bus.subscribe(4)
    try:
        await bus.publish(4, {"n": 1})
        await bus.publish(4, {"n": 2})
        await bus.publish(4, {"n": 3})  # queue full -> dropped, no exception raised
        assert queue.qsize() == 2
        assert queue.get_nowait() == {"n": 1}
        assert queue.get_nowait() == {"n": 2}
        assert queue.empty()
    finally:
        bus.unsubscribe(4, queue)


# --- dispatch_pending: in_app --------------------------------------------------


@pytest.mark.asyncio
async def test_dispatch_pending_in_app_publishes_and_marks_delivered(db):
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch)
    user = await make_user(db)
    await db.commit()
    alert = await make_alert(db, branch, equipment, severity=AlertSeverity.INFO)
    delivery = await make_delivery(db, alert, user, channel="in_app")
    await db.commit()

    queue = bus.subscribe(user.id)
    try:
        outcome = await dispatch_pending(db, now=BASE_NOW)
        assert outcome.in_app_delivered == 1

        event = queue.get_nowait()
        assert event == {
            "type": "alert",
            "alert": {
                "id": alert.id,
                "branch_id": branch.id,
                "branch_name": branch.name,
                "title": alert.title,
                "severity": "info",
                "status": "open",
                "opened_at": alert.opened_at.isoformat(),
                "repeat_count": 1,
            },
        }
    finally:
        bus.unsubscribe(user.id, queue)

    await db.refresh(delivery)
    assert delivery.status == "delivered"
    assert delivery.delivered_at is not None


@pytest.mark.asyncio
async def test_dispatch_pending_in_app_delivers_even_with_no_subscriber(db):
    """DECISION (binding, Task 7 brief): in_app rows are marked delivered when
    PUBLISHED to the bus, not when actually received — best-effort live
    plumbing, alerts screen is the durable surface."""
    branch = await make_branch(db)
    equipment = await make_equipment(db, branch)
    user = await make_user(db)
    await db.commit()
    alert = await make_alert(db, branch, equipment, severity=AlertSeverity.INFO)
    delivery = await make_delivery(db, alert, user, channel="in_app")
    await db.commit()

    # no bus.subscribe() call at all -> nobody connected
    outcome = await dispatch_pending(db, now=BASE_NOW)
    assert outcome.in_app_delivered == 1

    await db.refresh(delivery)
    assert delivery.status == "delivered"


# --- dispatch_pending: push (critical immediate / warning stays pending) -------


@pytest.mark.asyncio
async def test_dispatch_pending_critical_push_sent_immediately(db, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "vapid_private_key", "priv")
    monkeypatch.setattr(settings, "vapid_public_key", "pub")

    sent_calls = []

    def fake_webpush(**kwargs):
        sent_calls.append(kwargs)
        return None

    monkeypatch.setattr("app.notify.transport.webpush", fake_webpush)

    branch = await make_branch(db)
    equipment = await make_equipment(db, branch)
    user = await make_user(db)
    user.push_subscription = SUBSCRIPTION
    await db.commit()
    alert = await make_alert(db, branch, equipment, severity=AlertSeverity.CRITICAL)
    delivery = await make_delivery(db, alert, user, channel="push")
    await db.commit()

    outcome = await dispatch_pending(db, now=BASE_NOW)
    assert outcome.push_sent == 1
    assert len(sent_calls) == 1
    assert sent_calls[0]["subscription_info"] == SUBSCRIPTION

    await db.refresh(delivery)
    assert delivery.status == "delivered"
    assert delivery.delivered_at is not None


@pytest.mark.asyncio
async def test_dispatch_pending_warning_push_stays_pending(db, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "vapid_private_key", "priv")
    monkeypatch.setattr(settings, "vapid_public_key", "pub")
    monkeypatch.setattr(
        "app.notify.transport.webpush", lambda **kwargs: pytest.fail("must not be called")
    )

    branch = await make_branch(db)
    equipment = await make_equipment(db, branch)
    user = await make_user(db)
    user.push_subscription = SUBSCRIPTION
    await db.commit()
    alert = await make_alert(db, branch, equipment, severity=AlertSeverity.WARNING)
    delivery = await make_delivery(db, alert, user, channel="push")
    await db.commit()

    outcome = await dispatch_pending(db, now=BASE_NOW)
    assert outcome.push_sent == 0
    assert outcome.push_left_pending == 1

    await db.refresh(delivery)
    assert delivery.status == "pending"


# --- push_warning_batch --------------------------------------------------------


@pytest.mark.asyncio
async def test_push_warning_batch_groups_two_alerts_into_one_push(db, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "vapid_private_key", "priv")
    monkeypatch.setattr(settings, "vapid_public_key", "pub")

    sent_calls = []
    monkeypatch.setattr(
        "app.notify.transport.webpush", lambda **kwargs: sent_calls.append(kwargs)
    )

    branch = await make_branch(db)
    equipment = await make_equipment(db, branch)
    user = await make_user(db)
    user.push_subscription = SUBSCRIPTION
    await db.commit()
    alert1 = await make_alert(db, branch, equipment, severity=AlertSeverity.WARNING)
    alert2 = await make_alert(db, branch, equipment, severity=AlertSeverity.WARNING)
    d1 = await make_delivery(db, alert1, user, channel="push")
    d2 = await make_delivery(db, alert2, user, channel="push")
    await db.commit()

    outcome = await push_warning_batch(db, now=BASE_NOW)
    assert outcome.push_sent == 2  # both rows counted as delivered
    assert len(sent_calls) == 1  # but exactly one push call

    payload = sent_calls[0]["data"]
    assert "2" in payload  # "יש לך 2 התראות חדשות"

    await db.refresh(d1)
    await db.refresh(d2)
    assert d1.status == "delivered"
    assert d2.status == "delivered"


# --- send_web_push failure handling ---------------------------------------------


@pytest.mark.asyncio
async def test_prune_on_410_gone(db, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "vapid_private_key", "priv")
    monkeypatch.setattr(settings, "vapid_public_key", "pub")

    class _FakeResponse:
        status_code = 410

    def fake_webpush(**kwargs):
        raise WebPushException("Push failed: 410 Gone", response=_FakeResponse())

    monkeypatch.setattr("app.notify.transport.webpush", fake_webpush)

    branch = await make_branch(db)
    equipment = await make_equipment(db, branch)
    user = await make_user(db)
    user.push_subscription = SUBSCRIPTION
    await db.commit()
    alert = await make_alert(db, branch, equipment, severity=AlertSeverity.CRITICAL)
    delivery = await make_delivery(db, alert, user, channel="push")
    await db.commit()

    outcome = await dispatch_pending(db, now=BASE_NOW)
    assert outcome.push_failed == 1

    await db.refresh(delivery)
    assert delivery.status == "failed"

    refreshed_user = (
        await db.execute(select(User).where(User.id == user.id))
    ).scalar_one()
    assert refreshed_user.push_subscription is None


@pytest.mark.asyncio
async def test_other_push_error_marks_failed_without_pruning(db, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "vapid_private_key", "priv")
    monkeypatch.setattr(settings, "vapid_public_key", "pub")

    class _FakeResponse:
        status_code = 500

    def fake_webpush(**kwargs):
        raise WebPushException("Push failed: 500", response=_FakeResponse())

    monkeypatch.setattr("app.notify.transport.webpush", fake_webpush)

    branch = await make_branch(db)
    equipment = await make_equipment(db, branch)
    user = await make_user(db)
    user.push_subscription = SUBSCRIPTION
    await db.commit()
    alert = await make_alert(db, branch, equipment, severity=AlertSeverity.CRITICAL)
    delivery = await make_delivery(db, alert, user, channel="push")
    await db.commit()

    outcome = await dispatch_pending(db, now=BASE_NOW)
    assert outcome.push_failed == 1

    await db.refresh(delivery)
    assert delivery.status == "failed"

    refreshed_user = (
        await db.execute(select(User).where(User.id == user.id))
    ).scalar_one()
    assert refreshed_user.push_subscription == SUBSCRIPTION  # NOT pruned


@pytest.mark.asyncio
async def test_no_vapid_keys_is_noop_leaves_pending(db, monkeypatch):
    monkeypatch.setattr(
        "app.notify.transport.webpush", lambda **kwargs: pytest.fail("must not be called")
    )

    branch = await make_branch(db)
    equipment = await make_equipment(db, branch)
    user = await make_user(db)
    user.push_subscription = SUBSCRIPTION
    await db.commit()
    alert = await make_alert(db, branch, equipment, severity=AlertSeverity.CRITICAL)
    delivery = await make_delivery(db, alert, user, channel="push")
    await db.commit()

    outcome = await dispatch_pending(db, now=BASE_NOW)
    assert outcome.push_sent == 0
    assert outcome.push_failed == 0

    await db.refresh(delivery)
    assert delivery.status == "pending"  # left untouched; not counted as failed


# --- push hardening: no-VAPID short-circuit (Plan 6 Task 5) --------------------


@pytest.mark.asyncio
async def test_dispatch_pending_no_vapid_logs_once_not_per_row(db, monkeypatch):
    """Multiple pending critical push rows with no VAPID keys configured must
    produce exactly one aggregate log call, not one per row (the old
    `send_web_push`-per-row path logged N times for N rows). Asserted by
    monkeypatching the module logger's `.info` directly (not `caplog`): this
    suite's session-scoped `db_url` fixture runs Alembic, whose `env.py`
    calls `logging.config.fileConfig` — that disables every logger that
    already existed at that point (default `disable_existing_loggers=True`),
    which silently swallows `caplog`-based assertions on this module's
    logger for the rest of the session.
    """
    log_calls = []
    monkeypatch.setattr("app.notify.transport.logger.info", lambda *a, **k: log_calls.append(a))

    branch = await make_branch(db)
    equipment = await make_equipment(db, branch)
    user1 = await make_user(db)
    user2 = await make_user(db)
    user1.push_subscription = SUBSCRIPTION
    user2.push_subscription = SUBSCRIPTION
    await db.commit()
    alert1 = await make_alert(db, branch, equipment, severity=AlertSeverity.CRITICAL)
    alert2 = await make_alert(db, branch, equipment, severity=AlertSeverity.CRITICAL)
    await make_delivery(db, alert1, user1, channel="push")
    await make_delivery(db, alert2, user2, channel="push")
    await db.commit()

    outcome = await dispatch_pending(db, now=BASE_NOW)

    assert outcome.push_sent == 0
    assert outcome.push_left_pending == 2
    no_vapid_calls = [c for c in log_calls if "no VAPID keys" in c[0]]
    assert len(no_vapid_calls) == 1


@pytest.mark.asyncio
async def test_push_warning_batch_short_circuits_before_querying_when_no_vapid(db, monkeypatch):
    """`push_warning_batch` must not even run its SELECT (let alone call
    `send_web_push`) when VAPID isn't configured — verified by making the
    query itself explode if it's ever executed."""
    from sqlalchemy.ext.asyncio import AsyncSession as _AsyncSession

    branch = await make_branch(db)
    equipment = await make_equipment(db, branch)
    user = await make_user(db)
    user.push_subscription = SUBSCRIPTION
    await db.commit()
    alert = await make_alert(db, branch, equipment, severity=AlertSeverity.WARNING)
    delivery = await make_delivery(db, alert, user, channel="push")
    await db.commit()

    original_execute = _AsyncSession.execute

    async def _guarded_execute(self, *args, **kwargs):
        pytest.fail("push_warning_batch must not query when VAPID is unconfigured")

    monkeypatch.setattr(_AsyncSession, "execute", _guarded_execute)
    try:
        outcome = await push_warning_batch(db, now=BASE_NOW)
    finally:
        monkeypatch.setattr(_AsyncSession, "execute", original_execute)

    assert outcome.push_sent == 0
    assert outcome.push_left_pending == 0

    await db.refresh(delivery)
    assert delivery.status == "pending"  # untouched


@pytest.mark.asyncio
async def test_push_warning_batch_logs_one_line_when_no_vapid(db, monkeypatch):
    log_calls = []
    monkeypatch.setattr("app.notify.transport.logger.info", lambda *a, **k: log_calls.append(a))

    outcome = await push_warning_batch(db, now=BASE_NOW)

    assert outcome == DispatchOutcome()
    no_vapid_calls = [c for c in log_calls if "no VAPID keys" in c[0]]
    assert len(no_vapid_calls) == 1


@pytest.mark.asyncio
async def test_send_web_push_no_subscription_returns_failed_result(db, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "vapid_private_key", "priv")
    monkeypatch.setattr(settings, "vapid_public_key", "pub")

    user = await make_user(db)
    user.push_subscription = None
    await db.commit()

    result = await send_web_push(user, {"title": "x"})
    assert result == PushResult.NO_SUBSCRIPTION


def test_dispatch_outcome_defaults():
    outcome = DispatchOutcome()
    assert (
        outcome.in_app_delivered == 0
        and outcome.push_sent == 0
        and outcome.push_failed == 0
        and outcome.push_left_pending == 0
    )
