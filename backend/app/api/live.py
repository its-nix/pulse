"""Per-branch live telemetry over WebSocket (PRD §4.1 live tier).

Handshake (cookie auth + region scope + points load) is the only place this
module touches the database — one short-lived `SessionLocal()` per phase.
Once the stream loop starts it is pure computation (`signal.batch_values`)
with no DB access, and frames are never persisted.

`db.SessionLocal` is referenced via the `app.core.db` module object (not
imported by name) so tests can monkeypatch `app.core.db.SessionLocal` to a
test-container-backed session factory after this module has already been
imported.
"""

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.api.deps import SESSION_COOKIE
from app.api.rbac import region_filter
from app.core import db
from app.core.config import settings
from app.models.fleet import Branch, Equipment, MonitoringPoint
from app.models.user import User
from app.services import auth as auth_svc
from app.simulator import signal

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

CLOSE_UNAUTHENTICATED = 4401
CLOSE_NOT_FOUND = 4404

Point = tuple[int, str, float]


async def authenticate_ws(websocket: WebSocket) -> User | None:
    """Resolve the session user from the handshake cookie. None => 401."""
    token = websocket.cookies.get(SESSION_COOKIE)
    if token is None:
        return None
    async with db.SessionLocal() as session:
        return await auth_svc.get_session_user(session, token)


async def load_branch_points(branch_id: int, user: User) -> list[Point] | None:
    """Points for the branch, scoped to the caller's region.

    None means the branch doesn't exist or is out of the caller's scope —
    both map to the same close code so scope is never leaked (mirrors the
    REST `_scoped_branch` guard in branch_detail.py / branches.py).
    """
    async with db.SessionLocal() as session:
        branch_stmt = select(Branch.id).where(Branch.id == branch_id)
        scope = region_filter(user)
        if scope is not None:
            branch_stmt = branch_stmt.where(Branch.region == scope)
        branch_id_found = (await session.execute(branch_stmt)).scalar_one_or_none()
        if branch_id_found is None:
            return None

        rows = (
            await session.execute(
                select(MonitoringPoint.id, MonitoringPoint.parameter, MonitoringPoint.nominal)
                .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
                .where(Equipment.branch_id == branch_id)
                .order_by(MonitoringPoint.id)
            )
        ).all()
        return [(row.id, row.parameter, row.nominal) for row in rows]


def build_frame(points: list[Point], now: datetime, seed: int) -> dict[str, Any]:
    """Pure: one telemetry frame for `points` at `now`. Never touches the DB."""
    values = signal.batch_values(points, now, seed)
    point_ids = (point_id for point_id, _param, _nominal in points)
    return {
        "ts": now.isoformat(),
        "values": {str(pid): value for pid, value in zip(point_ids, values, strict=True)},
    }


@router.websocket("/ws/branch/{branch_id}")
async def branch_live(websocket: WebSocket, branch_id: int) -> None:
    user = await authenticate_ws(websocket)
    if user is None:
        await websocket.accept()
        await websocket.close(code=CLOSE_UNAUTHENTICATED)
        return

    points = await load_branch_points(branch_id, user)
    if points is None:
        await websocket.accept()
        await websocket.close(code=CLOSE_NOT_FOUND)
        return

    await websocket.accept()
    try:
        while True:
            now = datetime.now(UTC)
            frame = build_frame(points, now, settings.sim_seed)
            await websocket.send_json(frame)
            await asyncio.sleep(settings.live_tick_seconds)
    except WebSocketDisconnect:
        pass  # normal client-initiated disconnect — not an error
    except Exception:
        # A send after the peer went away can surface as something other than
        # WebSocketDisconnect depending on transport; treat it the same way
        # (quiet exit) but keep a debug breadcrumb for anything unexpected.
        logger.debug("branch %s live stream ended unexpectedly", branch_id, exc_info=True)
