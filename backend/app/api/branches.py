"""Region-scoped branches read API (spec §7.4)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.api.rbac import region_filter
from app.core.db import get_db
from app.models.fleet import Branch, Equipment, MonitoringPoint, PointSource

router = APIRouter(prefix="/api")

DataMode = Literal["simulated", "replay", "live", "mixed"]

_MODE_BY_SOURCE: dict[str, DataMode] = {
    PointSource.SIM.value: "simulated",
    PointSource.REPLAY.value: "replay",
    PointSource.DEVICE.value: "live",
}


def data_mode(sources: set[str]) -> DataMode:
    """A branch's data mode from its points' provenance (ingestion spec §5):
    one source -> that source's mode, several -> `mixed`. A branch with no
    points yet reads as `simulated` (nothing real has been mapped)."""
    if len(sources) > 1:
        return "mixed"
    return _MODE_BY_SOURCE[next(iter(sources), PointSource.SIM.value)]


class BranchOut(BaseModel):
    id: int
    name: str
    region: str
    size: str
    gateway_online: bool
    points: int
    data_mode: DataMode


class BranchPointOut(BaseModel):
    id: int
    parameter: str
    unit: str
    nominal: float
    equipment_id: int
    equipment_label: str
    system: str
    source: str


@router.get("/branches", response_model=list[BranchOut])
async def list_branches(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[BranchOut]:
    points_count = func.count(MonitoringPoint.id).label("points")
    sources = func.array_remove(
        func.array_agg(func.distinct(MonitoringPoint.source)), None
    ).label("sources")
    stmt = (
        select(Branch, points_count, sources)
        .outerjoin(Equipment, Equipment.branch_id == Branch.id)
        .outerjoin(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
        .group_by(Branch.id)
        .order_by(Branch.id)
    )
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(scope)

    rows = (await db.execute(stmt)).all()
    return [
        BranchOut(
            id=branch.id,
            name=branch.name,
            region=branch.region.value,
            size=branch.size.value,
            gateway_online=branch.gateway_online,
            points=points,
            data_mode=data_mode(set(branch_sources)),
        )
        for branch, points, branch_sources in rows
    ]


@router.get("/branches/{branch_id}/points", response_model=list[BranchPointOut])
async def list_branch_points(
    branch_id: int,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[BranchPointOut]:
    branch_stmt = select(Branch).where(Branch.id == branch_id)
    scope = region_filter(user)
    if scope is not None:
        branch_stmt = branch_stmt.where(scope)
    branch = (await db.execute(branch_stmt)).scalar_one_or_none()
    if branch is None:
        raise HTTPException(status_code=404, detail="not_found")

    stmt = (
        select(MonitoringPoint, Equipment.id, Equipment.label, Equipment.system)
        .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
        .where(Equipment.branch_id == branch_id)
        .order_by(MonitoringPoint.id)
    )
    rows = (await db.execute(stmt)).all()
    return [
        BranchPointOut(
            id=point.id,
            parameter=point.parameter,
            unit=point.unit,
            nominal=point.nominal,
            equipment_id=equipment_id,
            equipment_label=label,
            system=system.value,
            source=point.source,
        )
        for point, equipment_id, label, system in rows
    ]
