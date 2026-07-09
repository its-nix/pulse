import pyotp
import pytest

from app.core.security import hash_password, new_totp_secret
from app.models.user import Role, User


async def seed_user(db, username="admin", password="pass123!"):
    secret = new_totp_secret()
    db.add(User(username=username, password_hash=hash_password(password),
                totp_secret=secret, role=Role.NATIONAL_MANAGER, display_name="מנהל"))
    await db.commit()
    return password, secret


@pytest.mark.asyncio
async def test_login_sets_cookie_and_me_works(client, db):
    password, secret = await seed_user(db)
    resp = await client.post("/api/auth/login", json={
        "username": "admin", "password": password, "totp_code": pyotp.TOTP(secret).now(),
    })
    assert resp.status_code == 200
    assert resp.json()["role"] == "national_manager"
    assert "pdm_session" in resp.cookies

    set_cookie = resp.headers["set-cookie"]
    assert "HttpOnly" in set_cookie
    assert "SameSite=strict" in set_cookie.replace("Strict", "strict")
    assert "Path=/" in set_cookie
    assert "Max-Age=" in set_cookie

    me = await client.get("/api/me")
    assert me.status_code == 200
    assert me.json()["username"] == "admin"


@pytest.mark.asyncio
async def test_login_oversized_username_is_422_not_500(client):
    resp = await client.post("/api/auth/login", json={
        "username": "x" * 300, "password": "p", "totp_code": "000000",
    })
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_login_bad_credentials_401(client, db):
    await seed_user(db)
    resp = await client.post("/api/auth/login", json={
        "username": "admin", "password": "wrong", "totp_code": "000000",
    })
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_me_without_cookie_401(client):
    resp = await client.get("/api/me")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_logout_invalidates_session(client, db):
    password, secret = await seed_user(db)
    await client.post("/api/auth/login", json={
        "username": "admin", "password": password, "totp_code": pyotp.TOTP(secret).now(),
    })
    resp = await client.post("/api/auth/logout")
    assert resp.status_code == 204
    assert (await client.get("/api/me")).status_code == 401
