"""Live in-app notification delivery over WebSocket (Plan 5 Task 7, Global
Constraints "Notification WS `/api/ws/notifications`").

Handshake mirrors `app.api.live`'s telemetry WS (cookie auth via
`SESSION_COOKIE`, close 4401 on failure) with one deliberate difference the
brief calls out explicitly: **this channel re-validates the session every
`settings.ws_reauth_seconds` (default 60) for the lifetime of the
connection** (P4 mandate). The telemetry WS's handshake-only auth was
sanctioned for that channel specifically — it does NOT carry over here, since
a revoked/role-changed session must stop receiving another user's alert
data promptly, not just at the next reconnect.

Event delivery: `app.notify.transport.dispatch_pending` is the only
publisher (`app.notify.bus.publish(user_id, event)`); this module is the
only subscriber. One queue per open connection (`app.notify.bus.subscribe`),
unsubscribed in a `finally` so a connection that errors out never leaks a
queue. Bus events are already scoped to the right recipient by construction
— `app.notify.engine._recipients_for` (Task 6) computes each alert's
recipient set with the caller's region already applied *before* a
`NotificationDelivery` row (and therefore a bus publish) is ever created for
them — so a regional user can never receive another region's alert event:
there is simply no row, and therefore no bus event, targeting them for it.
National/executive users have `region_filter(user) is None` (no
restriction) and correctly receive every region's alerts, by the same
mechanism. This module computes `scope = region_filter(user)` at connect —
not to re-filter alert events (redundant, see above) but to scope the
`badge` frame's open-alert count to the same rules `GET /api/alerts/badge`
uses (`app.api.alerts.alerts_badge`). `scope` is recomputed from the
freshly-reloaded user on every successful re-auth, so a mid-session
role/region change updates badge scoping within one `ws_reauth_seconds`
window rather than only on reconnect.

Frame shapes (binding — Task 8 consumes these verbatim):

    {"type": "alert", "alert": {id, branch_id, branch_name, title,
     severity, status, opened_at, repeat_count}}
    {"type": "badge", "open": <int>}

A `"badge"` frame is sent immediately after every `"alert"` frame (never on
its own), carrying the caller's *current* scoped open-alert count, so the
tab badge can update without a separate poll.
"""

from __future__ import annotations

import asyncio
import logging
import time

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import ColumnElement, select

from app.api.deps import SESSION_COOKIE
from app.api.live import CLOSE_UNAUTHENTICATED
from app.api.rbac import region_filter
from app.core import db
from app.core.config import settings
from app.models.alert import Alert, AlertStatus
from app.models.fleet import Branch
from app.models.user import User
from app.notify import bus
from app.services import auth as auth_svc

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")


async def authenticate_ws(websocket: WebSocket) -> User | None:
    """Resolve the session user from the handshake cookie. None => 4401."""
    token = websocket.cookies.get(SESSION_COOKIE)
    if token is None:
        return None
    async with db.SessionLocal() as session:
        return await auth_svc.get_session_user(session, token)


async def _reauth_user(token: str) -> User | None:
    """Reload the session user from the DB. None => session revoked/expired."""
    async with db.SessionLocal() as session:
        return await auth_svc.get_session_user(session, token)


async def _scoped_open_count(scope: ColumnElement[bool] | None) -> int:
    """Plan 6 final review I-1 (deliberate asymmetry): strictly
    `status==OPEN`, unlike `GET /api/alerts?filter=open` (which also
    includes `service_call_created` so a handled alert stays visible in the
    list). The badge means "needs attention"; a service-called alert is
    already being handled, so it should not inflate the badge count. Mirrors
    `app.api.alerts.alerts_badge`.
    """
    async with db.SessionLocal() as session:
        stmt = select(Alert.id).join(Branch, Alert.branch_id == Branch.id).where(
            Alert.status == AlertStatus.OPEN
        )
        if scope is not None:
            stmt = stmt.where(scope)
        return len((await session.execute(stmt)).all())


@router.websocket("/ws/notifications")
async def notifications_ws(websocket: WebSocket) -> None:
    token = websocket.cookies.get(SESSION_COOKIE)
    user = await authenticate_ws(websocket) if token is not None else None
    if user is None or token is None:
        await websocket.accept()
        await websocket.close(code=CLOSE_UNAUTHENTICATED)
        return

    scope = region_filter(user)
    await websocket.accept()
    queue = bus.subscribe(user.id)
    try:
        next_reauth = time.monotonic() + settings.ws_reauth_seconds
        while True:
            remaining = max(next_reauth - time.monotonic(), 0.0)
            try:
                event = await asyncio.wait_for(queue.get(), timeout=remaining)
            except TimeoutError:
                event = None

            if time.monotonic() >= next_reauth:
                reauthed_user = await _reauth_user(token)
                if reauthed_user is None:
                    await websocket.close(code=CLOSE_UNAUTHENTICATED)
                    return
                scope = region_filter(reauthed_user)
                next_reauth = time.monotonic() + settings.ws_reauth_seconds

            if event is not None:
                await websocket.send_json(event)
                if event.get("type") == "alert":
                    open_count = await _scoped_open_count(scope)
                    await websocket.send_json({"type": "badge", "open": open_count})
    except WebSocketDisconnect:
        pass  # normal client-initiated disconnect — not an error
    except Exception as exc:
        logger.warning("notification stream aborted: %s", exc, exc_info=True)
    finally:
        bus.unsubscribe(user.id, queue)
