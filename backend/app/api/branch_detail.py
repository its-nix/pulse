"""Branch summary + charts API (Plan 4 Task 1, PRD §4.1-§4.2).

Scope guard mirrors `branches.py`'s points endpoint: a single query with a
region predicate, 404 for both nonexistent and out-of-scope branch ids (no
information leak about which reason applies).
"""

import itertools
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.api.rbac import region_filter
from app.core.db import get_db
from app.models.fleet import Branch, BranchSize, Equipment, MonitoringPoint
from app.models.reading import Reading
from app.models.user import User
from app.scoring.health import branch_scores

router = APIRouter(prefix="/api")

# PRD §4.2 amps mapping (Global Constraints): per-phase nominal amps by branch size.
_PHASE_NOMINAL_AMPS: dict[BranchSize, int] = {
    BranchSize.SMALL: 80,
    BranchSize.MEDIUM: 125,
    BranchSize.LARGE: 160,
}

# Band -> Hebrew system-note mapping (spec verbatim).
_BAND_NOTES: dict[str, str] = {
    "green": "תקין",
    "orange": "במעקב",
    "red": "דורש טיפול",
}

_VIBRATION_WINDOW = timedelta(days=14)
_IMPEDANCE_WINDOW = timedelta(days=180)
_DEFAULT_UPS_BASELINE = 8.0

_PHASE_PARAMS = ("phase_load_l1", "phase_load_l2", "phase_load_l3")

_VIBRATION_SQL = text(
    """
    SELECT rh.point_id, eq.label AS equipment_label, eq.baseline AS baseline,
           rh.bucket, rh.avg_value
    FROM readings_hourly rh
    JOIN monitoring_points mp ON mp.id = rh.point_id
    JOIN equipment eq ON eq.id = mp.equipment_id
    WHERE eq.branch_id = :branch_id
      AND mp.parameter = 'vibration_rms'
      AND rh.bucket >= :window_start
    ORDER BY rh.point_id, rh.bucket
    """
)

_IMPEDANCE_SQL = text(
    """
    SELECT rd.point_id, eq.label AS equipment_label, eq.baseline AS baseline,
           to_char(rd.bucket, 'YYYY-MM') AS month, avg(rd.avg_value) AS value
    FROM readings_daily rd
    JOIN monitoring_points mp ON mp.id = rd.point_id
    JOIN equipment eq ON eq.id = mp.equipment_id
    WHERE eq.branch_id = :branch_id
      AND mp.parameter = 'ups_impedance'
      AND rd.bucket >= :window_start
    GROUP BY rd.point_id, eq.label, eq.baseline, month
    ORDER BY rd.point_id, month
    """
)


class BranchOut(BaseModel):
    id: int
    name: str
    region: str
    size: str
    gateway_online: bool
    address: str


class SystemHealthOut(BaseModel):
    score: float
    band: str
    open_critical: int
    open_warning: int
    open_trend: int


class HealthOut(BaseModel):
    score: float
    band: str
    systems: dict[str, SystemHealthOut]


class MetaOut(BaseModel):
    points: int
    phase_nominal_amps: int
    last_reading_ts: datetime | None


class BranchSummaryOut(BaseModel):
    branch: BranchOut
    health: HealthOut
    meta: MetaOut
    system_notes: dict[str, str]


class VibrationPointOut(BaseModel):
    bucket: datetime
    value: float


class VibrationSeriesOut(BaseModel):
    equipment_label: str
    warp_factor: float | None = None
    points: list[VibrationPointOut]


class ImpedancePointOut(BaseModel):
    month: str
    value: float


class ImpedanceSeriesOut(BaseModel):
    equipment_label: str
    baseline: float
    replace_line: float
    warn: bool
    warp_factor: float | None = None
    points: list[ImpedancePointOut]


class PhaseBalanceOut(BaseModel):
    l1: float
    l2: float
    l3: float
    ts: datetime


class BranchChartsOut(BaseModel):
    vibration: list[VibrationSeriesOut]
    ups_impedance: list[ImpedanceSeriesOut]
    phase_balance: PhaseBalanceOut | None


def _warp_factor(baseline: dict | None) -> float | None:
    """`equipment.baseline["warp"]` (Plan 7 demo scenarios), or `None` when untagged.

    Mirrors `app.engine.forecast`'s own `baseline.get("warp")` read — the
    charts payload surfaces the same tag the forecaster uses so the
    frontend can badge a chart the instant its equipment is under an
    active scenario, independent of whether a trend Finding has opened yet.
    """
    warp = (baseline or {}).get("warp")
    return float(warp) if warp is not None else None


async def _scoped_branch(db: AsyncSession, branch_id: int, user: User) -> Branch:
    """Fetch the branch scoped to the caller's region; 404 if missing or out of scope."""
    stmt = select(Branch).where(Branch.id == branch_id)
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(Branch.region == scope)
    branch = (await db.execute(stmt)).scalar_one_or_none()
    if branch is None:
        raise HTTPException(status_code=404, detail="not_found")
    return branch


