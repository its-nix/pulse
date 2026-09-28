"""Derived gateway liveness (ingestion spec §5).

For a branch with ingest (`replay`/`device`) points, `Branch.gateway_online`
— until now a manual/scenario flag — becomes a measurement: online while its
newest `ingest_tokens.last_seen_at` is within `gateway_offline_minutes`, so
pilot success criterion 1 has a number from week one. Branches with only
`sim` points are left alone (their flag stays manual/scenario-driven).
"""

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.fleet import Branch, Equipment, MonitoringPoint, PointSource
from app.models.ingest import IngestToken


async def refresh_gateway_liveness(db: AsyncSession, *, now: datetime) -> tuple[int, int]:
    """Set `gateway_online` for every branch with ingest points; commits.

    Returns `(online, offline)` counts over those branches.
    """
    ingest_branch_ids = (
        select(Equipment.branch_id)
        .join(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
        .where(MonitoringPoint.source != PointSource.SIM.value)
        .distinct()
        .scalar_subquery()
    )
    last_seen = (
        select(IngestToken.branch_id, func.max(IngestToken.last_seen_at).label("last_seen"))
        .group_by(IngestToken.branch_id)
        .subquery()
    )
    rows = (
        await db.execute(
            select(Branch, last_seen.c.last_seen)
            .outerjoin(last_seen, last_seen.c.branch_id == Branch.id)
            .where(Branch.id.in_(ingest_branch_ids))
        )
    ).all()

    cutoff = now - timedelta(minutes=settings.gateway_offline_minutes)
    online = offline = 0
    for branch, seen in rows:
        is_online = seen is not None and seen >= cutoff
        if branch.gateway_online != is_online:
            branch.gateway_online = is_online
        if is_online:
            online += 1
        else:
            offline += 1
    await db.commit()
    return online, offline
