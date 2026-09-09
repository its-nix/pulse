"""Leaf (`branch`/`equipment`) + `mywork` action feed (Plan 10 Task 3).

The concrete alert/forecast/work items for the situation view's "spine" at
the two leaf scope levels and for a technician's `mywork` scope — as opposed
to Task 4's aggregate (`region`/`national`) hybrid feed, which rolls up
whole branches + AI pattern cards instead of individual conditions.

Sources (verified against the real models, not guessed):
  - `app.models.alert.Alert` — user-facing, materialized from a Finding.
    `explanation`/`recommended_action` are its narration fields (Task 5's
    LLM narrator fills them; template-only rows may still be `None`, which
    is fine — `FeedItemOut.narration`/`recommended_action` are optional).
  - `app.models.finding.Finding` (`kind=TREND`, `closed_at IS NULL`) for
    forecast items — a trend finding NOT yet materialized into an Alert
    (`app.engine.alerts._materialize_new_alerts` links `Alert.finding_id`,
    a unique FK, so "has an Alert row" and "already processed" are the same
    fact regardless of that Alert's own status — see that module's
    docstring). Dedup here mirrors that exact `outerjoin ... WHERE
    Alert.id IS NULL` shape.
  - `app.models.fleet.Equipment`/`MonitoringPoint` for the equipment label
    + `BuildingSystem` (joined in for context/evidence).
  - `app.models.workorder.WorkOrder`/`Assignee`/`Discipline` for `mywork`
    work items ("open" = `status != DONE`, mirroring
    `app.situation.scope._mywork_branch_ids`).

`SYSTEM_LABEL_HE` is a small local constant (not imported from
`app.situation.rail`, a sibling task's module) — this project's documented
per-module duplication convention (see `app.situation.scope`'s docstring
re: `_scoped_branch`, and `app.api.workplan`'s "this module doesn't import
those modules' private helpers"). The 4 Hebrew strings are verbatim-pinned
to `frontend/src/overview/band.ts`'s `SYSTEM_LABEL` and must never drift.
"""

from __future__ import annotations

from datetime import UTC, datetime, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.situation_models import ActionRef, EvidenceRef, FeedItemOut, ScopeLevel
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.finding import Finding, FindingKind
from app.models.fleet import Branch, BuildingSystem, Equipment, MonitoringPoint
from app.models.user import Role, User
from app.models.workorder import DISCIPLINE_LABELS, Assignee, WorkOrder, WorkOrderStatus
from app.situation.scope import Scope

# Verbatim-pinned to frontend/src/overview/band.ts's SYSTEM_LABEL — do not
# re-derive elsewhere (this is this module's own copy, per the
# per-module-duplication convention documented above).
SYSTEM_LABEL_HE: dict[BuildingSystem, str] = {
    BuildingSystem.HVAC: "מיזוג אוויר",
    BuildingSystem.ELECTRICAL: "לוח חשמל ואיכות רשת",
    BuildingSystem.UPS: "UPS וחשמל חירום",
    BuildingSystem.ENVIRONMENT: "סביבה, מים ותאורה",
}

_FORECAST_PARAM_LABEL: dict[str, str] = {
    "vibration_rms": "רעידות",
    "ups_impedance": "עכבת סוללות UPS",
    "panel_temp": "טמפרטורת לוח חשמל",
}
_FORECAST_PARAM_LABEL_DEFAULT = "המדד"

_OPEN_ALERT_STATUSES = (AlertStatus.OPEN, AlertStatus.SERVICE_CALL_CREATED)

# Rank tiers for the leaf (branch/equipment) feed: critical alert > forecast
# (sorted internally by soonest ETA) > warning alert > info alert. The
# mywork feed reuses _RANK_CRITICAL (criticals first) and its own
# _RANK_WORK (everything else, sorted internally by window start).
_RANK_CRITICAL = 0
_RANK_FORECAST = 1
_RANK_WARNING = 2
_RANK_INFO = 3
_RANK_WORK = 1

