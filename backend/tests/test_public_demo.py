"""Public demo mode (`PUBLIC_DEMO`, VISION Phase 0 item 3): a public,
synthetic-data instance a visitor enters with one click as a read-only
role, with the admin / self-service / OAuth surfaces switched off and the
demo state periodically re-seeded.

Default OFF: with the flag unset nothing about the existing deploy changes.
"""

from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.core.security import hash_password, new_totp_secret
from app.demo.reset import reseed_demo
from app.engine.seed_thresholds import seed_if_empty
from app.models.audit import AuditLog
from app.models.finding import Finding
from app.models.scenario import ScenarioRun
from app.models.user import AuthSession, Role, User
from tests.test_autopopulate import make_fleet, make_manager

# Every surface a public visitor must not reach: account admin, the audit
# trail, and every self-service / third-party identity flow.
_BLOCKED_PATHS = [
    "/api/allowlist",
    "/api/audit",
    "/api/auth/signup/enabled",
    "/api/auth/password-reset/enabled",
    "/api/auth/google/enabled",
    "/api/auth/google/start",
]


async def _make_user(db, username: str, role: Role) -> User:
    user = User(
        username=username,
        password_hash=hash_password("pass123!"),
        totp_secret=new_totp_secret(),
        role=role,
        display_name="הדגמה",
    )
    db.add(user)
    await db.commit()
    return user


@pytest.fixture()
def public_demo(monkeypatch):
    monkeypatch.setattr(settings, "public_demo", True)
    monkeypatch.setattr(settings, "public_demo_username", "galit.exec")


# --- default OFF ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_status_reports_disabled_by_default(client):
    resp = await client.get("/api/public-demo")
    assert resp.status_code == 200
    assert resp.json() == {"enabled": False}


@pytest.mark.asyncio
async def test_demo_login_is_404_when_disabled(client, db):
    await _make_user(db, "galit.exec", Role.EXECUTIVE)
    resp = await client.post("/api/public-demo/login")
    assert resp.status_code == 404
    assert "pdm_session" not in resp.cookies


@pytest.mark.asyncio
async def test_admin_and_signup_surfaces_untouched_when_disabled(client):
    # Unauthenticated: the normal route answers (401 / 200), not the demo 404.
    assert (await client.get("/api/allowlist")).status_code == 401
    assert (await client.get("/api/auth/signup/enabled")).status_code == 200


# --- ON --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_status_reports_enabled(client, public_demo):
    resp = await client.get("/api/public-demo")
    assert resp.json() == {"enabled": True}


@pytest.mark.asyncio
async def test_demo_login_signs_in_as_read_only_executive(client, db, public_demo):
    await _make_user(db, "galit.exec", Role.EXECUTIVE)

    resp = await client.post("/api/public-demo/login")
    assert resp.status_code == 200
    assert resp.json()["role"] == "executive"
    assert "pdm_session" in resp.cookies

    me = await client.get("/api/me")
    assert me.status_code == 200
    assert me.json()["username"] == "galit.exec"

    actions = (await db.execute(select(AuditLog.action))).scalars().all()
    assert "public_demo_login" in actions


@pytest.mark.asyncio
async def test_demo_visitor_cannot_trigger_scenarios(client, db, public_demo):
    await _make_user(db, "galit.exec", Role.EXECUTIVE)
    await client.post("/api/public-demo/login")

    resp = await client.post(
        "/api/demo/scenarios", json={"storyline": "bearing_wear", "branch_id": 1}
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_demo_login_refuses_a_non_read_only_account(client, db, public_demo, monkeypatch):
    # Misconfiguration guard: pointing PUBLIC_DEMO_USERNAME at a manager must
    # never hand every anonymous visitor a manager session.
    await _make_user(db, "arik", Role.NATIONAL_MANAGER)
    monkeypatch.setattr(settings, "public_demo_username", "arik")

    resp = await client.post("/api/public-demo/login")
    assert resp.status_code == 503
    assert "pdm_session" not in resp.cookies
    sessions = (await db.execute(select(func.count()).select_from(AuthSession))).scalar_one()
    assert sessions == 0


@pytest.mark.asyncio
async def test_demo_login_503_when_demo_user_missing(client, public_demo):
    resp = await client.post("/api/public-demo/login")
    assert resp.status_code == 503


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _BLOCKED_PATHS)
async def test_admin_and_identity_surfaces_are_404(client, public_demo, path):
    assert (await client.get(path)).status_code == 404


@pytest.mark.asyncio
async def test_blocked_surfaces_stay_404_even_for_a_signed_in_manager(client, db, public_demo):
    from tests.helpers import login_as

    await login_as(client, db, Role.NATIONAL_MANAGER, username=f"m-{uuid4()}")
    assert (await client.get("/api/allowlist")).status_code == 404
    assert (await client.get("/api/audit")).status_code == 404
    # ... while the product itself (and the manager's demo panel) still works.
    assert (await client.get("/api/demo/state")).status_code == 200


# --- periodic re-seed ------------------------------------------------------------


@pytest.mark.asyncio
async def test_reseed_replaces_demo_state_with_a_fresh_baseline(db, monkeypatch):
    monkeypatch.setattr(settings, "demo_variance", False)
    await seed_if_empty(db)
    await make_fleet(db, 12)
    await make_manager(db)

    first = await reseed_demo(db)
    assert first["scenarios_triggered"] == 11
    runs_first = set((await db.execute(select(ScenarioRun.id))).scalars().all())

    second = await reseed_demo(db)
    assert second["scenario_runs_deleted"] == 11
    assert second["scenarios_triggered"] == 11
    runs_second = set((await db.execute(select(ScenarioRun.id))).scalars().all())
    # The old runs are gone and a fresh set replaced them (not stacked on top).
    assert len(runs_second) == 11
    assert runs_first.isdisjoint(runs_second)
    open_findings = (
        await db.execute(
            select(func.count()).select_from(Finding).where(Finding.closed_at.is_(None))
        )
    ).scalar_one()
    assert open_findings >= 10
