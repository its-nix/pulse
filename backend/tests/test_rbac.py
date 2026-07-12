import pytest
from fastapi import APIRouter
from sqlalchemy import false

from app.api.rbac import region_filter, require_roles
from app.models.fleet import Branch
from app.models.user import Role, User
from app.simulator.build import persist_fleet
from tests.helpers import login_as

# a probe route mounted just for tests
probe = APIRouter(prefix="/api/_test")


@probe.get("/national-only", dependencies=[require_roles(Role.NATIONAL_MANAGER)])
async def national_only():
    return {"ok": True}


@pytest.fixture(autouse=True)
def mount_probe():
    from app.main import app
    app.include_router(probe)
    yield
    app.router.routes = [
        r for r in app.router.routes if not getattr(r, "path", "").startswith("/api/_test")
    ]


@pytest.mark.asyncio
async def test_national_manager_allowed(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER)
    assert (await client.get("/api/_test/national-only")).status_code == 200


@pytest.mark.asyncio
async def test_technician_forbidden(client, db):
    await login_as(client, db, Role.TECHNICIAN)
    assert (await client.get("/api/_test/national-only")).status_code == 403


@pytest.mark.asyncio
async def test_anonymous_unauthorized(client):
    assert (await client.get("/api/_test/national-only")).status_code == 401


def test_region_filter():
    national = User(username="a", password_hash="x", totp_secret="s",
                    role=Role.NATIONAL_MANAGER, display_name="א")
    exec_ = User(username="b", password_hash="x", totp_secret="s",
                 role=Role.EXECUTIVE, display_name="ב")
    regional = User(username="c", password_hash="x", totp_secret="s",
                    role=Role.REGIONAL_MANAGER, region="צפון", display_name="ג")
    assert region_filter(national) is None
    assert region_filter(exec_) is None
    assert region_filter(regional).compare(Branch.region == "צפון")


def test_region_filter_null_region_fails_closed():
    """P3 guardrail (Plan 9 Task 2a): a regional/technician role with no
    region set must resolve to an always-false predicate (matches nothing),
    never `None` (which every call site reads as "no restriction")."""
    regional_no_region = User(username="d", password_hash="x", totp_secret="s",
                              role=Role.REGIONAL_MANAGER, region=None, display_name="ד")
    tech_no_region = User(username="e", password_hash="x", totp_secret="s",
                          role=Role.TECHNICIAN, region=None, display_name="ה")
    for u in (regional_no_region, tech_no_region):
        scope = region_filter(u)
        assert scope is not None
        assert scope.compare(false())


@pytest.mark.asyncio
async def test_regional_user_with_null_region_sees_no_branches(client, db):
    """Integration-level proof of the P3 guardrail: a real scoped endpoint
    (`GET /api/branches`) must return an EMPTY list for a regional_manager
    whose `region` is somehow `None`, never the whole fleet."""
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.REGIONAL_MANAGER, region=None, username="orphan")
    resp = await client.get("/api/branches")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_regional_user_with_null_region_sees_empty_overview(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.REGIONAL_MANAGER, region=None, username="orphan2")
    resp = await client.get("/api/overview")
    assert resp.status_code == 200
    body = resp.json()
    assert body["kpis"]["gateways_total"] == 0
    assert all(len(r["branches"]) == 0 for r in body["regions"])