_SEVERITY_RANK: dict[AlertSeverity, int] = {
    AlertSeverity.CRITICAL: _RANK_CRITICAL,
    AlertSeverity.WARNING: _RANK_WARNING,
    AlertSeverity.INFO: _RANK_INFO,
}


def _num(value: Any) -> str:
    """Render a number Hebrew-report-style: integers bare, else 2 decimals, no trailing zeros.

    Local copy of `app.llm.provider._num`'s formatting rule (small, private,
    duplicated per this project's module-local-helper convention).
    """
    try:
        f = float(value)
    except (TypeError, ValueError):
        return str(value)
    if f == int(f):
        return str(int(f))
    return f"{f:.2f}".rstrip("0").rstrip(".")


def _eta_datetime(details: dict[str, Any]) -> datetime | None:
    """The trend finding's display ETA: `eta_simulated_iso` (warp display) if
    present, else the real `eta_iso`. `None` if neither parses.
    """
    iso = details.get("eta_simulated_iso") or details.get("eta_iso")
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(str(iso))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def _eta_label_from_dt(eta_dt: datetime, now: datetime) -> str:
    """`בעוד ~<N> ימים` — whole-day rounding, never a raw timestamp (Task 3 spec)."""
    days = max(1, round((eta_dt - now).total_seconds() / 86400.0))
    return f"בעוד ~{days} ימים"


def _confidence(details: dict[str, Any]) -> float | None:
    """The trend fit's R², clamped to 0..1 for display. The forecaster only
    opens a trend finding once R² clears its own floor, so a value here is
    always meaningful — but clamp anyway rather than trust a stored float,
    since this reaches the UI as a percentage and a value outside the range
    would render as nonsense rather than fail loudly."""
    raw = details.get("confidence")
    if raw is None:
        return None
    try:
        return max(0.0, min(1.0, float(raw)))
    except (TypeError, ValueError):
        return None


def _forecast_title(equipment_label: str) -> str:
    return f"עליית מגמה ב{equipment_label}"


def _forecast_narration(parameter: str, slope_per_hour: Any) -> str:
    label = _FORECAST_PARAM_LABEL.get(parameter, _FORECAST_PARAM_LABEL_DEFAULT)
    slope_str = _num(slope_per_hour) if slope_per_hour is not None else "0"
    return f"{label} עולה בקצב של כ-{slope_str} ליחידה לשעה, מתקרב לסף הקריטי."


async def _fetch_open_alerts(
    db: AsyncSession, branch_ids: list[int], equipment_id: int | None
) -> list[tuple[Alert, str, BuildingSystem]]:
    """Open (OPEN|SERVICE_CALL_CREATED) alerts on `branch_ids`, optionally
    narrowed to one equipment; carries each row's equipment label + system.
    """
    if not branch_ids:
        return []
    stmt = (
        select(Alert, Equipment.label, Equipment.system)
        .join(Equipment, Alert.equipment_id == Equipment.id)
        .where(Alert.branch_id.in_(branch_ids), Alert.status.in_(_OPEN_ALERT_STATUSES))
    )
    if equipment_id is not None:
        stmt = stmt.where(Alert.equipment_id == equipment_id)
    return [(a, label, system) for a, label, system in (await db.execute(stmt)).all()]


async def _fetch_open_trend_findings(
    db: AsyncSession, branch_ids: list[int], equipment_id: int | None
) -> list[tuple[Finding, str, BuildingSystem, int]]:
    """Open trend findings on `branch_ids` NOT yet materialized into an Alert
    (`outerjoin ... WHERE Alert.id IS NULL`, mirroring
    `app.engine.alerts._materialize_new_alerts`'s own dedup query shape),
    optionally narrowed to one equipment; carries each row's equipment
    label + system + branch id.
    """
    if not branch_ids:
        return []
    stmt = (
        select(Finding, Equipment.label, Equipment.system, Equipment.branch_id)
        .join(MonitoringPoint, Finding.monitoring_point_id == MonitoringPoint.id)
        .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
        .outerjoin(Alert, Alert.finding_id == Finding.id)
        .where(
            Finding.kind == FindingKind.TREND,
            Finding.closed_at.is_(None),
            Alert.id.is_(None),
            Equipment.branch_id.in_(branch_ids),
        )
    )
    if equipment_id is not None:
        stmt = stmt.where(Equipment.id == equipment_id)
    return [
        (f, label, system, branch_id)
        for f, label, system, branch_id in (await db.execute(stmt)).all()
    ]


