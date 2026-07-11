"""Per-branch live telemetry WebSocket tests (Plan 4 Task 2, PRD §4.1 live tier).

Uses Starlette's sync `TestClient` for `websocket_connect` — the async httpx
client used by the rest of this suite (`tests/conftest.py::client`) has no
websocket support. The live handshake opens its own `SessionLocal()` rather
than going through `Depends(get_db)` (spec: no DB access inside the stream
loop), so the usual `app.dependency_overrides[get_db]` trick doesn't reach
it. Instead we monkeypatch the `app.core.db.SessionLocal` *module attribute*
to a fresh session factory pointed at the same test container — `live.py`
looks it up via `db.SessionLocal` at call time (not `from ... import
SessionLocal`), so the patch takes effect. The factory uses `NullPool` so it
never reuses an asyncpg connection across the different event loops that
TestClient's blocking portal can spin up between calls.
"""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.websockets import WebSocketDisconnect

import app.core.db as db_module
from app.api.live import CLOSE_NOT_FOUND, CLOSE_UNAUTHENTICATED, authenticate_ws, build_frame
from app.core.config import settings
from app.core.security import hash_password, hash_token, new_session_token, new_totp_secret
from app.main import app
from app.models.fleet import Branch, Equipment, MonitoringPoint
from app.models.user import AuthSession, Role, User
from app.simulator.build import persist_fleet


@pytest.fixture()
async def session_factory(db_url):
    """A NullPool session factory bound to the same test container as `db_url`.

    Separate engine object from the `db` fixture's own so it never shares a
    pooled asyncpg connection across event loops.
    """
    engine = create_async_engine(db_url, poolclass=NullPool)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


@pytest.fixture(autouse=True)
def _patch_session_local(session_factory, monkeypatch):
    """live.py resolves sessions via `db.SessionLocal` at call time; point it at the test DB."""
    monkeypatch.setattr(db_module, "SessionLocal", session_factory)


@pytest.fixture(autouse=True)
def _fast_ticks(monkeypatch):
    monkeypatch.setattr(settings, "live_tick_seconds", 0.05)


async def _create_session(
    db, role: Role, region: str | None = None, username: str = "ws-user"
) -> str:
    """Create a user + a valid auth session directly in the DB; return the raw token.

    Bypasses the login API (no httpx client involved here) — mirrors what
    `tests/helpers.py::login_as` does, minus the HTTP round trip.
    """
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
    return token


async def _branch_point_ids(db, branch_id: int) -> set[str]:
    rows = (
        await db.execute(
            select(MonitoringPoint.id)
            .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
            .where(Equipment.branch_id == branch_id)
        )
    ).scalars().all()
    return {str(pid) for pid in rows}


@pytest.mark.asyncio
async def test_national_receives_frames_with_branch_point_ids(db):
    await persist_fleet(db, seed=1)
    branch_id = (await db.execute(select(Branch.id).order_by(Branch.id).limit(1))).scalar_one()
    expected_ids = await _branch_point_ids(db, branch_id)
    token = await _create_session(db, Role.NATIONAL_MANAGER)

    with TestClient(app, cookies={"pdm_session": token}) as tc:
        with tc.websocket_connect(f"/api/ws/branch/{branch_id}") as ws:
            frame1 = ws.receive_json()
            frame2 = ws.receive_json()

    for frame in (frame1, frame2):
        assert set(frame["values"].keys()) == expected_ids
        assert expected_ids  # sanity: branch actually has points
        for value in frame["values"].values():
            assert isinstance(value, float)

    # Same point set every tick; content varies (ts always differs, values may by noise).
    assert frame1["ts"] != frame2["ts"]


@pytest.mark.asyncio
async def test_no_cookie_closes_4401(db):
    await persist_fleet(db, seed=1)
    branch_id = (await db.execute(select(Branch.id).order_by(Branch.id).limit(1))).scalar_one()

    with TestClient(app) as tc:
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with tc.websocket_connect(f"/api/ws/branch/{branch_id}") as ws:
                ws.receive_json()

    assert exc_info.value.code == CLOSE_UNAUTHENTICATED


@pytest.mark.asyncio
async def test_regional_out_of_region_closes_4404(db):
    await persist_fleet(db, seed=1)
    other = (
        await db.execute(
            select(Branch.id).where(Branch.region != "צפון").order_by(Branch.id).limit(1)
        )
    ).scalar_one()
    token = await _create_session(db, Role.REGIONAL_MANAGER, region="צפון", username="dana")

    with TestClient(app, cookies={"pdm_session": token}) as tc:
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with tc.websocket_connect(f"/api/ws/branch/{other}") as ws:
                ws.receive_json()

    assert exc_info.value.code == CLOSE_NOT_FOUND


@pytest.mark.asyncio
async def test_nonexistent_branch_closes_4404(db):
    await persist_fleet(db, seed=1)
    token = await _create_session(db, Role.NATIONAL_MANAGER)

    with TestClient(app, cookies={"pdm_session": token}) as tc:
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with tc.websocket_connect("/api/ws/branch/999999") as ws:
                ws.receive_json()

    assert exc_info.value.code == CLOSE_NOT_FOUND


