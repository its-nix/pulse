"""Per-branch live telemetry over WebSocket (PRD §4.1 live tier).

Handshake (cookie auth + region scope + points load) is the only place this
module touches the database for its own purposes — one short-lived
`SessionLocal()` per phase. Once the stream loop starts it is pure
computation (`signal.batch_values` + `overlay.scenario_value`), with ONE
documented exception (below).

`db.SessionLocal` is referenced via the `app.core.db` module object (not
imported by name) so tests can monkeypatch `app.core.db.SessionLocal` to a
test-container-backed session factory after this module has already been
imported.

SCENARIO OVERLAY (Plan 7 Task 2): the live tier must show the identical
elevated value the tick writer would persist for the same
`(equipment_id, parameter, now)` (module docstring of `app.simulator.overlay`
— the binding cross-tier consistency contract). That requires knowing which
`ScenarioRun`s are currently ACTIVE/RECOVERING, which is DB state that can
change at any moment a presenter clicks "trigger"/"עצור" in the demo panel.
Reloading it on every frame would reintroduce a DB round trip into the
per-frame hot loop this module's docstring otherwise promises never happens
— instead, active runs are loaded once at connect (alongside the existing
points load) and refreshed at most every `_SCENARIO_REFRESH_SECONDS` (15s)
via a short-lived `SessionLocal()`, exactly like the points load. A newly
triggered/aborted run is visible to an already-open connection within one
refresh window (<=15s) rather than instantly — an explicit, documented
latency trade-off for a presentation tier where "the chart climbs shortly
after I click trigger" is enough; the persisted tick tier (10s cadence,
`app.simulator.tick`) has no such lag since it reloads active runs every
tick already. Outage branches are NOT special-cased here: per the Task 2
brief, "outage branches keep streaming (presentation tier; offline badge
comes from summary)" — the live tier's own no-DB-in-loop promise + a stale
branch-summary badge is enough UX signal; building a second skip path here
for a demo-only branch state was judged not worth the complexity.
"""

import asyncio
import logging
import time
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
from app.simulator import overlay, signal
from app.simulator.overlay import RunsByEquipment

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

CLOSE_UNAUTHENTICATED = 4401
CLOSE_NOT_FOUND = 4404

_SCENARIO_REFRESH_SECONDS = 15.0

# (point_id, parameter, nominal, equipment_id, equipment.baseline)
Point = tuple[int, str, float, int, dict[str, Any]]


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
                select(
                    MonitoringPoint.id,
                    MonitoringPoint.parameter,
                    MonitoringPoint.nominal,
                    Equipment.id,
                    Equipment.baseline,
                )
                .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
                .where(Equipment.branch_id == branch_id)
                .order_by(MonitoringPoint.id)
            )
        ).all()
        return [(row[0], row[1], row[2], row[3], row[4]) for row in rows]


async def _load_active_runs() -> RunsByEquipment:
    """One short-lived session, mirrors `load_branch_points`'s own pattern.

    Only the equipment-keyed half of `overlay.load_active_runs` is used here
    — outage branches are deliberately not special-cased by the live tier
    (module docstring).
    """
    async with db.SessionLocal() as session:
        runs_by_equipment, _outage_branch_ids = await overlay.load_active_runs(session)
        return runs_by_equipment


def build_frame(
    points: list[Point],
    now: datetime,
    seed: int,
    runs_by_equipment: RunsByEquipment | None = None,
) -> dict[str, Any]:
    """Pure: one telemetry frame for `points` at `now`. Never touches the DB.

    `runs_by_equipment` (default `None` -> no overlay, identical to Plan 4
    behavior) composes `overlay.scenario_value` on top of each point's
    healthy value — the same function/composition `app.simulator.tick`
    uses, so a persisted reading and a live frame for the same
    `(equipment_id, parameter, now)` match exactly.
    """
    base_points = [
        (point_id, parameter, nominal) for point_id, parameter, nominal, _eq, _bl in points
    ]
    values = signal.batch_values(base_points, now, seed)
    if runs_by_equipment:
        values = [
            overlay.scenario_value(
                equipment_id, parameter, value, nominal, now, runs_by_equipment,
                equipment_baseline=baseline,
            )
            for (_point_id, parameter, nominal, equipment_id, baseline), value in zip(
                points, values, strict=True
            )
        ]
    point_ids = (point_id for point_id, *_rest in points)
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

    runs_by_equipment = await _load_active_runs()
    last_runs_refresh = time.monotonic()

    await websocket.accept()
    try:
        while True:
            now = datetime.now(UTC)
            if time.monotonic() - last_runs_refresh >= _SCENARIO_REFRESH_SECONDS:
                runs_by_equipment = await _load_active_runs()
                last_runs_refresh = time.monotonic()
            frame = build_frame(points, now, settings.sim_seed, runs_by_equipment)
            await websocket.send_json(frame)
            await asyncio.sleep(settings.live_tick_seconds)
    except WebSocketDisconnect:
        pass  # normal client-initiated disconnect — not an error
    except Exception as exc:
        # A send after the peer went away can surface as something other than
        # WebSocketDisconnect depending on transport; treat it the same way
        # (quiet exit) but surface unexpected errors at warning level.
        logger.warning("live stream aborted: %s", exc, exc_info=True)
