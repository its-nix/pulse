"""Idempotent fleet persister: topology plans → ORM rows."""

import asyncio

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.fleet import (
    Branch,
    BranchSize,
    BuildingSystem,
    Equipment,
    MonitoringPoint,
    Region,
)
from app.simulator.topology import build_fleet


async def persist_fleet(db: AsyncSession, seed: int) -> tuple[int, int, int]:
    """
    Persist a deterministic fleet to the database (idempotent).

    Returns (branches_created, equipment_created, points_created).
    If any Branch row exists, returns (0, 0, 0) without writing.
    """
    # Idempotency check: if any branch exists, return (0, 0, 0)
    branch_count = (
        await db.execute(select(func.count()).select_from(Branch))
    ).scalar_one()
    if branch_count > 0:
        return (0, 0, 0)

    # Build the fleet topology
    plans = build_fleet(seed)

    branches_created = 0
    equipment_created = 0
    points_created = 0

    for branch_plan in plans:
        # Create Branch
        branch = Branch(
            name=branch_plan.name,
            region=Region(branch_plan.region),
            size=BranchSize(branch_plan.size),
            address=branch_plan.address,
        )
        db.add(branch)
        branches_created += 1

        # Flush to get the branch id
        await db.flush()

        # Build ALL Equipment for this branch, add_all, then flush
        equipment_list = []
        for equipment_plan in branch_plan.equipment:
            equipment = Equipment(
                branch_id=branch.id,
                system=BuildingSystem(equipment_plan.system),
                kind=equipment_plan.kind,
                label=equipment_plan.label,
            )
            equipment_list.append(equipment)
            equipment_created += 1

        db.add_all(equipment_list)
        await db.flush()

        # Build ALL MonitoringPoints for this branch's equipment, add_all
        # (no flush needed; nothing reads point ids)
        points_list = []
        for equipment, equipment_plan in zip(equipment_list, branch_plan.equipment, strict=True):
            for point_plan in equipment_plan.points:
                point = MonitoringPoint(
                    equipment_id=equipment.id,
                    parameter=point_plan.parameter,
                    unit=point_plan.unit,
                    nominal=point_plan.nominal,
                )
                points_list.append(point)
                points_created += 1

        db.add_all(points_list)

    # Final commit
    await db.commit()

    return (branches_created, equipment_created, points_created)


async def _main() -> None:
    from app.core.config import settings
    from app.core.db import SessionLocal

    async with SessionLocal() as db:
        branches, equipment, points = await persist_fleet(db, seed=settings.sim_seed)
        print(f"Branches: {branches}, Equipment: {equipment}, Points: {points}")


if __name__ == "__main__":
    asyncio.run(_main())
