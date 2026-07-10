"""Alert manager: materializes user-facing Alerts from engine Findings (PRD §5.2/§6.2).

`sync_alerts` is wired as a post-engine hook, run right after BOTH
`app.engine.rules.evaluate_tick` (every tick) and `app.engine.forecast.run_forecast`
(every forecast cadence) — trend findings must alert immediately, not wait for the
next tick (recorded mandate). It does two independent passes over the same session:

  1. **Auto-close**: every OPEN Alert whose Finding has since closed is closed too
     (status, closed_at, closed_reason="auto") — narration
     (`explanation`/`recommended_action`) is left untouched. Off-hours INFO
     findings are never closed by hysteresis (Task 2 constraint) — their exit
     path is `app.engine.rules.close_stale_info_findings` (Plan 6 mandate:
     Israel-day rollover), called from the maintenance job; once that closes
     the Finding, this same auto-close branch closes the Alert on the next
     `sync_alerts` call like any other hysteresis close.
  2. **Materialize new alerts**: every open Finding with no Alert row yet (the
     `finding_id` FK is unique, so "has an Alert" and "already processed" are the
     same fact — this makes the pass naturally idempotent across calls) becomes
     exactly one Alert row. Severity is mapped per the Plan 5 Global Constraints
     (`_map_severity`); title is a Hebrew template keyed by parameter family
     (`title_for`); `explanation`/`recommended_action` are left `None` and
     `narration_source="template"` for Task 5 (LLM narration) to fill in later —
     see `title_for`/the alert-creation site below for the exact hook.

Dedup materialization strategy (PRD §6.2, binding controller decision — do not
redesign without discussion): "same equipment + same rule + same mapped
severity within 1h -> increment repeat_count, refresh last_seen_at, no new
alert" is implemented WITHOUT a schema change and WITHOUT mutating the
producer's Finding row. Every alertable finding still gets exactly one Alert
row (preserving the `finding_id` unique-FK invariant and making "does this
finding already have an alert" a single indexed lookup) — but when a
same-key OPEN alert already exists and is fresh (`last_seen_at` within the
1h window), the *new* finding's Alert is born already `status=CLOSED`,
`closed_at=now`, `closed_reason="dedup"`, with `repeat_count=1` and the
dedup target's title, while the dedup *target* alert's `repeat_count` is
incremented and `last_seen_at` is set to `now` explicitly — the column has
no DB-side `onupdate` (Plan 5 final review F1: an `onupdate=func.now()` used
to live here and silently bumped `last_seen_at` on ANY update to the row,
e.g. an unrelated ack, feeding `app.notify.engine`'s re-notify predicate and
causing a full re-notification storm on ack; removed, so every writer of
this column — including this one — must set it explicitly, non-magically).
Every alert-list query elsewhere filters `status=open`, so born-closed
rows are invisible to end users while remaining audit-visible and idempotent.

**Dedup key is `details["rule"]` (Plan 6 mandate, not `details["parameter"]`)**:
`phase_imbalance` findings deliberately carry `details["parameter"] =
"phase_load_l1"` (the l1 point they're attached to — see `app.engine.rules`
module docstring) while their `details["rule"]` is `"phase_imbalance"`.
Keying dedup on `parameter` used to fold a phase-imbalance finding and a
plain l1-overload finding into one alert even though they are two distinct
electrical conditions that can co-occur (Plan 5 final review Important #3).
Rekeying on `rule` fixes that: `phase_imbalance` and `phase_load_l1` no
longer dedup with each other, and — since a trend finding always carries
`details["rule"] == "trend"` regardless of its `parameter` — a trend finding
no longer dedups with a plain rule finding on the *same* parameter either
(e.g. a `vibration_rms` trend and a `vibration_rms` threshold-crossing rule
finding on the same equipment now coexist as two separate alerts instead of
folding into one). Both are intentional behavior changes: the colliding
conditions are real, independent signals and deserve independent alerts.

Ack semantics vs dedup/revival (Plan 5 final review mandate 3): neither the
dedup-refresh path above nor `_revive_born_closed_sibling` below ever
touches `acknowledged_at` — only the ack endpoint
(`app.api.alerts.ack_alert`) writes it. So acknowledging an alert is
"sticky" across recurrences: a dedup hit on an already-acked alert bumps
`repeat_count`/`last_seen_at` but leaves `acknowledged_at` (and therefore
`app.notify.engine.escalate_overdue`'s `acknowledged_at IS NULL` guard)
untouched — a recurrence never silently re-arms escalation for an alert a
human already acknowledged. A revived alert similarly keeps whatever
`acknowledged_at` it already had (`None` in the ordinary case, since
born-closed rows are invisible to `filter=open`; see `_revive_born_closed_sibling`).

Revival of orphaned dedup siblings: because a born-closed Alert permanently
owns its Finding's row (unique `finding_id` FK — it can never be
re-materialized), a dedup *target* closing while a born-closed sibling's
Finding is still open would otherwise leave that key with zero open alerts
for an active condition (e.g. a rule finding and a trend finding colliding on
the same equipment/rule — an expected steady-state co-occurrence, not a
rare edge case; see task-4 review). `_auto_close` guards against this: right
after closing an alert, it looks for the most recent CLOSED sibling alert on
the same dedup key (equipment, rule, mapped severity) **whose `closed_reason`
is `"dedup"`** and whose own Finding is still open, and revives it:
`status=open`, `closed_at=None`, `closed_reason=None`, `last_seen_at=now`,
keeping its original `opened_at`, `repeat_count` and `acknowledged_at`. Prior
to Plan 6 the revival signature was "CLOSED alert + OPEN finding" — which a
manually-closed alert (Plan 6 Task 3's `closed_reason="work_order"`) could
also match, wrongly reviving a work-order closure the moment its finding
happened to still be open; keying on the explicit `closed_reason="dedup"`
flag instead makes the signature unambiguous (Plan 5 final review mandate 1
/ Plan 6 mandate 2). Revival also recomputes `title`/`severity` from the
revived alert's **own** Finding (`title_for` / `_map_severity`) rather than
leaving the dedup target's leftover values — the born-closed row is created
with the target's title (harmless while invisible to `filter=open`), but a
revived alert is user-visible again and must describe its own condition, not
the alert that happened to absorb it (Plan 5 final review Important #3 "title
corruption"; a revived trend sibling must keep its "תחזית: " prefix). This is
audited as `alert_opened` with `revived=True` and counted in
`AlertSyncOutcome.revived` (kept separate from `opened` so `opened` stays
"freshly materialized from a Finding").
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
    rule: str,
    now: datetime,
    outcome: AlertSyncOutcome,
) -> None:
    """Revive the most recent born-closed dedup sibling on this key, if one exists.

    Signature is `closed_reason == "dedup"` + own Finding still OPEN (Plan 6
    mandate — replaces the old "CLOSED alert + OPEN finding" signature, which
    a manually-closed alert, e.g. Task 3's `closed_reason="work_order"`,
    could also match). Recomputes `title`/`severity` from the sibling's own
    Finding rather than leaving the dedup target's leftover values (Plan 5
    final review Important #3 "title corruption" — see module docstring).
    """
    if not rule:
        return
    stmt = (
        select(Alert, Finding)
        .join(Finding, Alert.finding_id == Finding.id)
        .where(
            Alert.equipment_id == equipment_id,
            Alert.severity == severity,
            Alert.status == AlertStatus.CLOSED,
            Alert.closed_reason == "dedup",
            Finding.closed_at.is_(None),
            Finding.details["rule"].astext == rule,
        )
        .order_by(Alert.last_seen_at.desc())
        .limit(1)
    )
    row = (await db.execute(stmt)).first()
    if row is None:
        return
    sibling, sibling_finding = row
    sibling_parameter = str((sibling_finding.details or {}).get("parameter", ""))
    sibling.status = AlertStatus.OPEN
    sibling.closed_at = None
    sibling.closed_reason = None
    sibling.last_seen_at = now
    sibling.title = title_for(sibling_finding, sibling_parameter)
    sibling.severity = _map_severity(sibling_finding.severity)
    outcome.revived += 1
    _audit(db, "alert_opened", alert_id=sibling.id, finding_id=sibling.finding_id, revived=True)


async def _auto_close(db: AsyncSession, now: datetime, outcome: AlertSyncOutcome) -> None:
    """Close every OPEN Alert whose Finding has since closed; narration untouched.

    After closing, check for an orphaned born-closed dedup sibling on the same
    key (equipment, rule, mapped severity) whose Finding is still open,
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
        alert.closed_reason = "auto"
        outcome.closed += 1
        _audit(db, "alert_closed", alert_id=alert.id, finding_id=alert.finding_id)

        rule = str((finding.details or {}).get("rule", ""))
        await _revive_born_closed_sibling(
            db,
            equipment_id=alert.equipment_id,
            severity=alert.severity,
            rule=rule,
            now=now,
            outcome=outcome,
        )


async def _find_dedup_target(
    db: AsyncSession,
    *,
    equipment_id: int,
    rule: str,
    severity: AlertSeverity,
    now: datetime,
) -> Alert | None:
    """Most-recent OPEN alert on the same (equipment, rule, mapped severity) key.

    `rule` is matched via the *target* alert's own Finding.details, so the
    generic `Alert` table need not carry a `rule`/`parameter` column. Keyed
    on `details["rule"]`, not `details["parameter"]` (Plan 6 mandate — see
    module docstring "Dedup key is details[rule]").
    """
    if not rule:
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
            Finding.details["rule"].astext == rule,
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
        details = finding.details or {}
        parameter = str(details.get("parameter", ""))
        rule = str(details.get("rule", ""))

        dedup_target = await _find_dedup_target(
            db, equipment_id=equipment_id, rule=rule, severity=severity, now=now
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
                closed_reason="dedup",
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
