"""Deterministic Hebrew verdict summarizer (Plan 10 Task 2). NO LLM.

`build_verdict` composes the scope's rolled-up score/band (reusing the
frozen `app.scoring.health` engine, never re-deriving band thresholds) with
a plain-language Hebrew sentence naming the single most urgent thing in the
scope, by template — the same "compose from data, never generate free text"
discipline `app.llm.provider`'s `TemplateNarrator` already uses elsewhere in
this codebase (Global Constraints: "deterministic verdict summarizer — no
new LLM dependency").

**Top-issue ranking (leaf scopes: branch/equipment), most to least urgent:**
  1. an open CRITICAL alert (`status != closed` — an alert with an already-
     created service call is still an open problem, mirrors
     `app.api.alerts`'s own `.in_((OPEN, SERVICE_CALL_CREATED))` "active
     alerts" filter, not `overview.py`'s stricter `status == OPEN` feed
     slice).
  2. the open TREND `Finding` with the soonest ETA (`details["eta_iso"]`,
     or `details["eta_simulated_iso"]` when a warp scenario is active —
     display-correct per `app.engine.forecast`'s own convention).
  3. an open WARNING alert.
  4. none of the above -> the scope is healthy.
Ties are broken by earliest `opened_at` (the most established, least-fresh
problem leads) / soonest ETA for findings — both deterministic, no
randomness.

**Aggregate scopes (region/national/mywork)** skip the per-issue ranking
entirely and report the fleet-level rollup instead (matches the approved
`mock-national.html` tone): "`<N>` סניפים דורשים טיפול, `<K>` מהם קריטיים"
where N/K are counted directly off `branch_scores`' bands, never off a
single named issue.

**Tail clause** (leaf sentences only, matches `mock-branch.html`'s "בנוסף
עומס יתר... קריאת שירות אחת כבר פתוחה" — simplified here to the
deterministic count form the task brief specifies): secondary open warnings
(excluding the one already named as the headline, if any) and already-open
service-call `WorkOrder`s (`type=ai`, linked to an alert, not yet done) —
the "קריאת שירות אחת כבר פתוחה" concept from the mock, i.e. problems that
already have action underway, not unaddressed ones.
"""

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.situation_models import KpiOut, VerdictOut
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.finding import Finding, FindingKind
from app.models.fleet import Branch, BranchSize, Equipment, MonitoringPoint
from app.models.reading import Reading
from app.models.score_snapshot import ScoreSnapshot
from app.models.user import User
from app.models.workorder import WorkOrder, WorkOrderStatus, WorkOrderType
from app.scoring.health import BranchScore, band, branch_scores, national_score
from app.scoring.savings import IL_TZ, monthly_savings, monthly_savings_breakdown
from app.situation.scope import Scope, ScopeLevel

_LEAF_LEVELS = {ScopeLevel.BRANCH, ScopeLevel.EQUIPMENT}

# `AlertStatus`es that still represent an "active" problem for ranking/
# counting purposes — mirrors `app.api.alerts`'s own list-endpoint default
# (a service call already being underway doesn't make the underlying issue
# any less real), NOT `overview.py`'s stricter `status == OPEN` recent-feed
# slice.
_OPEN_ALERT_STATUSES = (AlertStatus.OPEN, AlertStatus.SERVICE_CALL_CREATED)

_SIZE_LABEL_HE: dict[BranchSize, str] = {
    BranchSize.SMALL: "קטן",
    BranchSize.MEDIUM: "בינוני",
    BranchSize.LARGE: "גדול",
}


# --- score/band + trend delta -------------------------------------------------


async def _branch_sizes(db: AsyncSession, branch_ids: list[int]) -> dict[int, BranchSize]:
    if not branch_ids:
        return {}
    rows = (
        await db.execute(select(Branch.id, Branch.size).where(Branch.id.in_(branch_ids)))
    ).all()
    return {bid: size for bid, size in rows}