@router.get("/branches/{branch_id}/summary", response_model=BranchSummaryOut)
async def get_branch_summary(
    branch_id: int,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BranchSummaryOut:
    branch = await _scoped_branch(db, branch_id, user)

    scores = await branch_scores(db, [branch_id])
    bs = scores[branch_id]

    points = (
        await db.execute(
            select(func.count(MonitoringPoint.id))
            .select_from(MonitoringPoint)
            .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
            .where(Equipment.branch_id == branch_id)
        )
    ).scalar_one()

    last_reading_ts = (
        await db.execute(
            select(func.max(Reading.ts))
            .select_from(Reading)
            .join(MonitoringPoint, Reading.point_id == MonitoringPoint.id)
            .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
            .where(Equipment.branch_id == branch_id)
        )
    ).scalar_one()

    systems = {
        system: SystemHealthOut(
            score=sys_score.score,
            band=sys_score.band,
            open_critical=sys_score.open_critical,
            open_warning=sys_score.open_warning,
            open_trend=sys_score.open_trend,
        )
        for system, sys_score in bs.systems.items()
    }
    system_notes = {system: _BAND_NOTES[sys_score.band] for system, sys_score in bs.systems.items()}

    return BranchSummaryOut(
        branch=BranchOut(
            id=branch.id,
            name=branch.name,
            region=branch.region.value,
            size=branch.size.value,
            gateway_online=branch.gateway_online,
            address=branch.address,
        ),
        health=HealthOut(score=bs.score, band=bs.band, systems=systems),
        meta=MetaOut(
            points=points,
            phase_nominal_amps=_PHASE_NOMINAL_AMPS[branch.size],
            last_reading_ts=last_reading_ts,
        ),
        system_notes=system_notes,
    )


@router.get("/branches/{branch_id}/charts", response_model=BranchChartsOut)
async def get_branch_charts(
    branch_id: int,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BranchChartsOut:
    await _scoped_branch(db, branch_id, user)

    now = datetime.now(UTC)

    vib_rows = (
        await db.execute(
            _VIBRATION_SQL,
            {"branch_id": branch_id, "window_start": now - _VIBRATION_WINDOW},
        )
    ).all()
    vibration = []
    for _point_id, group_iter in itertools.groupby(vib_rows, key=lambda r: r.point_id):
        group = list(group_iter)
        vibration.append(
            VibrationSeriesOut(
                equipment_label=group[0].equipment_label,
                warp_factor=_warp_factor(group[0].baseline),
                points=[VibrationPointOut(bucket=r.bucket, value=r.avg_value) for r in group],
            )
        )

    imp_rows = (
        await db.execute(
            _IMPEDANCE_SQL,
            {"branch_id": branch_id, "window_start": now - _IMPEDANCE_WINDOW},
        )
    ).all()
    ups_impedance = []
    for _point_id, group_iter in itertools.groupby(imp_rows, key=lambda r: r.point_id):
        group = list(group_iter)
        baseline_json = group[0].baseline or {}
        baseline = float(baseline_json.get("ups_impedance_baseline", _DEFAULT_UPS_BASELINE))
        replace_line = round(baseline * 1.15, 2)
        points = [ImpedancePointOut(month=r.month, value=r.value) for r in group]
        warn = bool(points) and points[-1].value > replace_line
        ups_impedance.append(
            ImpedanceSeriesOut(
                equipment_label=group[0].equipment_label,
                baseline=baseline,
                replace_line=replace_line,
                warn=warn,
                warp_factor=_warp_factor(baseline_json),
                points=points,
            )
        )

    phase_balance = await _phase_balance(db, branch_id)

    return BranchChartsOut(
        vibration=vibration,
        ups_impedance=ups_impedance,
        phase_balance=phase_balance,
    )


async def _phase_balance(db: AsyncSession, branch_id: int) -> PhaseBalanceOut | None:
    """Latest raw reading per phase_load_l1/2/3 of the branch's first panel."""
    panel_id = (
        await db.execute(
            select(Equipment.id)
            .where(Equipment.branch_id == branch_id, Equipment.kind == "panel")
            .order_by(Equipment.id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if panel_id is None:
        return None

    point_rows = (
        await db.execute(
            select(MonitoringPoint.id, MonitoringPoint.parameter).where(
                MonitoringPoint.equipment_id == panel_id,
                MonitoringPoint.parameter.in_(_PHASE_PARAMS),
            )
        )
    ).all()
    point_ids = [r[0] for r in point_rows]
    param_by_point = {r[0]: r[1] for r in point_rows}
    if not point_ids:
        return None

    latest_rows = (
        await db.execute(
            select(Reading.point_id, Reading.value, Reading.ts)
            .where(Reading.point_id.in_(point_ids))
            .distinct(Reading.point_id)
            .order_by(Reading.point_id, Reading.ts.desc())
        )
    ).all()
    if len(latest_rows) != len(_PHASE_PARAMS):
        return None

    by_param = {param_by_point[r.point_id]: (r.value, r.ts) for r in latest_rows}
    ts = max(v[1] for v in by_param.values())
    return PhaseBalanceOut(
        l1=by_param["phase_load_l1"][0],
        l2=by_param["phase_load_l2"][0],
        l3=by_param["phase_load_l3"][0],
        ts=ts,
    )
