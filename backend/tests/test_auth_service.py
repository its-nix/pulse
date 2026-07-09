
import pyotp
import pytest
from sqlalchemy import select

from app.core.security import hash_password, new_totp_secret
from app.models.audit import AuditLog
from app.models.user import Role, User
from app.services import auth as auth_svc


async def make_user(db, username="admin", password="pass123!", role=Role.NATIONAL_MANAGER):
    secret = new_totp_secret()
    user = User(username=username, password_hash=hash_password(password),
                totp_secret=secret, role=role, display_name="בדיקה")
    db.add(user)
    await db.commit()
    return user, password, secret


@pytest.mark.asyncio
async def test_login_success_returns_token_and_audits(db):
    user, password, secret = await make_user(db)
    got_user, token = await auth_svc.login(
        db, username="admin", password=password, totp_code=pyotp.TOTP(secret).now()
    )
    assert got_user.id == user.id
    assert len(token) >= 43
    actions = [a.action for a in (await db.execute(select(AuditLog))).scalars()]
    assert "login_success" in actions


@pytest.mark.asyncio
async def test_login_wrong_password_fails_and_audits(db):
    await make_user(db)
    with pytest.raises(auth_svc.LoginError) as exc:
        await auth_svc.login(db, username="admin", password="nope", totp_code="000000")
    assert exc.value.reason == "bad_credentials"
    actions = [a.action for a in (await db.execute(select(AuditLog))).scalars()]
    assert "login_failed" in actions


@pytest.mark.asyncio
async def test_login_wrong_totp_fails(db):
    _, password, _ = await make_user(db)
    with pytest.raises(auth_svc.LoginError):
        await auth_svc.login(db, username="admin", password=password, totp_code="000000")


@pytest.mark.asyncio
async def test_lockout_after_five_failures(db):
    _, password, secret = await make_user(db)
    for _ in range(5):
        with pytest.raises(auth_svc.LoginError):
            await auth_svc.login(db, username="admin", password="wrong", totp_code="000000")
    # even correct credentials are now rejected
    with pytest.raises(auth_svc.LoginError) as exc:
        await auth_svc.login(db, username="admin", password=password,
                             totp_code=pyotp.TOTP(secret).now())
    assert exc.value.reason == "locked"


@pytest.mark.asyncio
async def test_success_resets_failed_counter(db):
    _, password, secret = await make_user(db)
    for _ in range(3):
        with pytest.raises(auth_svc.LoginError):
            await auth_svc.login(db, username="admin", password="wrong", totp_code="000000")
    await auth_svc.login(db, username="admin", password=password,
                         totp_code=pyotp.TOTP(secret).now())
    user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
    assert user.failed_attempts == 0


@pytest.mark.asyncio
async def test_session_roundtrip_and_logout(db):
    _, password, secret = await make_user(db)
    _, token = await auth_svc.login(db, username="admin", password=password,
                                    totp_code=pyotp.TOTP(secret).now())
    user = await auth_svc.get_session_user(db, token)
    assert user is not None and user.username == "admin"

    await auth_svc.logout(db, token)
    assert await auth_svc.get_session_user(db, token) is None


@pytest.mark.asyncio
async def test_unknown_token_is_none(db):
    assert await auth_svc.get_session_user(db, "not-a-token") is None


@pytest.mark.asyncio
async def test_unknown_user_same_error_as_wrong_password(db):
    await make_user(db)
    with pytest.raises(auth_svc.LoginError) as unknown_exc:
        await auth_svc.login(db, username="ghost", password="x", totp_code="000000")
    with pytest.raises(auth_svc.LoginError) as wrong_exc:
        await auth_svc.login(db, username="admin", password="x", totp_code="000000")
    assert unknown_exc.value.reason == wrong_exc.value.reason == "bad_credentials"