def _alert_item(alert: Alert, equipment_label: str, system: BuildingSystem) -> FeedItemOut:
    primary_action = None
    if alert.status == AlertStatus.OPEN:
        primary_action = ActionRef(
            kind="service_call",
            label="פתח קריאת שירות",
            alert_id=alert.id,
            branch_id=alert.branch_id,
        )
    return FeedItemOut(
        id=f"alert:{alert.id}",
        kind="alert",
        severity=alert.severity.value,
        title=alert.title,
        context=f"{SYSTEM_LABEL_HE[system]} · {equipment_label}",
        narration=alert.explanation,
        recommended_action=alert.recommended_action,
        eta_label=None,
        value_ils=None,
        score=None,
        band=None,
        target_scope=None,
        evidence=EvidenceRef(branch_id=alert.branch_id, system=system.value),
        primary_action=primary_action,
    )


def _forecast_item(
    finding: Finding,
    equipment_label: str,
    system: BuildingSystem,
    branch_id: int,
    now: datetime,
) -> tuple[FeedItemOut, datetime | None]:
    details = finding.details or {}
    parameter = str(details.get("parameter", ""))
    eta_dt = _eta_datetime(details)
    eta_label = _eta_label_from_dt(eta_dt, now) if eta_dt is not None else None
    item = FeedItemOut(
        id=f"forecast:{finding.id}",
        kind="forecast",
        severity="critical",
        title=_forecast_title(equipment_label),
        context=f"{SYSTEM_LABEL_HE[system]} · {equipment_label}",
        narration=_forecast_narration(parameter, details.get("slope_per_hour")),
        recommended_action="תזמן טיפול מונע",
        eta_label=eta_label,
        confidence=_confidence(details),
        value_ils=None,
        score=None,
        band=None,
        target_scope=None,
        evidence=EvidenceRef(branch_id=branch_id, system=system.value),
        primary_action=ActionRef(kind="service_call", label="פתח קריאת שירות", branch_id=branch_id),
    )
    return item, eta_dt


async def _leaf_alert_forecast_feed(
    db: AsyncSession, branch_ids: list[int], equipment_id: int | None
) -> list[FeedItemOut]:
    now = datetime.now(UTC)
    ranked: list[tuple[tuple[int, float, str], FeedItemOut]] = []

    for alert, eq_label, system in await _fetch_open_alerts(db, branch_ids, equipment_id):
        item = _alert_item(alert, eq_label, system)
        rank = _SEVERITY_RANK.get(alert.severity, _RANK_INFO)
        ranked.append(((rank, 0.0, item.id), item))

    for finding, eq_label, system, eq_branch_id in await _fetch_open_trend_findings(
        db, branch_ids, equipment_id
    ):
        item, eta_dt = _forecast_item(finding, eq_label, system, eq_branch_id, now)
        secondary = eta_dt.timestamp() if eta_dt is not None else float("inf")
        ranked.append(((_RANK_FORECAST, secondary, item.id), item))

    ranked.sort(key=lambda pair: pair[0])
    return [item for _, item in ranked]


def _time_seconds(t: time) -> int:
    return t.hour * 3600 + t.minute * 60 + t.second


def _work_item(wo: WorkOrder, assignee_name: str, branch_name: str) -> FeedItemOut:
    return FeedItemOut(
        id=f"work:{wo.id}",
        kind="alert",
        severity="info",
        title=f"{DISCIPLINE_LABELS[wo.discipline]} — {branch_name}",
        context=f"{wo.window_start:%H:%M}–{wo.window_end:%H:%M} · {assignee_name}",
        narration=None,
        recommended_action=None,
        eta_label=None,
        value_ils=None,
        score=None,
        band=None,
        target_scope=None,
        evidence=None,
        primary_action=ActionRef(kind="work_order", label="פתח קריאה", branch_id=wo.branch_id),
    )


