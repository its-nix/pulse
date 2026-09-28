"""Vendor-neutral ingest (ingestion spec §4–§6): authenticate a gateway token,
validate a batch reading by reading, write the valid ones through the shared
`insert_readings`, and record the token's liveness and clock skew.

One query resolves every point key in the batch (scoped to the token's branch,
so a device can never address another branch's point), one more finds the
derived-phase-load siblings when the batch carries panel current. Valid
readings are written even when others in the batch are rejected (§4.2).

The server never corrects a timestamp (§4.6): a reading is stored at the `ts`
the device stamped, or rejected.
"""

from __future__ import annotations

import logging
import math
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_token
from app.ingest.schema import (
    IngestResult,
    ReadingsBatch,
    Rejected,
    RejectReason,
    parse_reading_ts,
)
from app.models.fleet import Equipment, MonitoringPoint, PointSource
from app.models.ingest import IngestToken
from app.services.readings import ReadingRow, insert_readings

logger = logging.getLogger(__name__)

TOKEN_PREFIX = "pulse_ingest_"

# §6.6: the PRD §9.2 phase rules work in % load, so ingest derives
# `phase_load_lN = panel_current_lN / baseline["rated_current_a"] * 100` into a
# sibling point (same equipment, same source). Table-driven and server-side:
# the rated current is site configuration, not a vendor detail.
DERIVED_PHASE_LOAD: dict[str, str] = {
    "panel_current_l1": "phase_load_l1",
    "panel_current_l2": "phase_load_l2",
    "panel_current_l3": "phase_load_l3",
}


def allowed_sources() -> frozenset[str]:
    """This instance's `ingest_allowed_sources`, as a set of `PointSource` values."""
    return frozenset(
        s.strip() for s in settings.ingest_allowed_sources.split(",") if s.strip()
    ) - {PointSource.SIM.value}


def derived_phase_load(
    parameter: str, value: float, baseline: dict[str, Any]
) -> tuple[str, float] | None:
    """`(phase_load parameter, % load)` for a panel-current reading, or None
    when `parameter` isn't panel current or the panel has no usable rating —
    without `rated_current_a` the current is still charted, but the overload
    and imbalance rules stay silent (spec open question 2)."""
    target = DERIVED_PHASE_LOAD.get(parameter)
    rated = baseline.get("rated_current_a")
    if target is None or not isinstance(rated, int | float) or rated <= 0:
        return None
    return target, value / float(rated) * 100.0


async def authenticate(db: AsyncSession, bearer: str | None) -> IngestToken | None:
    """The live token for `bearer`, or None (missing, unknown, revoked, or of a
    source this instance does not allow — the §5 instance guard, re-checked at
    request time in case the setting changed after the token was issued)."""
    if not bearer or not bearer.startswith(TOKEN_PREFIX):
        return None
    token = (
        await db.execute(select(IngestToken).where(IngestToken.token_hash == hash_token(bearer)))
    ).scalar_one_or_none()
    if token is None or token.revoked_at is not None:
        return None
    if token.source not in allowed_sources():
        return None
    return token


@dataclass(frozen=True)
class _Point:
    id: int
    parameter: str
    unit: str
    source: str
    equipment_id: int
    baseline: dict[str, Any]


async def _resolve_points(
    db: AsyncSession, branch_id: int, keys: set[str]
) -> dict[str, _Point]:
    if not keys:
        return {}
    rows = (
        await db.execute(
            select(
                MonitoringPoint.external_key,
                MonitoringPoint.id,
                MonitoringPoint.parameter,
                MonitoringPoint.unit,
                MonitoringPoint.source,
                MonitoringPoint.equipment_id,
                Equipment.baseline,
            )
            .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
            .where(Equipment.branch_id == branch_id, MonitoringPoint.external_key.in_(keys))
        )
    ).all()
    return {r[0]: _Point(r[1], r[2], r[3], r[4], r[5], r[6] or {}) for r in rows}


