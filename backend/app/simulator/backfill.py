"""Multi-resolution history backfill: seeds `readings` via asyncpg COPY (spec §4.1).

Writes three non-overlapping time tiers ending at `now`:
  - minute resolution for the last `minute_hours`
  - hourly resolution (hour-aligned) for the `hourly_days` before that
  - daily resolution (midnight-UTC-aligned) for the `daily_days` before that

Idempotent: a non-empty `readings` table is left untouched.
"""

import asyncio
import logging
import os
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.fleet import MonitoringPoint
from app.models.reading import Reading
from app.simulator.signal import batch_values

logger = logging.getLogger(__name__)

_COPY_CHUNK = 50_000
_INSERT_CHUNK = 10_000


def _floor_to_hour(ts: datetime) -> datetime:
    return ts.replace(minute=0, second=0, microsecond=0)


def _floor_to_day(ts: datetime) -> datetime:
    return ts.replace(hour=0, minute=0, second=0, microsecond=0)


def _tier_timestamps(end: datetime, start: datetime, step: timedelta) -> list[datetime]:
    """Timestamps in (start, end], stepping backward from `end` by `step`."""
    out = []
    ts = end
    while ts > start:
        out.append(ts)
        ts -= step
    return out


async def _insert_fallback(
    db: AsyncSession, records: list[tuple[datetime, int, float, int]]
) -> None:
    for i in range(0, len(records), _INSERT_CHUNK):
        rows = [
            {"ts": ts, "point_id": point_id, "value": value, "quality": quality}
            for ts, point_id, value, quality in records[i : i + _INSERT_CHUNK]
        ]
        await db.execute(insert(Reading), rows)


async def backfill_history(
    db: AsyncSession,
    *,
    seed: int,
    now: datetime | None = None,
    daily_days: int = 365,
    hourly_days: int = 90,
    minute_hours: int = 24,
) -> int:
    """Seed `readings` at three resolutions (idempotent). Returns rows written."""
    existing = (await db.execute(select(func.count()).select_from(Reading))).scalar_one()
    if existing > 0:
        return 0

    if now is None:
        now = datetime.now(UTC).replace(second=0, microsecond=0)

    point_rows = (
        await db.execute(
            select(MonitoringPoint.id, MonitoringPoint.parameter, MonitoringPoint.nominal)
        )
    ).all()
    points: list[tuple[int, str, float]] = [(r[0], r[1], r[2]) for r in point_rows]
    if not points:
        return 0

    minute_start = now - timedelta(hours=minute_hours)
    hourly_start = now - timedelta(days=hourly_days)
    daily_start = now - timedelta(days=daily_days)

    # Tier boundaries are floored to alignment boundaries. This means:
    # - when `now` is unaligned, there can be up to <1h gap between minute and hourly tiers
    # - when `now` is unaligned, there can be up to <24h gap between hourly and daily tiers
    # Gaps are intentional; consumers must not assume gap-free tier coverage.
    hourly_end = _floor_to_hour(minute_start)
    daily_end = _floor_to_day(hourly_start)

    tiers = [
        (now, minute_start, timedelta(seconds=60)),
        (hourly_end, hourly_start, timedelta(hours=1)),
        (daily_end, daily_start, timedelta(days=1)),
    ]

    # Resolve the raw asyncpg connection once; disabled (fall back to INSERT)
    # if unavailable or the driver isn't asyncpg.
    asyncpg_conn = None
    try:
        raw = await (await db.connection()).get_raw_connection()
        candidate = raw.driver_connection
        if hasattr(candidate, "copy_records_to_table"):
            asyncpg_conn = candidate
    except Exception as exc:
        logger.warning("COPY unavailable, falling back to INSERT executemany: %s", exc)
        asyncpg_conn = None

    total = 0
    batch: list[tuple[datetime, int, float, int]] = []

    for end, start, step in tiers:
        for ts in _tier_timestamps(end, start, step):
            values = batch_values(points, ts, seed)
            batch.extend(
                (ts, point_id, value, 0)
                for (point_id, _parameter, _nominal), value in zip(points, values, strict=True)
            )
            total += len(points)

            while len(batch) >= _COPY_CHUNK:
                chunk, batch = batch[:_COPY_CHUNK], batch[_COPY_CHUNK:]
                if asyncpg_conn is not None:
                    try:
                        await asyncpg_conn.copy_records_to_table(
                            "readings",
                            records=chunk,
                            columns=["ts", "point_id", "value", "quality"],
                        )
                    except Exception as exc:
                        logger.warning(
                            "COPY unavailable, falling back to INSERT executemany: %s", exc
                        )
                        asyncpg_conn = None
                        await _insert_fallback(db, chunk)
                else:
                    await _insert_fallback(db, chunk)
                await asyncio.sleep(0)

    if batch:
        if asyncpg_conn is not None:
            try:
                await asyncpg_conn.copy_records_to_table(
                    "readings",
                    records=batch,
                    columns=["ts", "point_id", "value", "quality"],
                )
            except Exception as exc:
                logger.warning("COPY unavailable, falling back to INSERT executemany: %s", exc)
                await _insert_fallback(db, batch)
        else:
            await _insert_fallback(db, batch)

    await db.commit()
    return total


async def _main() -> None:
    from app.core.config import settings
    from app.core.db import SessionLocal

    daily_days = int(os.environ.get("BACKFILL_DAILY_DAYS", "365"))
    hourly_days = int(os.environ.get("BACKFILL_HOURLY_DAYS", "90"))
    minute_hours = int(os.environ.get("BACKFILL_MINUTE_HOURS", "24"))

    start = time.monotonic()
    async with SessionLocal() as db:
        rows = await backfill_history(
            db,
            seed=settings.sim_seed,
            daily_days=daily_days,
            hourly_days=hourly_days,
            minute_hours=minute_hours,
        )
    elapsed = time.monotonic() - start
    print(f"Rows: {rows}, Elapsed: {elapsed:.2f}s")


if __name__ == "__main__":
    asyncio.run(_main())
