import pytest
from fastapi import APIRouter

from app.api.rbac import region_filter, require_roles
from app.models.user import Role, User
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
    assert region_filter(regional) == "צפון"
