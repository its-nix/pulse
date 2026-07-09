import pyotp
import pytest
from fastapi import APIRouter

from app.api.rbac import region_filter, require_roles
from app.core.security import hash_password, new_totp_secret
from app.models.user import Role, User

# a probe route mounted just for tests
probe = APIRouter(prefix="/api/_test")


@probe.get("/national-only", dependencies=[require_roles(Role.NATIONAL_MANAGER)])
async def national_only():
    return {"ok": True}


async def seed_and_login(client, db, role, region=None, username="u1"):
    password, secret = "pass123!", new_totp_secret()
    db.add(User(username=username, password_hash=hash_password(password),
                totp_secret=secret, role=role, region=region, display_name="בדיקה"))
    await db.commit()
    resp = await client.post("/api/auth/login", json={
        "username": username, "password": password, "totp_code": pyotp.TOTP(secret).now(),
    })
    assert resp.status_code == 200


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
    await seed_and_login(client, db, Role.NATIONAL_MANAGER)
    assert (await client.get("/api/_test/national-only")).status_code == 200


@pytest.mark.asyncio
async def test_technician_forbidden(client, db):
    await seed_and_login(client, db, Role.TECHNICIAN)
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