@pytest.mark.asyncio
async def test_ws_frame_shows_elevated_value_under_active_run(db):
    """End-to-end (through the real WS route): a triggered scenario elevates
    the live frame's value for its equipment's point, same as the tick tier."""
    from app.demo import service
    from app.models.fleet import BuildingSystem

    await persist_fleet(db, seed=1)
    equipment_row = (
        await db.execute(
            select(Equipment.id, Equipment.branch_id).where(
                Equipment.system == BuildingSystem.HVAC, Equipment.kind == "compressor"
            ).limit(1)
        )
    ).one()
    equipment_id, branch_id = equipment_row
    point_id = (
        await db.execute(
            select(MonitoringPoint.id).where(
                MonitoringPoint.equipment_id == equipment_id,
                MonitoringPoint.parameter == "vibration_rms",
            )
        )
    ).scalar_one()
    user = User(
        username="demo-op", password_hash=hash_password("pass123!"),
        totp_secret=new_totp_secret(), role=Role.NATIONAL_MANAGER, display_name="בדיקה",
    )
    db.add(user)
    await db.flush()

    started_at = datetime.now(UTC) - timedelta(hours=1)
    await service.trigger(
        db, storyline_key="bearing_wear", branch_id=branch_id,
        equipment_id=equipment_id, warp_factor=2016.0, created_by=user.id, now=started_at,
    )
    token = await _create_session(db, Role.NATIONAL_MANAGER, username="demo-viewer")

    with TestClient(app, cookies={"pdm_session": token}) as tc:
        with tc.websocket_connect(f"/api/ws/branch/{branch_id}") as ws:
            frame = ws.receive_json()

    assert frame["values"][str(point_id)] > 7.5  # nominal 2.2 + plateaued delta ~6.0


@pytest.mark.asyncio
async def test_regional_in_region_ok(db):
    await persist_fleet(db, seed=1)
    branch_id = (
        await db.execute(
            select(Branch.id).where(Branch.region == "צפון").order_by(Branch.id).limit(1)
        )
    ).scalar_one()
    token = await _create_session(db, Role.REGIONAL_MANAGER, region="צפון", username="dana")

    with TestClient(app, cookies={"pdm_session": token}) as tc:
        with tc.websocket_connect(f"/api/ws/branch/{branch_id}") as ws:
            frame = ws.receive_json()

    assert frame["values"]


# --- pure-function / helper unit tests (fast, no container round trip needed) ---


def test_build_frame_keys_and_types():
    points = [(1, "vibration_rms", 1.0, 10, {}), (2, "supply_temp", 22.0, 11, {})]
    now = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
    frame = build_frame(points, now, seed=42)
    assert frame["ts"] == now.isoformat()
    assert set(frame["values"].keys()) == {"1", "2"}
    for v in frame["values"].values():
        assert isinstance(v, float)


def test_build_frame_deterministic_for_same_ts_and_seed():
    points = [(1, "vibration_rms", 1.0, 10, {})]
    now = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
    assert build_frame(points, now, seed=42) == build_frame(points, now, seed=42)


def test_build_frame_no_overlay_matches_no_runs_by_equipment_arg():
    """Passing an empty dict is equivalent to omitting the argument entirely."""
    points = [(1, "vibration_rms", 1.0, 10, {})]
    now = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
    with_empty = build_frame(points, now, seed=42, runs_by_equipment={})
    without_arg = build_frame(points, now, seed=42)
    assert with_empty == without_arg


def test_build_frame_applies_scenario_overlay_matching_tick_composition():
    """Live-tier consistency: build_frame's overlaid value for an ACTIVE run must
    equal what app.simulator.overlay.scenario_value itself would compute — the
    same function both tiers call."""
    from app.models.scenario import ScenarioRun, ScenarioStatus
    from app.simulator import overlay as overlay_module

    started_at = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
    now = started_at + timedelta(hours=1)
    run = ScenarioRun(
        id=1, storyline="bearing_wear", branch_id=1, equipment_id=10,
        warp_factor=2016.0, params={}, status=ScenarioStatus.ACTIVE,
        started_at=started_at, created_by=1,
    )
    points = [(1, "vibration_rms", 2.2, 10, {})]

    frame = build_frame(points, now, seed=42, runs_by_equipment={10: run})
    plain_frame = build_frame(points, now, seed=42)

    expected = overlay_module.scenario_value(
        10, "vibration_rms", plain_frame["values"]["1"], 2.2, now, {10: run}
    )
    assert frame["values"]["1"] == pytest.approx(expected)
    assert frame["values"]["1"] > plain_frame["values"]["1"]  # actually elevated


@pytest.mark.asyncio
async def test_authenticate_ws_returns_none_without_cookie():
    class _FakeWebSocket:
        cookies: dict[str, str] = {}

    assert await authenticate_ws(_FakeWebSocket()) is None