async def _mywork_feed(db: AsyncSession, branch_ids: list[int], user: User) -> list[FeedItemOut]:
    """The technician's own open WorkOrders, interleaved with open CRITICAL
    alerts on those same branches. Criticals first, then work by window
    start (Task 3 spec); "own" is enforced by `Assignee.user_id == user.id`
    (branch inclusion alone is not enough — another technician can share a
    branch, see the exclusion test).
    """
    ranked: list[tuple[tuple[int, float, str], FeedItemOut]] = []
    if not branch_ids:
        return []

    work_stmt = (
        select(WorkOrder, Assignee.name, Branch.name)
        .join(Assignee, WorkOrder.assignee_id == Assignee.id)
        .join(Branch, WorkOrder.branch_id == Branch.id)
        .where(
            Assignee.user_id == user.id,
            WorkOrder.branch_id.in_(branch_ids),
            WorkOrder.status != WorkOrderStatus.DONE,
        )
    )
    for wo, assignee_name, branch_name in (await db.execute(work_stmt)).all():
        item = _work_item(wo, assignee_name, branch_name)
        ranked.append(((_RANK_WORK, float(_time_seconds(wo.window_start)), item.id), item))

    for alert, eq_label, system in await _fetch_open_alerts(db, branch_ids, None):
        if alert.severity != AlertSeverity.CRITICAL:
            continue
        item = _alert_item(alert, eq_label, system)
        ranked.append(((_RANK_CRITICAL, 0.0, item.id), item))

    ranked.sort(key=lambda pair: pair[0])
    return [item for _, item in ranked]


async def build_leaf_feed(
    db: AsyncSession, scope: Scope, branch_ids: list[int], user: User
) -> list[FeedItemOut]:
    """The concrete feed for `branch`/`equipment`/`mywork` scope (Task 3).

    Executive read-only (Global Constraints): every item's `primary_action`
    is cleared, regardless of scope level — the verdict/feed content itself
    is still served, only the action affordance is stripped.
    """
    if scope.level is ScopeLevel.MYWORK:
        items = await _mywork_feed(db, branch_ids, user)
    else:
        equipment_id = scope.equipment_id if scope.level is ScopeLevel.EQUIPMENT else None
        items = await _leaf_alert_forecast_feed(db, branch_ids, equipment_id)

    if user.role == Role.EXECUTIVE:
        items = [item.model_copy(update={"primary_action": None}) for item in items]
    return items


async def branch_top_issue(db: AsyncSession, branch_id: int) -> str | None:
    """The single worst open-issue label for `branch_id` (Task 3/Task 4
    shared helper): critical alert title > soonest-ETA trend forecast
    phrase > warning alert title > `None` for a healthy branch.
    """
    critical_stmt = (
        select(Alert.title)
        .where(
            Alert.branch_id == branch_id,
            Alert.severity == AlertSeverity.CRITICAL,
            Alert.status.in_(_OPEN_ALERT_STATUSES),
        )
        .order_by(Alert.id)
        .limit(1)
    )
    critical_title = (await db.execute(critical_stmt)).scalar_one_or_none()
    if critical_title:
        return str(critical_title)

    now = datetime.now(UTC)
    best: tuple[datetime, str] | None = None
    for finding, eq_label, _system, _branch_id in await _fetch_open_trend_findings(
        db, [branch_id], None
    ):
        eta_dt = _eta_datetime(finding.details or {})
        if eta_dt is None:
            continue
        phrase = f"{_forecast_title(eq_label)} — {_eta_label_from_dt(eta_dt, now)}"
        if best is None or eta_dt < best[0]:
            best = (eta_dt, phrase)
    if best is not None:
        return best[1]

    warning_stmt = (
        select(Alert.title)
        .where(
            Alert.branch_id == branch_id,
            Alert.severity == AlertSeverity.WARNING,
            Alert.status.in_(_OPEN_ALERT_STATUSES),
        )
        .order_by(Alert.id)
        .limit(1)
    )
    warning_title = (await db.execute(warning_stmt)).scalar_one_or_none()
    return str(warning_title) if warning_title else None
