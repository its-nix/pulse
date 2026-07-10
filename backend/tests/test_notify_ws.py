"""`/api/ws/notifications` tests (Plan 5 Task 7): auth handshake, event/badge
frame forwarding, per-user scoping, and revocation-aware re-auth.

Same TestClient pattern as `tests/test_live_ws.py` (sync `TestClient`,
`db.SessionLocal` monkeypatched to the test container). One addition here:
events arrive from `app.notify.bus`, published from a coroutine — that
publish must run *on the same event loop/thread* the WebSocket connection
itself is running on (Starlette's `TestClient` runs the ASGI app on a
dedicated thread via an `anyio` "blocking portal", not on pytest-asyncio's
own loop/thread). `tc.portal.call(bus.publish, user_id, event)` does exactly
that — it's the same portal `TestClient.websocket_connect` itself uses
internally, so `bus.publish`'s `queue.put_nowait()` always runs on the
queue's own loop/thread, sidestepping any cross-thread asyncio hazard.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.websockets import WebSocketDisconnect

import app.core.db as db_module
from app.api.live import CLOSE_UNAUTHENTICATED
from app.core.config import settings
from app.core.security import hash_password, hash_token, new_session_token, new_totp_secret
from app.main import app
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import Branch, BranchSize, BuildingSystem, Equipment, MonitoringPoint, Region
from app.models.user import AuthSession, Role, User
from app.notify import bus

BASE_NOW = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)


@pytest.fixture()
async def session_factory(db_url):
    """A NullPool session factory bound to the same test container as `db_url`."""
    engine = create_async_engine(db_url, poolclass=NullPool)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


@pytest.fixture(autouse=True)
def _patch_session_local(session_factory, monkeypatch):
    """notify_ws.py resolves sessions via `db.SessionLocal` at call time."""
    monkeypatch.setattr(db_module, "SessionLocal", session_factory)


async def _create_session(
    db, role: Role = Role.NATIONAL_MANAGER, region: str | None = None, username: str = "ws-user"
) -> tuple[User, str]:
    user = User(
        username=username,
        password_hash=hash_password("pass123!"),
        totp_secret=new_totp_secret(),
        role=role,
        region=region,
        display_name="בדיקה",
    )
    db.add(user)
    await db.flush()
    token = new_session_token()
    db.add(
        AuthSession(
            token_hash=hash_token(token),
            user_id=user.id,
            expires_at=datetime.now(UTC) + timedelta(minutes=60),
        )
    )
    await db.commit()
    return user, token


async def make_open_alert(db, region: Region = Region.CENTER) -> Alert:
    branch = Branch(name=f"branch-{uuid4()}", region=region, size=BranchSize.SMALL, address="x")
    db.add(branch)
    await db.flush()
    equipment = Equipment(
        branch_id=branch.id, system=BuildingSystem.ELECTRICAL, kind="panel", label="לוח 1",
        baseline={},
    )
    db.add(equipment)
    await db.flush()
    point = MonitoringPoint(
        equipment_id=equipment.id, parameter="vibration_rms", unit="mm/s", nominal=1.0
    )
    db.add(point)
    await db.flush()
    finding = Finding(
        monitoring_point_id=point.id,
        kind=FindingKind.RULE,
        severity=FindingSeverity.CRITICAL,
        details={},
        opened_at=BASE_NOW,
    )
    db.add(finding)
    await db.flush()
    alert = Alert(
        finding_id=finding.id,
        branch_id=branch.id,
        equipment_id=equipment.id,
        severity=AlertSeverity.CRITICAL,
        status=AlertStatus.OPEN,
        title="עליית רעידות במדחס — חריגה מסף",
        narration_source="template",
        repeat_count=1,
        opened_at=BASE_NOW,
        last_seen_at=BASE_NOW,
    )
    db.add(alert)
    await db.flush()
    await db.commit()
    return alert


def _alert_event(alert: Alert, branch_name: str) -> dict:
    return {
        "type": "alert",
        "alert": {
            "id": alert.id,
            "branch_id": alert.branch_id,
            "branch_name": branch_name,
            "title": alert.title,
            "severity": alert.severity.value,
            "status": alert.status.value,
            "opened_at": alert.opened_at.isoformat(),
            "repeat_count": alert.repeat_count,
        },
    }


@pytest.mark.asyncio
async def test_no_cookie_closes_4401(db):
    with TestClient(app) as tc:
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with tc.websocket_connect("/api/ws/notifications") as ws:
                ws.receive_json()

    assert exc_info.value.code == CLOSE_UNAUTHENTICATED


@pytest.mark.asyncio
async def test_authenticated_user_receives_alert_and_badge_frame(db):
    alert = await make_open_alert(db, Region.CENTER)
    branch = (await db.execute(select(Branch).where(Branch.id == alert.branch_id))).scalar_one()
    user, token = await _create_session(db, Role.NATIONAL_MANAGER)

    with TestClient(app, cookies={"pdm_session": token}) as tc:
        with tc.websocket_connect("/api/ws/notifications") as ws:
            event = _alert_event(alert, branch.name)
            tc.portal.call(bus.publish, user.id, event)

            frame1 = ws.receive_json()
            frame2 = ws.receive_json()

    assert frame1 == event
    assert frame2 == {"type": "badge", "open": 1}


@pytest.mark.asyncio
async def test_ws_only_receives_events_for_its_own_user_id(db):
    """A connected user must only ever see bus events published to their own
    user_id. `app.notify.engine._recipients_for` (Task 6) already computes
    each alert's recipient set with region scoping applied *before* any
    `NotificationDelivery`/bus-publish happens for it (exhaustively covered
    by `tests/test_notify_engine.py`'s routing-matrix "out-of-region noise"
    assertions) — this test pins down the WS-layer half of that guarantee:
    even if something were published under a different user_id (standing in
    for a differently-scoped recipient), it must never reach this socket.
    """
    alert_a = await make_open_alert(db, Region.NORTH)
    alert_b = await make_open_alert(db, Region.CENTER)
    branch_a = (
        await db.execute(select(Branch).where(Branch.id == alert_a.branch_id))
    ).scalar_one()
    branch_b = (
        await db.execute(select(Branch).where(Branch.id == alert_b.branch_id))
    ).scalar_one()
    user, token = await _create_session(db, Role.REGIONAL_MANAGER, region="מרכז")
    other_user_id = user.id + 999_999  # never a real recipient of this connection's queue

    with TestClient(app, cookies={"pdm_session": token}) as tc:
        with tc.websocket_connect("/api/ws/notifications") as ws:
            tc.portal.call(bus.publish, other_user_id, _alert_event(alert_a, branch_a.name))
            tc.portal.call(bus.publish, user.id, _alert_event(alert_b, branch_b.name))

            frame1 = ws.receive_json()

    # Only the event published to *our* user_id ever arrives — the other
    # user's event (alert_a) is not visible on this socket at all.
    assert frame1["type"] == "alert"
    assert frame1["alert"]["id"] == alert_b.id


@pytest.mark.asyncio
async def test_revocation_closes_4401_within_reauth_window(db, monkeypatch):
    monkeypatch.setattr(settings, "ws_reauth_seconds", 0.1)
    user, token = await _create_session(db, Role.NATIONAL_MANAGER)

    with TestClient(app, cookies={"pdm_session": token}) as tc:
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with tc.websocket_connect("/api/ws/notifications") as ws:
                session = (
                    await db.execute(
                        select(AuthSession).where(AuthSession.user_id == user.id)
                    )
                ).scalar_one()
                session.revoked_at = datetime.now(UTC)
                await db.commit()

                ws.receive_json()  # blocks until the server closes on re-auth failure

    assert exc_info.value.code == CLOSE_UNAUTHENTICATED


@pytest.mark.asyncio
async def test_badge_scope_refreshes_on_reauth_after_region_change(db, monkeypatch):
    """A mid-session region change (no session revocation) must update the
    badge frame's scope within one (shrunk) re-auth window, not only on
    reconnect — the fix for the reviewer's "stale scope" finding
    (`notify_ws.py`'s reauth branch now reassigns `scope` from the
    freshly-reloaded user, not just checking session validity).
    """
    monkeypatch.setattr(settings, "ws_reauth_seconds", 0.1)
    # NORTH starts with 2 open alerts, CENTER with 1 — different counts so a
    # stale (NORTH) vs. refreshed (CENTER) scope produce distinguishable
    # badge counts.
    await make_open_alert(db, Region.NORTH)
    await make_open_alert(db, Region.NORTH)
    alert_center = await make_open_alert(db, Region.CENTER)
    branch_center = (
        await db.execute(select(Branch).where(Branch.id == alert_center.branch_id))
    ).scalar_one()
    user, token = await _create_session(db, Role.REGIONAL_MANAGER, region=Region.NORTH)

    with TestClient(app, cookies={"pdm_session": token}) as tc:
        with tc.websocket_connect("/api/ws/notifications") as ws:
            db_user = (await db.execute(select(User).where(User.id == user.id))).scalar_one()
            db_user.region = Region.CENTER
            await db.commit()

            # Let at least one re-auth window elapse so the server-side scope
            # is refreshed from the DB before we trigger a badge frame.
            await asyncio.sleep(0.25)

            tc.portal.call(
                bus.publish, user.id, _alert_event(alert_center, branch_center.name)
            )

            frame1 = ws.receive_json()
            frame2 = ws.receive_json()

    assert frame1["type"] == "alert"
    # Scoped to the *new* region (CENTER: 1 open alert), not the stale
    # connect-time scope (NORTH: 2 open alerts).
    assert frame2 == {"type": "badge", "open": 1}
