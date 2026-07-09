"""Test suite for persist_fleet: idempotent fleet builder and CLI."""

import pytest
from sqlalchemy import func, select

from app.models.fleet import Branch, MonitoringPoint
from app.simulator.build import persist_fleet


@pytest.mark.asyncio
async def test_persist_fleet_counts_and_idempotency(db):
    branches, equipment, points = await persist_fleet(db, seed=1)
    assert branches == 200
    point_count = (
        await db.execute(select(func.count()).select_from(MonitoringPoint))
    ).scalar_one()
    assert points == point_count
    assert points > 5000

    again = await persist_fleet(db, seed=1)
    assert again == (0, 0, 0)
    branch_count = (
        await db.execute(select(func.count()).select_from(Branch))
    ).scalar_one()
    assert branch_count == 200
