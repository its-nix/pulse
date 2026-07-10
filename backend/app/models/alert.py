"""Alerts: finding-derived, user-facing lifecycle objects (PRD §5.2, §6.1)."""

import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


def _enum_values(e: type[enum.Enum]) -> list[str]:
    return [m.value for m in e]


class AlertSeverity(enum.StrEnum):
    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"


class AlertStatus(enum.StrEnum):
    OPEN = "open"
    SERVICE_CALL_CREATED = "service_call_created"
    CLOSED = "closed"


class Alert(Base):
    """User-facing alert materialized from a Finding (see `app.engine.alerts`).

    `closed_reason` is a plain `str|null` column (not a PG `Enum`, mirroring
    `app.models.notification`'s documented convention — see that module's
    docstring: fewer enum types means fewer things an Alembic downgrade must
    explicitly `.drop()`, project memory `alembic-enum-downgrade-pitfall`).
    `None` while `status != CLOSED`. Values once closed:

      * `"dedup"` — this row was born already CLOSED because a same-key
        (equipment, `details["rule"]`, mapped severity) alert was already
        OPEN within the 1h dedup window (see `app.engine.alerts` module
        docstring "Dedup materialization strategy"). Set once at creation;
        cleared back to `None` if the row is later revived.
      * `"auto"` — the alert's own Finding closed via rule/trend hysteresis
        and `app.engine.alerts._auto_close` closed the alert in lockstep.
      * `"work_order"` — Plan 6 Task 3: closing a service-call `WorkOrder`
        closes its linked alert directly (the only *manual* close path).
        Not written by this task; recorded here so `_revive_born_closed_sibling`
        (which only ever revives `closed_reason == "dedup"` rows) can never
        mistake a manually-closed alert for a born-closed dedup artifact —
        Plan 5 final review mandate 1 / Plan 6 mandate 2.
    """

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    finding_id: Mapped[int] = mapped_column(
        ForeignKey("findings.id", ondelete="CASCADE"), unique=True
    )
    branch_id: Mapped[int] = mapped_column(
        ForeignKey("branches.id", ondelete="CASCADE"), index=True
    )
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.id", ondelete="CASCADE"))
    severity: Mapped[AlertSeverity] = mapped_column(
        Enum(AlertSeverity, name="alert_severity", values_callable=_enum_values)
    )
    status: Mapped[AlertStatus] = mapped_column(
        Enum(AlertStatus, name="alert_status", values_callable=_enum_values),
        default=AlertStatus.OPEN,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(256))
    explanation: Mapped[str | None] = mapped_column(Text, default=None)
    recommended_action: Mapped[str | None] = mapped_column(Text, default=None)
    narration_source: Mapped[str] = mapped_column(String(16), server_default="template")
    repeat_count: Mapped[int] = mapped_column(Integer, default=1)
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    closed_reason: Mapped[str | None] = mapped_column(String(16), default=None)