async def _score_band(
    db: AsyncSession, scope: Scope, branch_ids: list[int]
) -> tuple[float, str]:
    if scope.level in _LEAF_LEVELS:
        if not branch_ids:
            return 100.0, band(100.0)
        bid = branch_ids[0]
        scores = await branch_scores(db, [bid])
        bs = scores.get(bid)
        if bs is None:
            return 100.0, band(100.0)
        return bs.score, bs.band

    scores = await branch_scores(db, branch_ids)
    sizes = await _branch_sizes(db, branch_ids)
    score = national_score(scores, sizes)
    return score, band(score)


async def _prior_snapshots(
    db: AsyncSession, branch_ids: list[int], today
) -> dict[int, float]:
    """Each in-scope branch's most recent `ScoreSnapshot` strictly before `today`."""
    if not branch_ids:
        return {}
    ranked = (
        select(
            ScoreSnapshot.branch_id,
            ScoreSnapshot.score,
            func.row_number()
            .over(partition_by=ScoreSnapshot.branch_id, order_by=ScoreSnapshot.ts.desc())
            .label("rn"),
        )
        .where(ScoreSnapshot.branch_id.in_(branch_ids), ScoreSnapshot.ts < today)
        .subquery()
    )
    rows = (
        await db.execute(select(ranked.c.branch_id, ranked.c.score).where(ranked.c.rn == 1))
    ).all()
    return {bid: score for bid, score in rows}


async def _trend(
    db: AsyncSession, scope: Scope, branch_ids: list[int], current_score: float, today
) -> tuple[float | None, str]:
    prior = await _prior_snapshots(db, branch_ids, today)
    if not prior:
        return None, "יציב"

    if scope.level in _LEAF_LEVELS:
        bid = branch_ids[0] if branch_ids else None
        if bid is None or bid not in prior:
            return None, "יציב"
        prev = prior[bid]
    else:
        sizes = await _branch_sizes(db, list(prior.keys()))
        prev_scores = {
            bid: BranchScore(score=s, band=band(s), systems={}) for bid, s in prior.items()
        }
        prev = national_score(prev_scores, sizes)

    delta = round(current_score - prev, 1)
    if delta > 0:
        return delta, "עלה ▴"
    if delta < 0:
        return delta, f"ירד מ‑{prev:.0f} ▾"
    return delta, "יציב"


# --- title ---------------------------------------------------------------------


async def _title(db: AsyncSession, scope: Scope) -> str:
    if scope.level is ScopeLevel.BRANCH:
        branch = await db.get(Branch, scope.branch_id)
        return branch.name if branch is not None else ""
    if scope.level is ScopeLevel.EQUIPMENT:
        equipment = await db.get(Equipment, scope.equipment_id)
        return equipment.label if equipment is not None else ""
    if scope.level is ScopeLevel.REGION:
        return scope.region or ""
    if scope.level is ScopeLevel.NATIONAL:
        return "הצי הארצי"
    return "העבודות שלי"  # mywork


# --- leaf sentence (branch/equipment) -------------------------------------------


def _eta_days(details: dict, now: datetime) -> int:
    """Whole days from `now` to the finding's ETA — never a raw timestamp
    (Global Constraints). `eta_simulated_iso` (warp display time) wins over
    the real `eta_iso` when present, per `app.engine.forecast`'s own
    display convention.
    """
    raw = details.get("eta_simulated_iso") or details.get("eta_iso")
    if not raw:
        return 0
    eta = datetime.fromisoformat(raw)
    if eta.tzinfo is None:
        eta = eta.replace(tzinfo=UTC)
    return max(0, round((eta - now).total_seconds() / 86400))


def _finding_eta_seconds(finding: Finding, now: datetime) -> float:
    raw = finding.details.get("eta_simulated_iso") or finding.details.get("eta_iso")
    if not raw:
        return float("inf")
    eta = datetime.fromisoformat(raw)
    if eta.tzinfo is None:
        eta = eta.replace(tzinfo=UTC)
    return (eta - now).total_seconds()


