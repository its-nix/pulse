from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.models.reading import Reading


@pytest.mark.asyncio
async def test_reading_insert_and_hypertable(db):
    now = datetime.now(UTC).replace(microsecond=0)
    db.add_all([
        Reading(ts=now - timedelta(minutes=i), point_id=1, value=2.2 + i * 0.01)
        for i in range(5)
    ])
    await db.commit()

    count = (await db.execute(text("select count(*) from readings"))).scalar_one()
    assert count == 5

    is_hyper = (await db.execute(text(
        "select count(*) from timescaledb_information.hypertables "
        "where hypertable_name = 'readings'"
    ))).scalar_one()
    assert is_hyper == 1


@pytest.mark.asyncio
async def test_continuous_aggregates_exist(db):
    for view in ("readings_hourly", "readings_daily"):
        n = (await db.execute(text(
            "select count(*) from timescaledb_information.continuous_aggregates "
            f"where view_name = '{view}'"
        ))).scalar_one()
        assert n == 1, view
