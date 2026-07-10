"""Branch/system health scoring engine (Plan 3 §9.1, frozen weights)."""

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.finding import Finding, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint

SYSTEM_WEIGHTS: dict[BuildingSystem, float] = {
    BuildingSystem.HVAC: 0.35,
    BuildingSystem.ELECTRICAL: 0.25,
    BuildingSystem.UPS: 0.25,
    BuildingSystem.ENVIRONMENT: 0.15,
}

SIZE_WEIGHTS: dict[BranchSize, int] = {
    BranchSize.SMALL: 1,
    BranchSize.MEDIUM: 2,
    BranchSize.LARGE: 3,
}

DEDUCTIONS: dict[FindingSeverity, int] = {
    FindingSeverity.CRITICAL: 30,
    FindingSeverity.WARNING: 12,
    FindingSeverity.TREND: 8,
    FindingSeverity.INFO: 0,
}


def band(score: float) -> str:
    if score >= 85:
        return "green"
    if score >= 70:
        return "orange"
    return "red"


@dataclass
class SystemScore:
    score: float
    band: str
    open_critical: int
    open_warning: int
    open_trend: int


@dataclass
class BranchScore:
    score: float
    band: str
    systems: dict[str, SystemScore]


def _system_score(counts: dict[FindingSeverity, int]) -> SystemScore:
    crit = counts.get(FindingSeverity.CRITICAL, 0)
    warn = counts.get(FindingSeverity.WARNING, 0)
    trend = counts.get(FindingSeverity.TREND, 0)
    raw = (
        100
        - DEDUCTIONS[FindingSeverity.CRITICAL] * crit
        - DEDUCTIONS[FindingSeverity.WARNING] * warn
        - DEDUCTIONS[FindingSeverity.TREND] * trend
    )
    score = float(max(0, raw))
    return SystemScore(
        score=score, band=band(score), open_critical=crit, open_warning=warn, open_trend=trend
    )


async def branch_scores(
    db: AsyncSession, branch_ids: list[int] | None = None
) -> dict[int, BranchScore]:
    branch_stmt = select(Branch.id)
    if branch_ids is not None:
        branch_stmt = branch_stmt.where(Branch.id.in_(branch_ids))
    all_branch_ids = (await db.execute(branch_stmt)).scalars().all()

    findings_stmt = (
        select(Equipment.branch_id, Equipment.system, Finding.severity, func.count())
        .select_from(Finding)
        .join(MonitoringPoint, Finding.monitoring_point_id == MonitoringPoint.id)
        .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
        .where(Finding.closed_at.is_(None))
        .group_by(Equipment.branch_id, Equipment.system, Finding.severity)
    )
    if branch_ids is not None:
        findings_stmt = findings_stmt.where(Equipment.branch_id.in_(branch_ids))

    rows = (await db.execute(findings_stmt)).all()

    counts: dict[int, dict[BuildingSystem, dict[FindingSeverity, int]]] = {}
    for branch_id, system, severity, cnt in rows:
        counts.setdefault(branch_id, {}).setdefault(system, {})[severity] = cnt

    result: dict[int, BranchScore] = {}
    for branch_id in all_branch_ids:
        systems: dict[str, SystemScore] = {}
        total = 0.0
        for system in BuildingSystem:
            sys_counts = counts.get(branch_id, {}).get(system, {})
            sys_score = _system_score(sys_counts)
            systems[system.value] = sys_score
            total += sys_score.score * SYSTEM_WEIGHTS[system]
        rounded = round(total, 1)
        result[branch_id] = BranchScore(score=rounded, band=band(rounded), systems=systems)

    return result


def national_score(scores: dict[int, BranchScore], sizes: dict[int, BranchSize]) -> float:
    if not scores:
        return 100.0
    total_weighted = 0.0
    total_weight = 0.0
    for branch_id, branch_score in scores.items():
        weight = SIZE_WEIGHTS[sizes[branch_id]]
        total_weighted += branch_score.score * weight
        total_weight += weight
    if total_weight == 0:
        return 100.0
    return round(total_weighted / total_weight, 1)