async def _derived_siblings(
    db: AsyncSession, equipment_ids: set[int], source: str
) -> dict[tuple[int, str], int]:
    if not equipment_ids:
        return {}
    rows = (
        await db.execute(
            select(MonitoringPoint.equipment_id, MonitoringPoint.parameter, MonitoringPoint.id)
            .where(
                MonitoringPoint.equipment_id.in_(equipment_ids),
                MonitoringPoint.parameter.in_(DERIVED_PHASE_LOAD.values()),
                MonitoringPoint.source == source,
            )
        )
    ).all()
    return {(r[0], r[1]): r[2] for r in rows}


def _check(
    point: _Point | None,
    token_source: str,
    unit: str,
    raw_ts: str,
    value: float,
    now: datetime,
) -> RejectReason | datetime:
    """The reject reason for one reading, or its parsed `ts` if valid."""
    if point is None:
        return RejectReason.UNKNOWN_POINT
    if point.source != token_source:
        return RejectReason.SOURCE_MISMATCH
    if unit != point.unit:
        return RejectReason.UNIT_MISMATCH
    ts = parse_reading_ts(raw_ts)
    if ts is None:
        return RejectReason.BAD_TS
    if ts < now - timedelta(hours=settings.ingest_max_age_hours):
        return RejectReason.TOO_OLD
    if ts > now + timedelta(seconds=settings.ingest_max_future_s):
        return RejectReason.TOO_FAR_FUTURE
    if not math.isfinite(value):
        return RejectReason.NON_FINITE
    return ts


async def ingest(
    db: AsyncSession, token: IngestToken, batch: ReadingsBatch, *, now: datetime
) -> IngestResult:
    """Validate and write one batch for `token`; commits. See module docstring."""
    points = await _resolve_points(db, token.branch_id, {r.point for r in batch.readings})

    rows: list[ReadingRow] = []
    rejected: list[Rejected] = []
    current: list[tuple[_Point, ReadingRow]] = []
    for index, reading in enumerate(batch.readings):
        point = points.get(reading.point)
        outcome = _check(point, token.source, reading.unit, reading.ts, reading.value, now)
        if isinstance(outcome, RejectReason):
            rejected.append(Rejected(index=index, reason=outcome, point=reading.point))
            continue
        assert point is not None
        row: ReadingRow = {
            "ts": outcome,
            "point_id": point.id,
            "value": reading.value,
            "quality": reading.quality,
        }
        rows.append(row)
        if point.parameter in DERIVED_PHASE_LOAD:
            current.append((point, row))

    accepted, duplicates = await insert_readings(db, rows)

    derived_rows: list[ReadingRow] = []
    if current:
        siblings = await _derived_siblings(db, {p.equipment_id for p, _ in current}, token.source)
        for point, row in current:
            derived = derived_phase_load(point.parameter, row["value"], point.baseline)
            if derived is None:
                continue
            sibling_id = siblings.get((point.equipment_id, derived[0]))
            if sibling_id is not None:
                derived_rows.append({**row, "point_id": sibling_id, "value": derived[1]})
    derived_written, _ = await insert_readings(db, derived_rows)

    skew_s = (batch.sent_at - now).total_seconds()
    token.last_seen_at = now
    token.last_skew_s = skew_s
    await db.commit()

    by_reason = Counter(r.reason.value for r in rejected)
    logger.info(
        "ingest: token=%s branch=%d accepted=%d duplicates=%d derived=%d rejected=%s skew=%.1fs",
        token.name,
        token.branch_id,
        accepted,
        duplicates,
        derived_written,
        dict(by_reason),
        skew_s,
    )
    if abs(skew_s) > settings.ingest_skew_warn_s:
        logger.warning("ingest: token=%s clock skew %.1fs exceeds %ds", token.name, skew_s,
                       settings.ingest_skew_warn_s)
    return IngestResult(accepted=accepted, duplicates=duplicates, rejected=rejected)
