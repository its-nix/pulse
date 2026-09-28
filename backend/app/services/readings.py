"""The one `readings` insert both writers share (ingestion spec §4.3, §6).

`run_tick` (the simulator) and `app.ingest.service.ingest` (the HTTP ingest
endpoint) both write through `insert_readings`, so they share one idempotency
rule: the `(ts, point_id)` primary key, `ON CONFLICT DO NOTHING` — the first
write wins and a stored reading is never silently overwritten.

Chunked multi-row INSERT (one VALUES-list statement per chunk, not
executemany): the asyncpg SQLAlchemy dialect returns `rowcount=-1` for
executemany, so the actually-inserted count would be unrecoverable that way.
It also uses the underlying Table (`Reading.__table__`), not the ORM-mapped
class, to avoid SQLAlchemy's ORM bulk-insert path (which returns an
IteratorResult with no usable `.rowcount`). Does NOT commit — the caller owns
the transaction.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import TypedDict, cast

from sqlalchemy import Table
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.reading import Reading

# 4 bind params per row; postgres wire protocol caps one Bind message at 32,767
# params -> ceiling 8,191 rows per multi-row INSERT. 8,000 leaves margin.
_INSERT_CHUNK = 8_000


class ReadingRow(TypedDict):
    ts: datetime
    point_id: int
    value: float
    quality: int


async def insert_readings(db: AsyncSession, rows: Sequence[ReadingRow]) -> tuple[int, int]:
    """Insert `rows`, skipping any whose `(ts, point_id)` already exists.

    Returns `(accepted, duplicates)`: rows actually written vs rows skipped
    because the key was already present (in the table, or earlier in `rows`).
    """
    readings_table = cast(Table, Reading.__table__)
    accepted = 0
    for i in range(0, len(rows), _INSERT_CHUNK):
        chunk = list(rows[i : i + _INSERT_CHUNK])
        stmt = insert(readings_table).values(chunk).on_conflict_do_nothing(
            index_elements=["ts", "point_id"]
        )
        result = cast(CursorResult, await db.execute(stmt))
        accepted += result.rowcount
    return accepted, len(rows) - accepted
