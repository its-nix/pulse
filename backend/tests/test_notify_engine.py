"""Notification engine tests (Plan 5 Task 6): routing matrix, quiet hours,
mute, escalation, dedup/idempotency, revival re-notify.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.audit import AuditLog
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.notification import MuteRule, NotificationDelivery, OutboxMessage
from app.models.user import Role, User
from app.notify.engine import escalate_overdue, notify_new_alerts, release_quiet_hours

IL_TZ = ZoneInfo("Asia/Jerusalem")
BASE_NOW = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)


# --- fixtures / helpers ------------------------------------------------------


async def make_branch(db, region: Region = Region.CENTER) -> Branch:
    branch = Branch(
        name=f"branch-{uuid4()}", region=region, size=BranchSize.SMALL, address="x"
    )
    db.add(branch)
    await db.flush()
    return branch


async def make_equipment(
    db, branch: Branch, system: BuildingSystem = BuildingSystem.ELECTRICAL
) -> Equipment:
    eq = Equipment(branch_id=branch.id, system=system, kind="panel", label="לוח 1", baseline={})
    db.add(eq)
    await db.flush()
    return eq


async def make_alert(
    db,
    branch: Branch,
    equipment: Equipment,
    *,
    severity: AlertSeverity = AlertSeverity.CRITICAL,
    status: AlertStatus = AlertStatus.OPEN,
    opened_at: datetime = BASE_NOW,
    last_seen_at: datetime | None = None,
    acknowledged_at: datetime | None = None,
    closed_at: datetime | None = None,
) -> Alert:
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
        opened_at=opened_at,
    )
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id,
        branch_id=branch.id,
        equipment_id=equipment.id,
        severity=severity,
        status=status,
        title="עליית רעידות במדחס — חריגה מסף",
        narration_source="template",
        repeat_count=1,
        opened_at=opened_at,
        last_seen_at=last_seen_at or opened_at,
        acknowledged_at=acknowledged_at,
        closed_at=closed_at,
    )
    db.add(alert)
    await db.flush()
    return alert


_counter = 0


async def make_user(db, role: Role, region: str | None = None) -> User:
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


async def deliveries_for(db, alert_id: int) -> list[NotificationDelivery]:
    stmt = select(NotificationDelivery).where(NotificationDelivery.alert_id == alert_id)
    return list((await db.execute(stmt)).scalars().all())


async def outbox_for(db, alert_id: int) -> list[OutboxMessage]:
    stmt = select(OutboxMessage).where(OutboxMessage.alert_id == alert_id)
    return list((await db.execute(stmt)).scalars().all())


# --- routing matrix -----------------------------------------------------------


@pytest.mark.asyncio
async def test_critical_routing_matrix(db):
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    national = await make_user(db, Role.NATIONAL_MANAGER, None)
    regional = await make_user(db, Role.REGIONAL_MANAGER, "מרכז")
    tech = await make_user(db, Role.TECHNICIAN, "מרכז")
    # out-of-region noise: must NOT receive anything
    await make_user(db, Role.REGIONAL_MANAGER, "צפון")
    await make_user(db, Role.TECHNICIAN, "צפון")
    await db.commit()

    alert = await make_alert(db, branch, equipment, severity=AlertSeverity.CRITICAL)
    await db.commit()

    outcome = await notify_new_alerts(db, now=BASE_NOW)
    assert outcome.alerts_notified == 1

    rows = await deliveries_for(db, alert.id)
    recipient_ids = {r.user_id for r in rows}
    assert recipient_ids == {national.id, regional.id, tech.id}

    by_user_channels = {}
    for r in rows:
        by_user_channels.setdefault(r.user_id, set()).add(r.channel)
    for uid in recipient_ids:
        assert by_user_channels[uid] == {"in_app", "push", "sms", "email"}

    assert len(rows) == 3 * 4
    assert all(r.kind == "initial" for r in rows)
    for r in rows:
        if r.channel in ("sms", "email"):
            assert r.status == "delivered"
            assert r.delivered_at is not None
        else:
            assert r.status == "pending"
            assert r.delivered_at is None

    outbox = await outbox_for(db, alert.id)
    assert len(outbox) == 3 * 2  # sms + email per recipient
    email_msgs = [m for m in outbox if m.channel == "email"]
    assert all(m.subject for m in email_msgs)
    sms_msgs = [m for m in outbox if m.channel == "sms"]
    assert all(m.subject is None for m in sms_msgs)
    assert all("לוח 1" in m.body for m in outbox)
    # Plan 5 final review M6 / Plan 6 mandate 10: the rendered body must
    # carry the Hebrew severity word, not the raw English enum value.
    assert all("חומרה: קריטי" in m.body for m in outbox)


@pytest.mark.asyncio
async def test_warning_routing_matrix(db):
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    national = await make_user(db, Role.NATIONAL_MANAGER, None)
    regional = await make_user(db, Role.REGIONAL_MANAGER, "מרכז")
    await make_user(db, Role.TECHNICIAN, "מרכז")
    await db.commit()

    alert = await make_alert(db, branch, equipment, severity=AlertSeverity.WARNING)
    await db.commit()

    await notify_new_alerts(db, now=BASE_NOW)

    rows = await deliveries_for(db, alert.id)
    recipient_ids = {r.user_id for r in rows}
    assert recipient_ids == {regional.id}
    assert national.id not in recipient_ids
    channels = {r.channel for r in rows}
    assert channels == {"in_app", "push", "email"}
    assert len(rows) == 3

    outbox = await outbox_for(db, alert.id)
    assert len(outbox) == 1
    assert outbox[0].channel == "email"


@pytest.mark.asyncio
async def test_info_routing_matrix(db):
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    national = await make_user(db, Role.NATIONAL_MANAGER, None)
    regional = await make_user(db, Role.REGIONAL_MANAGER, "מרכז")
    await db.commit()

    alert = await make_alert(db, branch, equipment, severity=AlertSeverity.INFO)
    await db.commit()

    await notify_new_alerts(db, now=BASE_NOW)

    rows = await deliveries_for(db, alert.id)
    recipient_ids = {r.user_id for r in rows}
    assert recipient_ids == {national.id, regional.id}
    channels = {r.channel for r in rows}
    assert channels == {"in_app"}
    assert all(r.status == "pending" for r in rows)
    assert (await outbox_for(db, alert.id)) == []


# --- quiet hours ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_quiet_hours_suppresses_warning(db):
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    await make_user(db, Role.REGIONAL_MANAGER, "מרכז")
    await db.commit()

    quiet_now = datetime(2026, 7, 8, 23, 0, tzinfo=IL_TZ)
    alert = await make_alert(
        db, branch, equipment, severity=AlertSeverity.WARNING, opened_at=quiet_now
    )
    await db.commit()

    await notify_new_alerts(db, now=quiet_now)

    rows = await deliveries_for(db, alert.id)
    assert len(rows) == 3
    assert all(r.status == "queued_quiet_hours" for r in rows)
    assert (await outbox_for(db, alert.id)) == []


@pytest.mark.asyncio
async def test_quiet_hours_critical_always_delivered(db):
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    await make_user(db, Role.NATIONAL_MANAGER, None)
    await make_user(db, Role.REGIONAL_MANAGER, "מרכז")
    await make_user(db, Role.TECHNICIAN, "מרכז")
    await db.commit()

    quiet_now = datetime(2026, 7, 8, 23, 0, tzinfo=IL_TZ)
    alert = await make_alert(
        db, branch, equipment, severity=AlertSeverity.CRITICAL, opened_at=quiet_now
    )
    await db.commit()

    await notify_new_alerts(db, now=quiet_now)

    rows = await deliveries_for(db, alert.id)
    assert len(rows) == 3 * 4
    statuses = {r.status for r in rows}
    assert "queued_quiet_hours" not in statuses
    assert statuses == {"pending", "delivered"}


@pytest.mark.asyncio
async def test_release_job_flips_queued_outside_quiet_hours(db):
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    await make_user(db, Role.REGIONAL_MANAGER, "מרכז")
    await db.commit()

    quiet_now = datetime(2026, 7, 8, 23, 0, tzinfo=IL_TZ)
    alert = await make_alert(
        db, branch, equipment, severity=AlertSeverity.WARNING, opened_at=quiet_now
    )
    await db.commit()
    await notify_new_alerts(db, now=quiet_now)

    # still inside quiet hours -> no-op
    still_quiet = datetime(2026, 7, 9, 5, 0, tzinfo=IL_TZ)
    released = await release_quiet_hours(db, now=still_quiet)
    assert released == 0
    rows = await deliveries_for(db, alert.id)
    assert all(r.status == "queued_quiet_hours" for r in rows)

    outside_quiet = datetime(2026, 7, 9, 7, 0, tzinfo=IL_TZ)
    released = await release_quiet_hours(db, now=outside_quiet)
    assert released == 3

    rows = await deliveries_for(db, alert.id)
    by_channel = {r.channel: r for r in rows}
    assert by_channel["in_app"].status == "pending"
    assert by_channel["push"].status == "pending"
    assert by_channel["email"].status == "delivered"
    assert by_channel["email"].delivered_at is not None

    outbox = await outbox_for(db, alert.id)
    assert len(outbox) == 1
    assert outbox[0].channel == "email"


@pytest.mark.asyncio
async def test_release_marks_stale_when_alert_closed_overnight(db):
    """Plan 5 final review F2: a warning queued at 23:00 whose alert
    hysteresis-closes overnight must NOT deliver at the ~06:30 release —
    no OutboxMessage, no flip to 'pending', rows terminal-ed 'stale'.
    """
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    await make_user(db, Role.REGIONAL_MANAGER, "מרכז")
    await db.commit()

    quiet_now = datetime(2026, 7, 8, 23, 0, tzinfo=IL_TZ)
    alert = await make_alert(
        db, branch, equipment, severity=AlertSeverity.WARNING, opened_at=quiet_now
    )
    await db.commit()
    await notify_new_alerts(db, now=quiet_now)
    rows = await deliveries_for(db, alert.id)
    assert all(r.status == "queued_quiet_hours" for r in rows)

    # condition hysteresis-closes overnight
    alert.status = AlertStatus.CLOSED
    alert.closed_at = datetime(2026, 7, 9, 2, 0, tzinfo=IL_TZ)
    await db.commit()

    outside_quiet = datetime(2026, 7, 9, 7, 0, tzinfo=IL_TZ)
    released = await release_quiet_hours(db, now=outside_quiet)
    assert released == 0

    rows = await deliveries_for(db, alert.id)
    assert all(r.status == "stale" for r in rows)
    assert all(r.meta.get("reason") == "alert_closed_before_release" for r in rows)
    assert (await outbox_for(db, alert.id)) == []


# --- mute -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_muted_equipment_gets_no_real_deliveries(db):
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    creator = await make_user(db, Role.NATIONAL_MANAGER, None)
    await make_user(db, Role.REGIONAL_MANAGER, "מרכז")
    await make_user(db, Role.TECHNICIAN, "מרכז")
    db.add(
        MuteRule(
            equipment_id=equipment.id,
            created_by=creator.id,
            reason="תחזוקה מתוכננת",
            starts_at=BASE_NOW - timedelta(hours=1),
            ends_at=BASE_NOW + timedelta(days=1),
        )
    )
    await db.commit()

    alert = await make_alert(db, branch, equipment, severity=AlertSeverity.CRITICAL)
    await db.commit()

    await notify_new_alerts(db, now=BASE_NOW)

    rows = await deliveries_for(db, alert.id)
    assert len(rows) == 3 * 4
    assert all(r.status == "muted" for r in rows)
    assert (await outbox_for(db, alert.id)) == []


# --- escalation ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_escalation_fires_once_and_includes_national(db):
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    national = await make_user(db, Role.NATIONAL_MANAGER, None)
    regional = await make_user(db, Role.REGIONAL_MANAGER, "מרכז")
    await db.commit()

    opened_at = BASE_NOW - timedelta(hours=3)
    alert = await make_alert(
        db, branch, equipment, severity=AlertSeverity.CRITICAL,
        opened_at=opened_at, last_seen_at=opened_at,
    )
    await db.commit()
    await notify_new_alerts(db, now=opened_at)

    count = await escalate_overdue(db, now=BASE_NOW)
    assert count == 1

    rows = await deliveries_for(db, alert.id)
    escalation_rows = [r for r in rows if r.kind == "escalation"]
    assert {r.user_id for r in escalation_rows} == {national.id, regional.id}
    assert {r.channel for r in escalation_rows} == {"in_app", "push", "sms", "email"}

    audit_rows = (
        await db.execute(select(AuditLog).where(AuditLog.action == "alert_escalated"))
    ).scalars().all()
    assert len(audit_rows) == 1
    assert audit_rows[0].details["alert_id"] == alert.id

    # second run: already escalated -> no-op
    count_again = await escalate_overdue(db, now=BASE_NOW + timedelta(minutes=5))
    assert count_again == 0
    rows_after = await deliveries_for(db, alert.id)
    assert len(rows_after) == len(rows)


@pytest.mark.asyncio
async def test_escalation_reallowed_after_mute_expires(db):
    """A critical alert muted at the moment it first ages past 2h writes
    'muted' escalation rows (not real notifications). Once that mute
    expires while the alert is still open+unack, the guard must not have
    permanently latched on those 'muted' rows: a subsequent run must fire a
    *real* escalation. A third run after that must be a no-op again (the
    guard now holds on the real, non-muted rows). See task-6-review.md
    Important #2.
    """
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    creator = await make_user(db, Role.NATIONAL_MANAGER, None)
    regional = await make_user(db, Role.REGIONAL_MANAGER, "מרכז")
    await db.commit()

    opened_at = BASE_NOW - timedelta(hours=3)
    alert = await make_alert(
        db, branch, equipment, severity=AlertSeverity.CRITICAL,
        opened_at=opened_at, last_seen_at=opened_at,
    )
    mute = MuteRule(
        equipment_id=equipment.id,
        created_by=creator.id,
        reason="תחזוקה מתוכננת",
        starts_at=opened_at,
        ends_at=BASE_NOW + timedelta(hours=1),
    )
    db.add(mute)
    await db.commit()

    # first run: alert is muted -> escalation rows are all 'muted', not real
    count = await escalate_overdue(db, now=BASE_NOW)
    assert count == 1
    rows = await deliveries_for(db, alert.id)
    escalation_rows = [r for r in rows if r.kind == "escalation"]
    assert len(escalation_rows) > 0
    assert all(r.status == "muted" for r in escalation_rows)
    assert (await outbox_for(db, alert.id)) == []

    # expire the mute; alert is still open + unack + critical + overdue
    mute.ends_at = BASE_NOW - timedelta(minutes=1)
    await db.commit()

    later = BASE_NOW + timedelta(minutes=10)
    count_after_expiry = await escalate_overdue(db, now=later)
    assert count_after_expiry == 1

    rows_after = await deliveries_for(db, alert.id)
    escalation_rows_after = [r for r in rows_after if r.kind == "escalation"]
    real_rows = [r for r in escalation_rows_after if r.status != "muted"]
    assert len(real_rows) > 0
    assert {r.user_id for r in real_rows} == {creator.id, regional.id}
    assert {r.channel for r in real_rows} == {"in_app", "push", "sms", "email"}
    for r in real_rows:
        if r.channel in ("sms", "email"):
            assert r.status == "delivered"
        else:
            assert r.status == "pending"

    outbox = await outbox_for(db, alert.id)
    assert len(outbox) > 0  # sms + email rendered for the real escalation

    audit_rows = (
        await db.execute(select(AuditLog).where(AuditLog.action == "alert_escalated"))
    ).scalars().all()
    assert len(audit_rows) == 2  # one per real escalate_overdue firing (muted + real)

    # third run: the guard now holds on the real ('delivered'/'pending') rows -> no-op
    count_third = await escalate_overdue(db, now=later + timedelta(minutes=5))
    assert count_third == 0
    rows_third = await deliveries_for(db, alert.id)
    assert len(rows_third) == len(rows_after)


@pytest.mark.asyncio
async def test_escalation_skips_acknowledged_and_recent(db):
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    await make_user(db, Role.NATIONAL_MANAGER, None)
    await db.commit()

    opened_at = BASE_NOW - timedelta(hours=3)
    acked = await make_alert(
        db, branch, equipment, severity=AlertSeverity.CRITICAL,
        opened_at=opened_at, acknowledged_at=opened_at + timedelta(minutes=1),
    )
    recent = await make_alert(
        db, branch, equipment, severity=AlertSeverity.CRITICAL,
        opened_at=BASE_NOW - timedelta(minutes=30),
    )
    await db.commit()

    count = await escalate_overdue(db, now=BASE_NOW)
    assert count == 0
    assert (await deliveries_for(db, acked.id)) == []
    assert (await deliveries_for(db, recent.id)) == []


@pytest.mark.asyncio
async def test_escalation_never_fires_for_acked_alert_even_after_dedup_bump(db):
    """Plan 5 final review mandate 3: `app.engine.alerts` dedup refresh never
    touches `acknowledged_at` (only `repeat_count`/`last_seen_at`), so a
    recurrence folding into an already-acked, long-open critical alert must
    never re-arm `escalate_overdue` — its guard keys on `acknowledged_at`
    only, independent of how far `last_seen_at` has since advanced.
    """
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    await make_user(db, Role.NATIONAL_MANAGER, None)
    await db.commit()

    opened_at = BASE_NOW - timedelta(hours=3)
    alert = await make_alert(
        db, branch, equipment, severity=AlertSeverity.CRITICAL,
        opened_at=opened_at, acknowledged_at=opened_at + timedelta(minutes=1),
    )
    await db.commit()

    # simulate a dedup recurrence bumping last_seen_at well past the
    # escalation cutoff, exactly as app.engine.alerts._materialize_new_alerts
    # does for a dedup target — acknowledged_at is left untouched by that path.
    alert.last_seen_at = BASE_NOW
    await db.commit()

    count = await escalate_overdue(db, now=BASE_NOW)
    assert count == 0
    assert (await deliveries_for(db, alert.id)) == []


# --- dedup / idempotency / revival --------------------------------------------


@pytest.mark.asyncio
async def test_dedup_refresh_creates_no_new_deliveries(db):
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    await make_user(db, Role.NATIONAL_MANAGER, None)
    await db.commit()

    alert = await make_alert(db, branch, equipment, severity=AlertSeverity.INFO)
    await db.commit()
    await notify_new_alerts(db, now=BASE_NOW)
    first_count = len(await deliveries_for(db, alert.id))
    assert first_count > 0

    # simulate a dedup refresh within the window: repeat_count bumped,
    # last_seen_at nudged forward a little (well under the 1h re-notify gap)
    alert.repeat_count += 1
    alert.last_seen_at = BASE_NOW + timedelta(minutes=10)
    await db.commit()

    await notify_new_alerts(db, now=BASE_NOW + timedelta(minutes=10))
    assert len(await deliveries_for(db, alert.id)) == first_count


@pytest.mark.asyncio
async def test_idempotent_double_run_same_now(db):
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    await make_user(db, Role.NATIONAL_MANAGER, None)
    await make_user(db, Role.REGIONAL_MANAGER, "מרכז")
    await db.commit()

    alert = await make_alert(db, branch, equipment, severity=AlertSeverity.WARNING)
    await db.commit()

    await notify_new_alerts(db, now=BASE_NOW)
    first_count = len(await deliveries_for(db, alert.id))

    await notify_new_alerts(db, now=BASE_NOW)
    assert len(await deliveries_for(db, alert.id)) == first_count


@pytest.mark.asyncio
async def test_revived_alert_renotifies(db):
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    await make_user(db, Role.NATIONAL_MANAGER, None)
    await db.commit()

    original_opened = BASE_NOW - timedelta(days=2)
    alert = await make_alert(
        db, branch, equipment, severity=AlertSeverity.INFO,
        opened_at=original_opened, last_seen_at=original_opened,
    )
    await db.commit()
    # an old delivery, as if it had been notified back when it first opened
    await notify_new_alerts(db, now=original_opened)
    old_rows = await deliveries_for(db, alert.id)
    assert len(old_rows) > 0

    # simulate auto-close, then revival exactly as
    # app.engine.alerts._revive_born_closed_sibling does: status -> open,
    # closed_at -> None, last_seen_at -> now; opened_at/repeat_count untouched.
    alert.status = AlertStatus.CLOSED
    alert.closed_at = original_opened + timedelta(hours=1)
    await db.commit()

    alert.status = AlertStatus.OPEN
    alert.closed_at = None
    alert.last_seen_at = BASE_NOW
    await db.commit()

    outcome = await notify_new_alerts(db, now=BASE_NOW)
    assert outcome.alerts_notified == 1

    rows = await deliveries_for(db, alert.id)
    assert len(rows) == 2 * len(old_rows)
    newest_created = max(r.created_at for r in rows)
    assert abs((newest_created - BASE_NOW).total_seconds()) < 1


# --- F1 regression: unrelated UPDATEs must not bump last_seen_at --------------
# (Plan 5 final review F1: `onupdate=func.now()` used to live on
# `Alert.last_seen_at`, so ANY update to the row — ack, narration — silently
# advanced it and could trip the `newest_delivery < last_seen_at - 1h`
# re-notify predicate below, re-dispatching the full matrix to an alert a
# human just acknowledged. The column no longer has `onupdate`; these tests
# pin that down against the actual re-notify predicate, not just the column.)


@pytest.mark.asyncio
async def test_ack_of_old_alert_does_not_renotify(db):
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    await make_user(db, Role.NATIONAL_MANAGER, None)
    await make_user(db, Role.REGIONAL_MANAGER, "מרכז")
    await db.commit()

    opened = BASE_NOW - timedelta(hours=2)
    alert = await make_alert(
        db, branch, equipment, severity=AlertSeverity.CRITICAL,
        opened_at=opened, last_seen_at=opened,
    )
    await db.commit()

    # initial delivery, ~2h before "now"
    await notify_new_alerts(db, now=opened)
    first_count = len(await deliveries_for(db, alert.id))
    assert first_count > 0
    stored_last_seen_at = alert.last_seen_at

    # simulate the ack endpoint: sets acknowledged_at, commits — must NOT
    # touch last_seen_at (no onupdate on the column any more).
    alert.acknowledged_at = BASE_NOW
    await db.commit()
    await db.refresh(alert)
    assert alert.last_seen_at == stored_last_seen_at

    # a full hour+ has passed since the only delivery, and the alert is
    # still "old" by the predicate's clock — if last_seen_at had silently
    # advanced to the ack time, this would re-dispatch the full matrix.
    outcome = await notify_new_alerts(db, now=BASE_NOW)
    assert outcome.alerts_notified == 0
    assert len(await deliveries_for(db, alert.id)) == first_count


@pytest.mark.asyncio
async def test_narration_update_of_old_alert_does_not_renotify(db):
    branch = await make_branch(db, Region.CENTER)
    equipment = await make_equipment(db, branch)
    await make_user(db, Role.NATIONAL_MANAGER, None)
    await make_user(db, Role.REGIONAL_MANAGER, "מרכז")
    await db.commit()

    opened = BASE_NOW - timedelta(hours=2)
    alert = await make_alert(
        db, branch, equipment, severity=AlertSeverity.CRITICAL,
        opened_at=opened, last_seen_at=opened,
    )
    await db.commit()

    await notify_new_alerts(db, now=opened)
    first_count = len(await deliveries_for(db, alert.id))
    assert first_count > 0
    stored_last_seen_at = alert.last_seen_at

    # simulate app.llm.narrate.narrate_new_alerts: sets explanation, commits
    # — must NOT touch last_seen_at.
    alert.explanation = "ההסבר נוצר על ידי המודל."
    alert.recommended_action = "לבדוק את הציוד."
    alert.narration_source = "llm"
    await db.commit()
    await db.refresh(alert)
    assert alert.last_seen_at == stored_last_seen_at

    outcome = await notify_new_alerts(db, now=BASE_NOW)
    assert outcome.alerts_notified == 0
    assert len(await deliveries_for(db, alert.id)) == first_count