async def _top_open_alert(
    db: AsyncSession,
    branch_ids: list[int],
    equipment_id: int | None,
    severity: AlertSeverity,
) -> Alert | None:
    stmt = (
        select(Alert)
        .where(
            Alert.branch_id.in_(branch_ids),
            Alert.severity == severity,
            Alert.status.in_(_OPEN_ALERT_STATUSES),
        )
        .order_by(Alert.opened_at.asc())
        .limit(1)
    )
    if equipment_id is not None:
        stmt = stmt.where(Alert.equipment_id == equipment_id)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _top_trend_finding(
    db: AsyncSession, branch_ids: list[int], equipment_id: int | None, now: datetime
) -> tuple[Finding, Equipment] | None:
    stmt = (
        select(Finding, Equipment)
        .select_from(Finding)
        .join(MonitoringPoint, Finding.monitoring_point_id == MonitoringPoint.id)
        .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
        .where(
            Finding.kind == FindingKind.TREND,
            Finding.closed_at.is_(None),
            Equipment.branch_id.in_(branch_ids),
        )
    )
    if equipment_id is not None:
        stmt = stmt.where(Equipment.id == equipment_id)
    rows = (await db.execute(stmt)).all()
    if not rows:
        return None
    best = min(rows, key=lambda r: _finding_eta_seconds(r[0], now))
    return best[0], best[1]


async def _count_open_severity(
    db: AsyncSession,
    branch_ids: list[int],
    equipment_id: int | None,
    severity: AlertSeverity,
    *,
    exclude_id: int | None,
) -> int:
    stmt = select(func.count(Alert.id)).where(
        Alert.branch_id.in_(branch_ids),
        Alert.severity == severity,
        Alert.status.in_(_OPEN_ALERT_STATUSES),
    )
    if equipment_id is not None:
        stmt = stmt.where(Alert.equipment_id == equipment_id)
    if exclude_id is not None:
        stmt = stmt.where(Alert.id != exclude_id)
    return (await db.execute(stmt)).scalar_one()


async def _count_open_service_calls(
    db: AsyncSession, branch_ids: list[int], equipment_id: int | None
) -> int:
    """Already-open service-call `WorkOrder`s (`type=ai`, alert-linked, not
    done) — the "קריאת שירות אחת כבר פתוחה" concept from `mock-branch.html`.
    """
    stmt = select(func.count(WorkOrder.id)).where(
        WorkOrder.branch_id.in_(branch_ids),
        WorkOrder.type == WorkOrderType.AI,
        WorkOrder.alert_id.is_not(None),
        WorkOrder.status != WorkOrderStatus.DONE,
    )
    if equipment_id is not None:
        stmt = stmt.join(Alert, WorkOrder.alert_id == Alert.id).where(
            Alert.equipment_id == equipment_id
        )
    return (await db.execute(stmt)).scalar_one()


async def _tail_clause(
    db: AsyncSession,
    branch_ids: list[int],
    equipment_id: int | None,
    *,
    exclude_warning_id: int | None,
) -> str:
    warn_count = await _count_open_severity(
        db, branch_ids, equipment_id, AlertSeverity.WARNING, exclude_id=exclude_warning_id
    )
    calls_count = await _count_open_service_calls(db, branch_ids, equipment_id)
    clauses = []
    if warn_count > 0:
        clauses.append(f"{warn_count} אזהרות")
    if calls_count > 0:
        clauses.append(f"{calls_count} קריאות פתוחות")
    if not clauses:
        return ""
    return "בנוסף " + "; ".join(clauses) + "."


