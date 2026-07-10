"""Alert manager: materializes user-facing Alerts from engine Findings (PRD §5.2/§6.2).

`sync_alerts` is wired as a post-engine hook, run right after BOTH
`app.engine.rules.evaluate_tick` (every tick) and `app.engine.forecast.run_forecast`
(every forecast cadence) — trend findings must alert immediately, not wait for the
next tick (recorded mandate). It does two independent passes over the same session:

  1. **Auto-close**: every OPEN Alert whose Finding has since closed is closed too
     (status, closed_at) — narration (`explanation`/`recommended_action`) is left
     untouched. Off-hours INFO findings never close (Task 2 constraint), so their
     Alerts simply never reach this branch; there is no separate aging-out path.
  2. **Materialize new alerts**: every open Finding with no Alert row yet (the
     `finding_id` FK is unique, so "has an Alert" and "already processed" are the
     same fact — this makes the pass naturally idempotent across calls) becomes
     exactly one Alert row. Severity is mapped per the Plan 5 Global Constraints
     (`_map_severity`); title is a Hebrew template keyed by parameter family
     (`title_for`); `explanation`/`recommended_action` are left `None` and
     `narration_source="template"` for Task 5 (LLM narration) to fill in later —
     see `title_for`/the alert-creation site below for the exact hook.

Dedup materialization strategy (PRD §6.2, binding controller decision — do not
redesign without discussion): "same equipment + same parameter + same mapped
severity within 1h -> increment repeat_count, refresh last_seen_at, no new
alert" is implemented WITHOUT a schema change and WITHOUT mutating the
producer's Finding row. Every alertable finding still gets exactly one Alert
row (preserving the `finding_id` unique-FK invariant and making "does this
finding already have an alert" a single indexed lookup) — but when a
same-key OPEN alert already exists and is fresh (`last_seen_at` within the
1h window), the *new* finding's Alert is born already `status=CLOSED`,
`closed_at=now`, with `repeat_count=1` and the dedup target's title, while the
dedup *target* alert's `repeat_count` is incremented and `last_seen_at` is set
to `now` explicitly — the column has no DB-side `onupdate` (Plan 5
final review F1: an `onupdate=func.now()` used to live here and silently
bumped `last_seen_at` on ANY update to the row, e.g. an unrelated ack,
feeding `app.notify.engine`'s re-notify predicate and causing a full
re-notification storm on ack; removed, so every writer of this column —
including this one — must set it explicitly, non-magically).
Every alert-list query elsewhere filters `status=open`, so born-closed
rows are invisible to end users while remaining audit-visible and idempotent.

Revival of orphaned dedup siblings: because a born-closed Alert permanently
owns its Finding's row (unique `finding_id` FK — it can never be
re-materialized), a dedup *target* closing while a born-closed sibling's
Finding is still open would otherwise leave that key with zero open alerts
for an active condition (e.g. a rule finding and a trend finding colliding on
the same equipment/parameter — an expected steady-state co-occurrence, not a
rare edge case; see task-4 review). `_auto_close` guards against this: right
after closing an alert, it looks for the most recent CLOSED sibling alert on
the same dedup key (equipment, parameter, mapped severity) whose own Finding
is still open — "CLOSED alert + OPEN finding" is precisely the born-closed
signature, since a normally-auto-closed alert always has a CLOSED finding —
and revives it: `status=open`, `closed_at=None`, `last_seen_at=now`, keeping
its original `opened_at` and `repeat_count`. This is audited as `alert_opened`
with `revived=True` and counted in `AlertSyncOutcome.revived` (kept separate
from `opened` so `opened` stays "freshly materialized from a Finding").
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.audit import AuditLog
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Equipment, MonitoringPoint

_DEDUP_WINDOW = timedelta(hours=1)
_SYSTEM_ACTOR = "system"

# Hebrew titles keyed by parameter family. `phase_imbalance` is keyed by its
# `details["rule"]` value (not `details["parameter"]`, which is the l1 point's
# parameter, "phase_load_l1" — shared with the plain phase-load-overload
# family) so the two stay visually distinct; everything else is keyed by
# `details["parameter"]` directly (which for the simple/compound rules in
# `app.engine.rules` equals the rule name already).
_TITLES: dict[str, str] = {
    "vibration_rms": "עליית רעידות במדחס — חריגה מסף",
    "phase_load_l1": "עומס יתר על פאזה — חריגה מסף",
    "phase_load_l2": "עומס יתר על פאזה — חריגה מסף",
    "phase_load_l3": "עומס יתר על פאזה — חריגה מסף",
    "phase_imbalance": "חוסר איזון בין פאזות",
    "thd": "עיוות הרמוני חריג בלוח",
    "panel_temp": "טמפרטורת לוח חשמל חריגה",
    "ups_impedance": "הידרדרות סוללות UPS — עכבה עולה",
    "ups_battery_temp": "טמפרטורת סוללות UPS חריגה",
    "comms_humidity": "לחות חריגה בחדר תקשורת",
    "flood": "התראת הצפה — נוזלים בחדר תקשורת",
    "comms_temp": "טמפרטורה חריגה בחדר תקשורת",
    "hvac_runtime": "מיזוג פועל בשעות לא שגרתיות",
}
_GENERIC_TITLE = "חריגה ממדדי תקינות"
_TREND_PREFIX = "תחזית: "


@dataclass
class AlertSyncOutcome:
    """Counts of alerts opened/deduped/closed/revived by one `sync_alerts` call."""

    opened: int = 0
    deduped: int = 0
    closed: int = 0
    revived: int = 0


def _map_severity(finding_severity: FindingSeverity) -> AlertSeverity:
    """Rule finding CRITICAL -> critical; WARNING/TREND -> warning; INFO -> info."""
    if finding_severity == FindingSeverity.CRITICAL:
        return AlertSeverity.CRITICAL
    if finding_severity == FindingSeverity.INFO:
        return AlertSeverity.INFO
    return AlertSeverity.WARNING


def title_for(finding: Finding, parameter: str) -> str:
    """Hebrew title for a Finding, by parameter family (defensive default for unknowns)."""
    details = finding.details or {}
    if finding.kind == FindingKind.TREND:
        return _TREND_PREFIX + _TITLES.get(parameter, _GENERIC_TITLE)
    if details.get("rule") == "phase_imbalance":
        return _TITLES["phase_imbalance"]
    return _TITLES.get(parameter, _GENERIC_TITLE)


def _audit(db: AsyncSession, action: str, *, alert_id: int, finding_id: int, **extra: Any) -> None:
    db.add(
        AuditLog(
            actor=_SYSTEM_ACTOR,
            action=action,
            entity="alert",
            details={"alert_id": alert_id, "finding_id": finding_id, **extra},
        )
    )


async def _revive_born_closed_sibling(
    db: AsyncSession,
    *,
    equipment_id: int,
    severity: AlertSeverity,
    parameter: str,
    now: datetime,
    outcome: AlertSyncOutcome,
) -> None:
    """Revive the most recent born-closed dedup sibling on this key, if one exists.

    "Born-closed dedup artifact" == CLOSED alert whose own Finding is still
    OPEN — a normally-auto-closed alert always has a CLOSED finding, so this
    is an unambiguous signature. See module docstring "Revival" section.
    """
    if not parameter:
        return
    stmt = (
        select(Alert)
        .join(Finding, Alert.finding_id == Finding.id)
        .where(
            Alert.equipment_id == equipment_id,
            Alert.severity == severity,
            Alert.status == AlertStatus.CLOSED,
            Finding.closed_at.is_(None),
            Finding.details["parameter"].astext == parameter,
        )
        .order_by(Alert.last_seen_at.desc())
        .limit(1)
    )
    sibling = (await db.execute(stmt)).scalars().first()
    if sibling is None:
        return
    sibling.status = AlertStatus.OPEN
    sibling.closed_at = None
    sibling.last_seen_at = now
    outcome.revived += 1
    _audit(db, "alert_opened", alert_id=sibling.id, finding_id=sibling.finding_id, revived=True)


async def _auto_close(db: AsyncSession, now: datetime, outcome: AlertSyncOutcome) -> None:
    """Close every OPEN Alert whose Finding has since closed; narration untouched.

    After closing, check for an orphaned born-closed dedup sibling on the same
    key (equipment, parameter, mapped severity) whose Finding is still open,
    and revive it — otherwise an active condition could end up with zero open
    alerts (see module docstring "Revival" section).
    """
    stmt = (
        select(Alert, Finding)
        .join(Finding, Alert.finding_id == Finding.id)
        .where(Alert.status == AlertStatus.OPEN, Finding.closed_at.is_not(None))
    )
    rows = (await db.execute(stmt)).all()
    for alert, finding in rows:
        alert.status = AlertStatus.CLOSED
        alert.closed_at = now
        outcome.closed += 1
        _audit(db, "alert_closed", alert_id=alert.id, finding_id=alert.finding_id)

        parameter = str((finding.details or {}).get("parameter", ""))
        await _revive_born_closed_sibling(
            db,
            equipment_id=alert.equipment_id,
            severity=alert.severity,
            parameter=parameter,
            now=now,
            outcome=outcome,
        )


async def _find_dedup_target(
    db: AsyncSession,
    *,
    equipment_id: int,
    parameter: str,
    severity: AlertSeverity,
    now: datetime,
) -> Alert | None:
    """Most-recent OPEN alert on the same (equipment, parameter, mapped severity) key.

    `parameter` is matched via the *target* alert's own Finding.details, so the
    generic `Alert` table need not carry a `parameter` column.
    """
    if not parameter:
        return None
    window_start = now - _DEDUP_WINDOW
    stmt = (
        select(Alert)
        .join(Finding, Alert.finding_id == Finding.id)
        .where(
            Alert.equipment_id == equipment_id,
            Alert.severity == severity,
            Alert.status == AlertStatus.OPEN,
            Alert.last_seen_at >= window_start,
            Finding.details["parameter"].astext == parameter,
        )
        .order_by(Alert.last_seen_at.desc())
        .limit(1)
    )
    return (await db.execute(stmt)).scalars().first()


async def _materialize_new_alerts(
    db: AsyncSession, now: datetime, outcome: AlertSyncOutcome
) -> None:
    """Every open Finding with no Alert row yet becomes exactly one Alert row."""
    stmt = (
        select(Finding, MonitoringPoint.equipment_id, Equipment.branch_id)
        .join(MonitoringPoint, Finding.monitoring_point_id == MonitoringPoint.id)
        .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
        .outerjoin(Alert, Alert.finding_id == Finding.id)
        .where(Finding.closed_at.is_(None), Alert.id.is_(None))
        .order_by(Finding.opened_at)
    )
    rows = (await db.execute(stmt)).all()

    for finding, equipment_id, branch_id in rows:
        severity = _map_severity(finding.severity)
        parameter = str((finding.details or {}).get("parameter", ""))

        dedup_target = await _find_dedup_target(
            db, equipment_id=equipment_id, parameter=parameter, severity=severity, now=now
        )
        if dedup_target is not None:
            dedup_target.repeat_count += 1
            dedup_target.last_seen_at = now
            born_closed = Alert(
                finding_id=finding.id,
                branch_id=branch_id,
                equipment_id=equipment_id,
                severity=severity,
                status=AlertStatus.CLOSED,
                title=dedup_target.title,
                explanation=None,
                recommended_action=None,
                narration_source="template",
                repeat_count=1,
                opened_at=now,
                last_seen_at=now,
                closed_at=now,
            )
            db.add(born_closed)
            await db.flush()
            outcome.deduped += 1
            _audit(
                db,
                "alert_deduped",
                alert_id=born_closed.id,
                finding_id=finding.id,
                target_alert_id=dedup_target.id,
            )
            continue

        title = title_for(finding, parameter)
        alert = Alert(
            finding_id=finding.id,
            branch_id=branch_id,
            equipment_id=equipment_id,
            severity=severity,
            status=AlertStatus.OPEN,
            title=title,
            explanation=None,
            recommended_action=None,
            narration_source="template",
            repeat_count=1,
            opened_at=now,
            last_seen_at=now,
        )
        db.add(alert)
        await db.flush()
        outcome.opened += 1
        _audit(db, "alert_opened", alert_id=alert.id, finding_id=finding.id)


async def sync_alerts(db: AsyncSession, *, now: datetime) -> AlertSyncOutcome:
    """Materialize new Alerts from un-alerted Findings, dedup, auto-close, and
    revive orphaned dedup siblings.

    Deterministic and idempotent: calling it twice for the same `now` with no
    intervening Finding changes yields an all-zero second `AlertSyncOutcome`
    (every alertable finding already has an Alert row; no OPEN alert's
    Finding newly closed). Single commit at the end, mirroring
    `evaluate_tick`/`run_forecast`.
    """
    outcome = AlertSyncOutcome()
    await _materialize_new_alerts(db, now, outcome)
    await _auto_close(db, now, outcome)
    await db.commit()
    return outcome
