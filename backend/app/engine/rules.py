"""Rule evaluator: threshold + compound rules over the latest tick's readings.

`evaluate_tick` is wired as a post-tick hook (same session/loop, right after
`app.simulator.tick.run_tick`). It:

  1. loads effective thresholds (equipment override else parameter default),
  2. reads "the minute's readings" (latest reading per point in the tick
     window `(now - 90s, now]`),
  3. evaluates simple >threshold rules plus three compound rules
     (UPS impedance relative-to-baseline, phase imbalance, flood,
     off-hours HVAC accumulation),
  4. opens/upgrades/closes `Finding` rows (kind=RULE) with hysteresis.

Hysteresis (Plan 5 Global Constraints): a finding closes only once the value
drops below `base_threshold - 5% * base_threshold`, where `base_threshold`
is the *warning* threshold when one exists (so a CRITICAL finding that
regresses to WARNING-range values is deliberately left open — a documented,
conservative choice; see `_apply_crossing`), else the single trigger
threshold (phase_imbalance's `imbalance_pct`). Flood is the exception: as a
boolean-style sensor it has no meaningful hysteresis band, so it closes on
its own fixed rule (value <= `immediate_critical_above`) instead of the
generic 5% margin — see `_evaluate_flood`.

Findings are looked up by `(monitoring_point_id, details["rule"])` so each
rule owns exactly one open finding per point at a time. `rule` values this
module emits: the raw parameter name for simple + ups_impedance + flood
rules (e.g. "vibration_rms", "ups_impedance", "flood"), "phase_imbalance"
(attached to the l1 point of the panel), and "off_hours_hvac".
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Equipment, MonitoringPoint, PointSource
from app.models.reading import Reading
from app.models.threshold import ThresholdConfig

IL_TZ = ZoneInfo("Asia/Jerusalem")
_HYSTERESIS_MARGIN = 0.05
# Flood is a boolean-style sensor with no meaningful hysteresis band: the
# generic warning-fraction margin degenerates to `value < 0` (unreachable)
# when the trigger threshold is 0, so the flood finding closes on a tiny
# fixed epsilon above the trigger instead (value <= immediate_critical_above
# clears the finding; see `_evaluate_flood`).
_FLOOD_CLOSE_EPSILON = 1e-9
_TICK_WINDOW_S = 90
_OFF_HOURS_START = time(6, 30)
_OFF_HOURS_END = time(22, 0)
# Mirrors app.api.branch_detail._DEFAULT_UPS_BASELINE — same fallback for
# equipment whose `baseline` JSONB has no `ups_impedance_baseline` key.
_DEFAULT_UPS_BASELINE = 8.0

_PHASE_PARAMS: tuple[str, ...] = ("phase_load_l1", "phase_load_l2", "phase_load_l3")
_SIMPLE_PARAMS: frozenset[str] = frozenset(
    {
        "vibration_rms",
        "phase_load_l1",
        "phase_load_l2",
        "phase_load_l3",
        "thd",
        "panel_temp",
        "ups_battery_temp",
        "comms_humidity",
        "comms_temp",
    }
)


@dataclass
class RuleOutcome:
    """Counts of findings opened/upgraded/closed by one `evaluate_tick` call."""

    opened: int = 0
    upgraded: int = 0
    closed: int = 0


@dataclass(frozen=True)
class _Thresholds:
    warning: float | None
    critical: float | None
    extra: dict[str, Any] = field(default_factory=dict)


class ThresholdMap:
    """Effective-threshold lookup: equipment override else parameter default.

    Loaded once per `evaluate_tick` call (no caching across calls — Task 9's
    smoke tunes a default row via API/SQL and expects the next tick to pick
    it up).
    """

    def __init__(
        self,
        defaults: dict[str, _Thresholds],
        overrides: dict[tuple[str, int], _Thresholds],
    ) -> None:
        self._defaults = defaults
        self._overrides = overrides

    def get(self, parameter: str, equipment_id: int | None) -> _Thresholds | None:
        if equipment_id is not None:
            override = self._overrides.get((parameter, equipment_id))
            if override is not None:
                return override
        return self._defaults.get(parameter)


async def effective_thresholds(db: AsyncSession) -> ThresholdMap:
    """Load every ThresholdConfig row and build the override-else-default map."""
    rows = (await db.execute(select(ThresholdConfig))).scalars().all()
    defaults: dict[str, _Thresholds] = {}
    overrides: dict[tuple[str, int], _Thresholds] = {}
    for row in rows:
        thresholds = _Thresholds(warning=row.warning, critical=row.critical, extra=row.extra or {})
        if row.equipment_id is None:
            defaults[row.parameter] = thresholds
        else:
            overrides[(row.parameter, row.equipment_id)] = thresholds
    return ThresholdMap(defaults, overrides)


def _crossed_severity(
    value: float, warning: float | None, critical: float | None
) -> FindingSeverity | None:
    if critical is not None and value >= critical:
        return FindingSeverity.CRITICAL
    if warning is not None and value >= warning:
        return FindingSeverity.WARNING
    return None


def _hysteresis_close_threshold(warning: float | None, critical: float | None) -> float | None:
    base = warning if warning is not None else critical
    if base is None:
        return None
    return base * (1 - _HYSTERESIS_MARGIN)


def _is_off_hours(t: time) -> bool:
    return t < _OFF_HOURS_START or t >= _OFF_HOURS_END


async def _load_open_rule_findings(
    db: AsyncSession, point_ids: list[int]
) -> dict[tuple[int, str], Finding]:
    """Open kind=RULE findings for these points, keyed by (point_id, details['rule'])."""
    if not point_ids:
        return {}
    stmt = select(Finding).where(
        Finding.monitoring_point_id.in_(point_ids),
        Finding.kind == FindingKind.RULE,
        Finding.closed_at.is_(None),
    )
    rows = (await db.execute(stmt)).scalars().all()
    result: dict[tuple[int, str], Finding] = {}
    for f in rows:
        rule = (f.details or {}).get("rule")
        if rule:
            result[(f.monitoring_point_id, rule)] = f
    return result


def _latest_readings_stmt(now: datetime):
    """The minute's readings: latest reading per point in `(now - 90s, now]`.

    Ingest-fed (`replay`/`device`) points get `(now - ingest_rule_window_s,
    now]` instead (ingestion spec §4.5): a 60 s gateway batch plus network
    time can miss 90 s. Either way rules only see "now" — a late backlog is
    stored and forecast, never alerted on as if it were live.
    """
    window_start = now - timedelta(seconds=_TICK_WINDOW_S)
    ingest_window_start = now - timedelta(seconds=settings.ingest_rule_window_s)
    is_sim = MonitoringPoint.source == PointSource.SIM.value
    rn = (
        func.row_number()
        .over(partition_by=Reading.point_id, order_by=Reading.ts.desc())
        .label("rn")
    )
    subq = (
        select(
            Reading.point_id,
            Reading.value,
            MonitoringPoint.parameter,
            MonitoringPoint.equipment_id,
            Equipment.baseline,
            rn,
        )
        .join(MonitoringPoint, Reading.point_id == MonitoringPoint.id)
        .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
        .where(
            Reading.ts > min(window_start, ingest_window_start),
            Reading.ts <= now,
            or_(
                and_(is_sim, Reading.ts > window_start),
                and_(~is_sim, Reading.ts > ingest_window_start),
            ),
        )
        .subquery()
    )
    return select(subq).where(subq.c.rn == 1)


async def _apply_crossing(
    db: AsyncSession,
    *,
    existing: Finding | None,
    severity_now: FindingSeverity | None,
    value: float,
    close_threshold: float | None,
    point_id: int,
    make_details: Callable[[FindingSeverity, float], dict[str, Any]],
    now: datetime,
    outcome: RuleOutcome,
    open_findings: dict[tuple[int, str], Finding],
    key: tuple[int, str],
) -> None:
    """Shared open/upgrade/close state machine for one (point, rule) pair.

    - No existing finding + crossed -> open at severity_now.
    - Existing at severity_now already -> no-op (never touched every tick).
    - Existing WARNING, now CRITICAL -> upgrade in place: close old + open new.
    - Existing CRITICAL, now WARNING/None (downgrade): NOT closed here — falls
      through to the hysteresis check below, so a critical finding is only
      ever closed once the value drops under the warning-based hysteresis
      floor (conservative, avoids flapping on a partial recovery).
    - Otherwise: close only if value < close_threshold (hysteresis); else
      leave the existing finding untouched (buffer zone).
    """
    if existing is None:
        if severity_now is None:
            return
        details = make_details(severity_now, value)
        finding = Finding(
            monitoring_point_id=point_id,
            kind=FindingKind.RULE,
            severity=severity_now,
            details=details,
            opened_at=now,
        )
        db.add(finding)
        await db.flush()
        open_findings[key] = finding
        outcome.opened += 1
        return

    if severity_now == existing.severity:
        return

    if severity_now == FindingSeverity.CRITICAL and existing.severity == FindingSeverity.WARNING:
        existing.closed_at = now
        details = make_details(severity_now, value)
        new_finding = Finding(
            monitoring_point_id=point_id,
            kind=FindingKind.RULE,
            severity=severity_now,
            details=details,
            opened_at=now,
        )
        db.add(new_finding)
        await db.flush()
        open_findings[key] = new_finding
        outcome.upgraded += 1
        return

    if close_threshold is not None and value < close_threshold:
        existing.closed_at = now
        del open_findings[key]
        outcome.closed += 1
        return
    # Buffer zone or conservative-downgrade retention: leave untouched.


async def _evaluate_simple(
    *,
    db: AsyncSession,
    point_id: int,
    equipment_id: int,
    parameter: str,
    value: float,
    thresholds: ThresholdMap,
    open_findings: dict[tuple[int, str], Finding],
    now: datetime,
    outcome: RuleOutcome,
) -> None:
    th = thresholds.get(parameter, equipment_id)
    if th is None or (th.warning is None and th.critical is None):
        return
    severity_now = _crossed_severity(value, th.warning, th.critical)
    close_threshold = _hysteresis_close_threshold(th.warning, th.critical)
    key = (point_id, parameter)
    existing = open_findings.get(key)

    def make_details(sev: FindingSeverity, val: float) -> dict[str, Any]:
        threshold = th.critical if sev == FindingSeverity.CRITICAL else th.warning
        return {"parameter": parameter, "value": val, "threshold": threshold, "rule": parameter}

    await _apply_crossing(
        db,
        existing=existing,
        severity_now=severity_now,
        value=value,
        close_threshold=close_threshold,
        point_id=point_id,
        make_details=make_details,
        now=now,
        outcome=outcome,
        open_findings=open_findings,
        key=key,
    )


async def _evaluate_ups_impedance(
    *,
    db: AsyncSession,
    point_id: int,
    equipment_id: int,
    value: float,
    baseline_json: dict[str, Any] | None,
    thresholds: ThresholdMap,
    open_findings: dict[tuple[int, str], Finding],
    now: datetime,
    outcome: RuleOutcome,
) -> None:
    th = thresholds.get("ups_impedance", equipment_id)
    if th is None:
        return
    baseline = float((baseline_json or {}).get("ups_impedance_baseline", _DEFAULT_UPS_BASELINE))
    warn_pct = th.extra.get("baseline_warn_pct", 15)
    crit_pct = th.extra.get("baseline_crit_pct", 25)
    warn_eff = baseline * (1 + warn_pct / 100)
    crit_eff = baseline * (1 + crit_pct / 100)
    severity_now = _crossed_severity(value, warn_eff, crit_eff)
    close_threshold = _hysteresis_close_threshold(warn_eff, crit_eff)
    key = (point_id, "ups_impedance")
    existing = open_findings.get(key)

    def make_details(sev: FindingSeverity, val: float) -> dict[str, Any]:
        threshold = crit_eff if sev == FindingSeverity.CRITICAL else warn_eff
        return {
            "parameter": "ups_impedance",
            "value": val,
            "threshold": threshold,
            "rule": "ups_impedance",
            "baseline": baseline,
        }

    await _apply_crossing(
        db,
        existing=existing,
        severity_now=severity_now,
        value=value,
        close_threshold=close_threshold,
        point_id=point_id,
        make_details=make_details,
        now=now,
        outcome=outcome,
        open_findings=open_findings,
        key=key,
    )


async def _evaluate_flood(
    *,
    db: AsyncSession,
    point_id: int,
    equipment_id: int,
    value: float,
    thresholds: ThresholdMap,
    open_findings: dict[tuple[int, str], Finding],
    now: datetime,
    outcome: RuleOutcome,
) -> None:
    th = thresholds.get("flood", equipment_id)
    if th is None:
        return
    above = th.extra.get("immediate_critical_above", 0)
    severity_now = FindingSeverity.CRITICAL if value > above else None
    # Flood-specific close condition (not the generic hysteresis formula):
    # water cleared once value <= above (== 0 for the default threshold).
    close_threshold = above + _FLOOD_CLOSE_EPSILON
    key = (point_id, "flood")
    existing = open_findings.get(key)

    def make_details(sev: FindingSeverity, val: float) -> dict[str, Any]:
        return {"parameter": "flood", "value": val, "threshold": above, "rule": "flood"}

    await _apply_crossing(
        db,
        existing=existing,
        severity_now=severity_now,
        value=value,
        close_threshold=close_threshold,
        point_id=point_id,
        make_details=make_details,
        now=now,
        outcome=outcome,
        open_findings=open_findings,
        key=key,
    )


async def _evaluate_phase_imbalance(
    *,
    db: AsyncSession,
    equipment_id: int,
    phase_points: dict[str, tuple[int, float]],
    thresholds: ThresholdMap,
    open_findings: dict[tuple[int, str], Finding],
    now: datetime,
    outcome: RuleOutcome,
) -> None:
    if not all(p in phase_points for p in _PHASE_PARAMS):
        return
    values = {p: phase_points[p][1] for p in _PHASE_PARAMS}
    spread = max(values.values()) - min(values.values())
    th = thresholds.get("phase_imbalance", equipment_id)
    if th is None:
        return
    imbalance_pct = th.extra.get("imbalance_pct", 20)
    severity_now = FindingSeverity.WARNING if spread > imbalance_pct else None
    close_threshold = imbalance_pct * (1 - _HYSTERESIS_MARGIN)
    l1_point_id = phase_points["phase_load_l1"][0]
    key = (l1_point_id, "phase_imbalance")
    existing = open_findings.get(key)

    def make_details(sev: FindingSeverity, val: float) -> dict[str, Any]:
        return {
            "parameter": "phase_load_l1",
            "value": values["phase_load_l1"],
            "threshold": imbalance_pct,
            "rule": "phase_imbalance",
            "spread": spread,
        }

    await _apply_crossing(
        db,
        existing=existing,
        severity_now=severity_now,
        value=spread,
        close_threshold=close_threshold,
        point_id=l1_point_id,
        make_details=make_details,
        now=now,
        outcome=outcome,
        open_findings=open_findings,
        key=key,
    )


async def _evaluate_hvac_offhours(
    *,
    db: AsyncSession,
    point_id: int,
    equipment_id: int,
    value: float,
    thresholds: ThresholdMap,
    now: datetime,
    outcome: RuleOutcome,
) -> None:
    """Off-hours HVAC: only re-evaluated on an off-hours tick with the unit running.

    Accumulation is counted directly from the readings table (this rule's
    signal isn't "the latest reading" but a same-day sum), per the task
    brief: readings are minute-cadence, so off-hours-minute-count / 60 is the
    accumulated hours for today (Israel calendar day).
    """
    th = thresholds.get("hvac_runtime", equipment_id)
    if th is None:
        return
    if value <= 0.5:
        return
    now_il = now.astimezone(IL_TZ)
    if not _is_off_hours(now_il.time()):
        return

    off_hours_max_h = th.extra.get("off_hours_max_h", 1)
    day_start_il = datetime.combine(now_il.date(), time.min, tzinfo=IL_TZ)
    day_end_il = day_start_il + timedelta(days=1)
    day_start_utc = day_start_il.astimezone(UTC)
    day_end_utc = day_end_il.astimezone(UTC)

    ts_rows = (
        await db.execute(
            select(Reading.ts).where(
                Reading.point_id == point_id,
                Reading.ts >= day_start_utc,
                Reading.ts < day_end_utc,
                Reading.value > 0.5,
            )
        )
    ).scalars().all()
    off_hours_minutes = sum(1 for ts in ts_rows if _is_off_hours(ts.astimezone(IL_TZ).time()))
    accumulated_h = off_hours_minutes / 60.0
    if accumulated_h < off_hours_max_h:
        return

    day_str = now_il.date().isoformat()
    dup_stmt = select(Finding.id).where(
        Finding.monitoring_point_id == point_id,
        Finding.kind == FindingKind.RULE,
        Finding.details["rule"].astext == "off_hours_hvac",
        Finding.details["day"].astext == day_str,
    )
    if (await db.execute(dup_stmt)).first() is not None:
        return

    finding = Finding(
        monitoring_point_id=point_id,
        kind=FindingKind.RULE,
        severity=FindingSeverity.INFO,
        details={
            "parameter": "hvac_runtime",
            "value": value,
            "threshold": off_hours_max_h,
            "rule": "off_hours_hvac",
            "accumulated_h": round(accumulated_h, 2),
            "day": day_str,
        },
        opened_at=now,
    )
    db.add(finding)
    await db.flush()
    outcome.opened += 1


async def close_stale_info_findings(db: AsyncSession, *, now: datetime) -> int:
    """Close open INFO findings whose `details["day"]` is before today (Israel).

    Off-hours HVAC accumulation (`_evaluate_hvac_offhours`, currently the
    only INFO-severity rule) is a same-day accumulation record, not a
    threshold crossing with a hysteresis exit — `_apply_crossing` is never
    involved, so nothing in `evaluate_tick` ever closes these findings (Task
    2 constraint, restated in the module docstring). Left unchecked, every
    affected equipment accumulates one permanently-open info alert per day
    (Plan 5 final review Important #6). This is their exit path: called from
    the 5-minute notify-maintenance job (`app.main._run_notify_maintenance_job`,
    same cadence as `release_quiet_hours`/`escalate_overdue`), it closes
    every open INFO finding whose recorded Jerusalem calendar day is
    strictly before today's — `app.engine.alerts._auto_close` then closes
    the linked Alert on the next `sync_alerts` call (`closed_reason="auto"`),
    exactly like any other hysteresis close; this function itself only ever
    touches `Finding.closed_at`. ISO `YYYY-MM-DD` day strings compare
    lexically the same as chronologically, so the string comparison is
    correct without parsing. Idempotent: findings are only ever selected
    while `closed_at IS NULL`, so a second call the same day is a no-op.
    """
    today_str = now.astimezone(IL_TZ).date().isoformat()
    stmt = select(Finding).where(
        Finding.kind == FindingKind.RULE,
        Finding.severity == FindingSeverity.INFO,
        Finding.closed_at.is_(None),
        Finding.details["day"].astext < today_str,
    )
    rows = (await db.execute(stmt)).scalars().all()
    for finding in rows:
        finding.closed_at = now
    await db.commit()
    return len(rows)


async def evaluate_tick(db: AsyncSession, *, now: datetime) -> RuleOutcome:
    """Evaluate the minute's readings against effective thresholds; mutate Findings.

    Deterministic: driven entirely by rows in the `readings` table for the
    window `(now - 90s, now]`, so hand-inserted test readings exercise every
    path without the simulator running. Single commit at the end.
    """
    outcome = RuleOutcome()
    thresholds = await effective_thresholds(db)
    rows = (await db.execute(_latest_readings_stmt(now))).all()
    if not rows:
        return outcome

    point_ids = [r.point_id for r in rows]
    open_findings = await _load_open_rule_findings(db, point_ids)

    phase_by_equipment: dict[int, dict[str, tuple[int, float]]] = {}

    for r in rows:
        parameter = r.parameter
        if parameter in _PHASE_PARAMS:
            phase_by_equipment.setdefault(r.equipment_id, {})[parameter] = (r.point_id, r.value)

        if parameter == "ups_impedance":
            await _evaluate_ups_impedance(
                db=db,
                point_id=r.point_id,
                equipment_id=r.equipment_id,
                value=r.value,
                baseline_json=r.baseline,
                thresholds=thresholds,
                open_findings=open_findings,
                now=now,
                outcome=outcome,
            )
        elif parameter == "flood":
            await _evaluate_flood(
                db=db,
                point_id=r.point_id,
                equipment_id=r.equipment_id,
                value=r.value,
                thresholds=thresholds,
                open_findings=open_findings,
                now=now,
                outcome=outcome,
            )
        elif parameter == "hvac_runtime":
            await _evaluate_hvac_offhours(
                db=db,
                point_id=r.point_id,
                equipment_id=r.equipment_id,
                value=r.value,
                thresholds=thresholds,
                now=now,
                outcome=outcome,
            )
        elif parameter in _SIMPLE_PARAMS:
            await _evaluate_simple(
                db=db,
                point_id=r.point_id,
                equipment_id=r.equipment_id,
                parameter=parameter,
                value=r.value,
                thresholds=thresholds,
                open_findings=open_findings,
                now=now,
                outcome=outcome,
            )

    for equipment_id, phase_points in phase_by_equipment.items():
        await _evaluate_phase_imbalance(
            db=db,
            equipment_id=equipment_id,
            phase_points=phase_points,
            thresholds=thresholds,
            open_findings=open_findings,
            now=now,
            outcome=outcome,
        )

    await db.commit()
    return outcome