async def _leaf_sentence(
    db: AsyncSession, scope: Scope, branch_ids: list[int], title: str, now: datetime
) -> str:
    if not branch_ids:
        return f"{title} תקין."
    equipment_id = scope.equipment_id if scope.level is ScopeLevel.EQUIPMENT else None

    exclude_warning_id: int | None = None
    critical = await _top_open_alert(db, branch_ids, equipment_id, AlertSeverity.CRITICAL)
    if critical is not None:
        primary = f"הבעיה הדחופה: {critical.title}."
    else:
        trend = await _top_trend_finding(db, branch_ids, equipment_id, now)
        if trend is not None:
            finding, equipment = trend
            days = _eta_days(finding.details, now)
            primary = f"הבעיה הדחופה: כשל צפוי ב{equipment.label} בעוד ~{days} ימים."
        else:
            warning = await _top_open_alert(db, branch_ids, equipment_id, AlertSeverity.WARNING)
            if warning is None:
                return f"{title} תקין."
            primary = f"הבעיה הדחופה: {warning.title}."
            exclude_warning_id = warning.id

    tail = await _tail_clause(
        db, branch_ids, equipment_id, exclude_warning_id=exclude_warning_id
    )
    return f"{primary} {tail}" if tail else primary


# --- aggregate sentence (region/national/mywork) --------------------------------


async def _aggregate_sentence(db: AsyncSession, branch_ids: list[int], title: str) -> str:
    if not branch_ids:
        return f"{title} תקין."
    scores = await branch_scores(db, branch_ids)
    needs_attention = sum(1 for bs in scores.values() if bs.band != "green")
    critical = sum(1 for bs in scores.values() if bs.band == "red")
    if needs_attention == 0:
        return f"{title} תקין."
    return f"{needs_attention} סניפים דורשים טיפול, {critical} מהם קריטיים."


# --- meta ------------------------------------------------------------------------


def _format_updated(ts: datetime | None) -> str:
    if ts is None:
        return "אין נתונים"
    return ts.astimezone(IL_TZ).strftime("%H:%M")


async def _leaf_meta(db: AsyncSession, branch_ids: list[int]) -> dict[str, str]:
    if not branch_ids:
        return {}
    bid = branch_ids[0]
    branch = await db.get(Branch, bid)
    if branch is None:
        return {}

    points = (
        await db.execute(
            select(func.count(MonitoringPoint.id))
            .select_from(MonitoringPoint)
            .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
            .where(Equipment.branch_id == bid)
        )
    ).scalar_one()

    last_reading_ts = (
        await db.execute(
            select(func.max(Reading.ts))
            .select_from(Reading)
            .join(MonitoringPoint, Reading.point_id == MonitoringPoint.id)
            .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
            .where(Equipment.branch_id == bid)
        )
    ).scalar_one()

    return {
        "גודל": _SIZE_LABEL_HE[branch.size],
        "נקודות ניטור": str(points),
        "מקוון": "כן" if branch.gateway_online else "לא",
        "עודכן": _format_updated(last_reading_ts),
    }


async def _aggregate_meta(db: AsyncSession, branch_ids: list[int]) -> dict[str, str]:
    if not branch_ids:
        return {"סניפים": "0", "אזורים": "0", "שערים מקוונים": "0/0"}
    rows = (
        await db.execute(
            select(Branch.region, Branch.gateway_online).where(Branch.id.in_(branch_ids))
        )
    ).all()
    regions = {region for region, _ in rows}
    online = sum(1 for _, gateway_online in rows if gateway_online)
    total = len(rows)
    return {
        "סניפים": str(total),
        "אזורים": str(len(regions)),
        "שערים מקוונים": f"{online}/{total}",
    }


# --- kpis ------------------------------------------------------------------------


async def _leaf_kpis(db: AsyncSession, branch_ids: list[int]) -> list[KpiOut]:
    """Leaf (branch/equipment) KPI stat row, off the branch's OWN
    `branch_scores` counts (scoped to `branch_ids` — a single branch): open
    criticals (red), open warnings (orange), and how many of the 4 building
    systems currently carry any open finding (neutral). Fills the otherwise-
    thin branch banner without a new query shape.
    """
    if not branch_ids:
        return []
    bid = branch_ids[0]
    scores = await branch_scores(db, [bid])
    bs = scores.get(bid)
    if bs is None:
        return []
    open_critical = sum(s.open_critical for s in bs.systems.values())
    open_warning = sum(s.open_warning for s in bs.systems.values())
    systems_affected = sum(
        1
        for s in bs.systems.values()
        if s.open_critical or s.open_warning or s.open_trend
    )
    return [
        KpiOut(label="קריטי פתוח", value=str(open_critical), tone="red"),
        KpiOut(label="אזהרות", value=str(open_warning), tone="orange"),
        KpiOut(label="מערכות מושפעות", value=str(systems_affected), tone="neutral"),
    ]


