"""One fleet tick: writes one Reading per `sim` MonitoringPoint of every online-gateway branch.

Offline-gateway branches are skipped entirely — their points get no reading this
tick (drives the "N/total online" KPI). Values via `signal.value_at` (batch form).
Chunked multi-row INSERT (single VALUES-list statement per chunk, not
executemany — see `run_tick` for why): at ~6.5k rows/tick, COPY would be
overkill.

DUPLICATE-TICK ASSUMPTIONS:
  - readings PK is (ts, point_id); the insert uses ON CONFLICT DO NOTHING, so
    a colliding row (e.g. backfill's minute tier landing on the same floored
    minute as a live tick, or a manual run_tick re-run) is silently skipped
    rather than failing the whole tick — collisions are benign
  - SINGLE-INSTANCE DEPLOYMENT ASSUMED: docker-compose runs one backend
  - APScheduler's interval trigger first fires ~tick_seconds after start, so
    restart-within-a-minute cannot collide in single-instance operation

SCENARIO OVERLAY (Plan 7 Task 2): `run_tick`'s caller (`app.main._run_tick_job`)
loads active/recovering `ScenarioRun`s once via `app.simulator.overlay.load_active_runs`
*before* calling this function and passes the resulting `runs_by_equipment` dict
in. This module then overlays `app.simulator.overlay.scenario_value` on top of
each point's healthy `value_at` result for any point whose equipment has an
entry — one extra composition per point, no extra query here. Outage branches
need no special-casing in this module at all: the caller ensures
`Branch.gateway_online=False` for every outage-run branch *before* calling
`run_tick` (`app.demo.service.ensure_outage_offline`), so this function's own
`WHERE Branch.gateway_online.is_(True)` filter (unchanged) already excludes
them from the point query — same mechanism a manually offline branch always
used, just driven by the scenario instead of an operator.
"""

from datetime import UTC, datetime
from typing import cast

from sqlalchemy import Table, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.fleet import Branch, Equipment, MonitoringPoint, PointSource
from app.models.reading import Reading
from app.simulator.overlay import RunsByEquipment, scenario_value
from app.simulator.signal import batch_values

# 4 bind params per row; postgres wire protocol caps one Bind message at 32,767
# params -> ceiling 8,191 rows per multi-row INSERT. 8,000 leaves margin.
_INSERT_CHUNK = 8_000


async def run_tick(
    db: AsyncSession,
    *,
    seed: int,
    now: datetime | None = None,
    runs_by_equipment: RunsByEquipment | None = None,
) -> int:
    """Write one Reading per MonitoringPoint of every branch with gateway_online=True.

    `now` is floored to the minute (defaults to current UTC time). Single commit.
    Rows that collide on the (ts, point_id) PK are skipped (ON CONFLICT DO NOTHING).
    Returns the count of rows actually inserted (excludes skipped collisions).

    `runs_by_equipment` (default `None` -> no overlay, identical to Plan 6
    behavior) is `app.simulator.overlay.load_active_runs`'s first return
    value — points whose equipment has an entry get `scenario_value`
    composed on top of their healthy value before being written.
    """
    if now is None:
        now = datetime.now(UTC)
    now = now.replace(second=0, microsecond=0)
    runs_by_equipment = runs_by_equipment or {}

    point_rows = (
        await db.execute(
            select(
                MonitoringPoint.id,
                MonitoringPoint.parameter,
                MonitoringPoint.nominal,
                Equipment.id,
                Equipment.baseline,
            )
            .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
            .join(Branch, Equipment.branch_id == Branch.id)
            .where(
                Branch.gateway_online.is_(True),
                # Provenance (ingestion spec §5): the simulator writes `sim`
                # points only — `replay`/`device` points belong to ingest.
                MonitoringPoint.source == PointSource.SIM.value,
            )
        )
    ).all()
    points: list[tuple[int, str, float]] = [(r[0], r[1], r[2]) for r in point_rows]
    if not points:
        return 0

    values = batch_values(points, now, seed)
    if runs_by_equipment:
        values = [
            scenario_value(
                equipment_id, parameter, value, nominal, now, runs_by_equipment,
                equipment_baseline=baseline,
            )
            for (_point_id, parameter, nominal, equipment_id, baseline), value in zip(
                point_rows, values, strict=True
            )
        ]
    records = [
        {"ts": now, "point_id": point_id, "value": value, "quality": 0}
        for (point_id, _parameter, _nominal), value in zip(points, values, strict=True)
    ]

    # NOTE: `.values(records[...])` builds one multi-row INSERT statement per
    # chunk (not executemany). This is required for `result.rowcount` to be
    # meaningful: the asyncpg SQLAlchemy dialect returns -1 for executemany
    # (i.e. `db.execute(stmt, list_of_params)`), so ON CONFLICT DO NOTHING's
    # actual-inserted count would be unrecoverable that way. Also uses the
    # underlying Table (`Reading.__table__`), not the ORM-mapped `Reading`
    # class, to avoid SQLAlchemy's ORM bulk-insert path (which returns an
    # IteratorResult with no usable `.rowcount` at all).
    readings_table = cast(Table, Reading.__table__)
    written = 0
    for i in range(0, len(records), _INSERT_CHUNK):
        chunk = records[i : i + _INSERT_CHUNK]
        stmt = insert(readings_table).values(chunk).on_conflict_do_nothing(
            index_elements=["ts", "point_id"]
        )
        result = cast(CursorResult, await db.execute(stmt))
        written += result.rowcount

    await db.commit()
    return written
