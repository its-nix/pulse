"""Notification infrastructure: mute rules, delivery log, channel outbox (PRD §6).

Plain `str` columns are used for `NotificationDelivery.channel/kind/status` and
`OutboxMessage.channel` instead of PG enum types (unlike `Alert`/`Finding`,
which use `Enum`). This is a deliberate Task 6 choice: every extra PG enum
type is one more thing an Alembic downgrade must explicitly `.drop()` (see
project memory `alembic-enum-downgrade-pitfall` — autogenerate never drops
enum types on its own). These value sets are small, closed, and only ever
read/written by `app.notify.engine`, so a `str` column with values validated
in code carries the same practical safety with strictly fewer migration
moving parts.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class MuteRule(Base):
    """Per-equipment notification mute (PRD §6.2): max 7 days, mandatory reason.

    "Active" is computed, not stored: `starts_at <= now < ends_at`. Alerts on
    muted equipment are still created (`app.engine.alerts` is untouched) —
    only `app.notify.engine` consults this table, to skip *delivering*
    notifications (while still recording a `status='muted'` audit trail row
    per delivery — see `app.notify.engine` docstring).
    """

    __tablename__ = "mute_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    equipment_id: Mapped[int] = mapped_column(
        ForeignKey("equipment.id", ondelete="CASCADE"), index=True
    )
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    reason: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class NotificationDelivery(Base):
    """One delivery attempt of one Alert to one User over one channel (PRD §6.2 log).

    This table IS the outbound queue for Task 7's transports: `app.notify.engine`
    only ever writes rows here (plus `OutboxMessage` for sms/email); it never
    pushes over a WebSocket or calls a Web Push provider itself. See
    `app.notify.engine` module docstring for the exact contract Task 7 must
    honor when consuming `status='pending'` rows.

    `channel` in `("in_app", "push", "sms", "email")`.
    `kind` in `("initial", "escalation")` — `"initial"` covers both a truly
    new alert and a long-idle re-notify of a still-open alert (see
    `notify_new_alerts` docstring); `"escalation"` is written only by
    `escalate_overdue`.
    `status` in
    `("pending", "delivered", "queued_quiet_hours", "digest_pending", "muted",
    "failed", "stale")`.
    `"failed"` is reserved for Task 7's transports (e.g. a push subscription
    that 410s) — this module never writes it. `"stale"` (Plan 5 final review
    F2) is written by `app.notify.engine.release_quiet_hours` (a
    `queued_quiet_hours` row whose alert is no longer `OPEN` by release time,
    it hysteresis-closed overnight — terminal-ed instead of released) AND, as
    of Plan 6 Task 5, by the digest jobs (a `digest_pending` row whose alert
    is no longer `OPEN` by digest-render time — see below); either way `meta`
    carries `{"reason": "alert_closed_before_release"}` or
    `{"reason": "alert_closed_before_digest"}` respectively.

    `"digest_pending"` (Plan 6 Task 5, PRD §6.1 table 7): the `channel='email'`
    status for `warning`/`info` severity alerts. PRD table 7 replaces their
    per-alert immediate email with a per-user DAILY (warning) or WEEKLY
    (info) digest email — `app.notify.engine._dispatch` writes these rows
    `'digest_pending'` (no `OutboxMessage` yet, unlike the old immediate
    `'delivered'` render) the moment the alert is dispatched, **regardless of
    quiet hours** (a digest's send time is fixed by its own cron schedule, so
    queuing an email row for quiet-hours release would be meaningless — only
    `in_app`/`push` rows still queue during quiet hours). `critical` email
    (and its only-critical `sms`) is UNCHANGED: still rendered immediately to
    `OutboxMessage` with `status='delivered'`, still bypasses quiet hours
    entirely. `app.notify.engine.render_daily_digest`/`render_weekly_digest`
    collect `digest_pending` rows for their severity, group them per user
    (further grouped by branch within the rendered body), render ONE
    `OutboxMessage` per user per run, and flip those rows to `'delivered'`;
    a `digest_pending` row whose alert already closed by render time is
    skipped from the digest and flipped straight to `'stale'` instead (never
    rendered, matching the `queued_quiet_hours`/`'stale'` precedent above).
    """

    __tablename__ = "notification_deliveries"
    __table_args__ = (
        Index("ix_notification_deliveries_alert_id", "alert_id"),
        Index("ix_notification_deliveries_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    alert_id: Mapped[int] = mapped_column(ForeignKey("alerts.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(16), server_default="initial")
    status: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class OutboxMessage(Base):
    """Fully-rendered Hebrew sms/email message (PRD §6.2 "Channel Outbox").

    A demo-scale stand-in for a real SMS/email gateway: real gateway
    integration is explicitly out of scope (spec §4.4) — a row here IS the
    delivery for its `NotificationDelivery` sibling (see that model's
    docstring). `recipient` is the user's `username` (this project's `User`
    model has no email/phone column — see `app.notify.engine` docstring for
    the exact placeholder format).

    Index on `created_at` (plain, ascending): a btree index supports an
    efficient backward scan for `ORDER BY created_at DESC` just as well as a
    dedicated descending index would at this table's scale, so a second
    index type wasn't worth the extra migration surface.
    """

    __tablename__ = "outbox_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    alert_id: Mapped[int] = mapped_column(ForeignKey("alerts.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(String(8))
    recipient: Mapped[str] = mapped_column(String(256))
    subject: Mapped[str | None] = mapped_column(String(256), default=None)
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
