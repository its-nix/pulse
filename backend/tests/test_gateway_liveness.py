"""Derived gateway liveness (ingestion spec §5): for branches with ingest
points, `Branch.gateway_online` follows the newest `ingest_tokens.last_seen_at`,
offline after 10 silent minutes. Pure-`sim` branches keep their manual /
scenario-driven flag untouched.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.ingest.liveness import refresh_gateway_liveness
from app.models.fleet import (
    Branch,
    BranchSize,
    BuildingSystem,
    Equipment,
    MonitoringPoint,
    PointSource,
    Region,
)
from app.models.ingest import IngestToken

NOW = datetime(2026, 9, 28, 10, 0, tzinfo=UTC)


async def _branch(db, *, source: PointSource, online: bool = True) -> Branch:
    branch = Branch(
        name=f"b-{uuid4()}", region=Region.CENTER, size=BranchSize.SMALL, address="x",
        gateway_online=online,
    )
    db.add(branch)
    await db.flush()
    eq = Equipment(branch_id=branch.id, system=BuildingSystem.HVAC, kind="compressor", label="x")
    db.add(eq)
    await db.flush()
    db.add(
        MonitoringPoint(
            equipment_id=eq.id, parameter="vibration_rms", unit="mm/s", nominal=2.2, source=source
        )
    )
    await db.flush()
    return branch


def _token(branch: Branch, last_seen: datetime | None) -> IngestToken:
    return IngestToken(
        branch_id=branch.id, name=f"gw-{uuid4().hex[:6]}", source="replay",
        token_hash=uuid4().hex, last_seen_at=last_seen,
    )


@pytest.mark.asyncio
async def test_gateway_online_follows_last_seen(db):
    fresh = await _branch(db, source=PointSource.REPLAY, online=False)
    silent = await _branch(db, source=PointSource.DEVICE, online=True)
    never = await _branch(db, source=PointSource.REPLAY, online=True)
    manual_sim = await _branch(db, source=PointSource.SIM, online=False)
    db.add_all(
        [
            _token(fresh, NOW - timedelta(minutes=2)),
            _token(fresh, NOW - timedelta(hours=3)),  # an older gateway doesn't matter
            _token(silent, NOW - timedelta(minutes=11)),
        ]
    )
    await db.commit()

    online, offline = await refresh_gateway_liveness(db, now=NOW)
    assert (online, offline) == (1, 2)

    for b, expected in ((fresh, True), (silent, False), (never, False), (manual_sim, False)):
        await db.refresh(b)
        assert b.gateway_online is expected, b.name