# The three incident classes the avoided-cost model sums, in the order they are
# shown. Hebrew labels match the model's own class names in
# `app.scoring.savings` (maintenance / energy / prevented_damage).
_SAVINGS_CLASS_LABEL_HE: dict[str, str] = {
    "maintenance": "אחזקה",
    "energy": "אנרגיה",
    "prevented_damage": "נזק שנמנע",
}


def _savings_detail(breakdown: dict[str, int]) -> str | None:
    """The savings figure's method, as one line naming each contributing
    class and its amount — e.g. `אחזקה ₪4,200 · אנרגיה ₪900 · נזק שנמנע ₪7,500`.

    Returns `None` when nothing was realized this month: a breakdown of three
    zeros explains nothing and would be noise under a `₪0` stat.
    """
    parts = [
        f"{_SAVINGS_CLASS_LABEL_HE.get(cls, cls)} ₪{amount:,}"
        for cls, amount in breakdown.items()
        if amount > 0
    ]
    return " · ".join(parts) if parts else None


async def _kpis(db: AsyncSession, branch_ids: list[int], now: datetime) -> list[KpiOut]:
    scores = await branch_scores(db, branch_ids) if branch_ids else {}
    open_critical = 0
    open_warning = 0
    for bs in scores.values():
        for sys_score in bs.systems.values():
            open_critical += sys_score.open_critical
            open_warning += sys_score.open_warning

    savings = await monthly_savings(db, branch_ids=branch_ids, now=now)
    breakdown = await monthly_savings_breakdown(db, branch_ids=branch_ids, now=now)

    return [
        KpiOut(label="קריטי פתוח", value=str(open_critical), tone="red"),
        KpiOut(label="אזהרות", value=str(open_warning), tone="orange"),
        KpiOut(
            label="חיסכון החודש",
            value=f"₪{savings:,}",
            tone="neutral",
            detail=_savings_detail(breakdown),
        ),
    ]


# --- entry point -------------------------------------------------------------------


async def build_verdict(
    db: AsyncSession, scope: Scope, branch_ids: list[int], user: User
) -> VerdictOut:
    """The scope's verdict card: rolled-up score/band, a deterministic
    Hebrew top-issue sentence, trend delta vs. yesterday's `ScoreSnapshot`,
    compact meta, and (aggregate scopes only) the KPI stat row.

    `now`/`today` are read from the wall clock exactly like every other
    read-path in this codebase (`app.api.overview.get_overview`,
    `app.api.branch_detail.get_branch_charts`) — there is no injectable
    clock helper in this repo to reuse.
    """
    now = datetime.now(UTC)
    today = now.astimezone(IL_TZ).date()

    title = await _title(db, scope)
    score, current_band = await _score_band(db, scope, branch_ids)
    trend_delta, trend_label = await _trend(db, scope, branch_ids, score, today)

    if scope.level in _LEAF_LEVELS:
        sentence = await _leaf_sentence(db, scope, branch_ids, title, now)
        meta = await _leaf_meta(db, branch_ids)
        kpis = await _leaf_kpis(db, branch_ids)
    else:
        sentence = await _aggregate_sentence(db, branch_ids, title)
        meta = await _aggregate_meta(db, branch_ids)
        kpis = await _kpis(db, branch_ids, now)

    return VerdictOut(
        title=title,
        score=score,
        band=current_band,
        trend_delta=trend_delta,
        trend_label=trend_label,
        sentence=sentence,
        meta=meta,
        kpis=kpis,
    )
