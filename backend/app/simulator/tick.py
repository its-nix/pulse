"""One fleet tick: writes one Reading per MonitoringPoint of every online-gateway branch.

Offline-gateway branches are skipped entirely — their points get no reading this
tick (drives the "N/total online" KPI). Values via `signal.value_at` (batch form).
Chunked plain INSERT executemany, matching backfill's fallback path: at ~6.5k
rows/tick, COPY would be overkill.

DUPLICATE-TICK ASSUMPTIONS:
  - readings PK is (ts, point_id) with no ON CONFLICT clause
  - a tick that collides (e.g. two app replicas, or a manual run_tick in the same
    floored minute as the scheduler) fails atomically and is logged
  - SINGLE-INSTANCE DEPLOYMENT ASSUMED: docker-compose runs one backend
  - APScheduler's interval trigger first fires ~tick_seconds after start, so
    restart-within-a-minute cannot collide in single-instance operation
"""

from datetime import UTC, datetime

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.fleet import Branch, Equipment, MonitoringPoint
from app.models.reading import Reading
from app.simulator.signal import batch_values

_INSERT_CHUNK = 10_000


async def run_tick(db: AsyncSession, *, seed: int, now: datetime | None = None) -> int:
    """Write one Reading per MonitoringPoint of every branch with gateway_online=True.

    `now` is floored to the minute (defaults to current UTC time). Single commit.
    Returns rows written.
    """
    if now is None:
        now = datetime.now(UTC)
    now = now.replace(second=0, microsecond=0)

    point_rows = (
        await db.execute(
            select(MonitoringPoint.id, MonitoringPoint.parameter, MonitoringPoint.nominal)
            .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
            .join(Branch, Equipment.branch_id == Branch.id)
            .where(Branch.gateway_online.is_(True))
        )
    ).all()
    points: list[tuple[int, str, float]] = [(r[0], r[1], r[2]) for r in point_rows]
    if not points:
        return 0

    values = batch_values(points, now, seed)
    records = [
        {"ts": now, "point_id": point_id, "value": value, "quality": 0}
        for (point_id, _parameter, _nominal), value in zip(points, values, strict=True)
    ]

    for i in range(0, len(records), _INSERT_CHUNK):
        await db.execute(insert(Reading), records[i : i + _INSERT_CHUNK])

    await db.commit()
    return len(records)
