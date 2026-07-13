from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.audit import AuditLog
from app.models.user import AuthSession, Role, User


@pytest.mark.asyncio
async def test_user_roundtrip(db):
    user = User(
        username="admin",
        password_hash="x",
        totp_secret="s",
        role=Role.NATIONAL_MANAGER,
        display_name="מנהל ארצי",
    )
    db.add(user)
    await db.commit()

    got = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
    assert got.role == Role.NATIONAL_MANAGER
    assert got.region is None
    assert got.is_active is True
    assert got.failed_attempts == 0


@pytest.mark.asyncio
async def test_user_roundtrip_defaults_to_local_auth_provider(db):
    """Existing local-user fixtures (password_hash+totp_secret set, no
    auth_provider passed) still work unmodified — Plan 11 Task 1 regression
    guard: adding nullable OAuth columns must not disturb the local path.
    """
    user = User(
        username="admin2",
        password_hash="x",
        totp_secret="s",
        role=Role.NATIONAL_MANAGER,
        display_name="מנהל ארצי",
    )
    db.add(user)
    await db.commit()

    got = (await db.execute(select(User).where(User.username == "admin2"))).scalar_one()
    assert got.auth_provider == "local"
    assert got.google_sub is None
    assert got.password_hash == "x"
    assert got.totp_secret == "s"


@pytest.mark.asyncio
async def test_user_google_provider_persists_with_null_local_auth_fields(db):
    """A JIT-provisioned Google OAuth user (Task 3) has no password/TOTP."""
    user = User(
        username="google:106839...",
        password_hash=None,
        totp_secret=None,
        role=Role.TECHNICIAN,
        display_name="עובד גוגל",
        auth_provider="google",
        google_sub="106839012345678901234",
    )
    db.add(user)
    await db.commit()

    got = (
        await db.execute(select(User).where(User.google_sub == "106839012345678901234"))
    ).scalar_one()
    assert got.auth_provider == "google"
    assert got.password_hash is None
    assert got.totp_secret is None
    assert got.google_sub == "106839012345678901234"


@pytest.mark.asyncio
async def test_user_google_sub_unique(db):
    db.add(User(
        username="u1", password_hash=None, totp_secret=None, role=Role.TECHNICIAN,
        display_name="a", auth_provider="google", google_sub="dup-sub",
    ))
    await db.commit()

    db.add(User(
        username="u2", password_hash=None, totp_secret=None, role=Role.TECHNICIAN,
        display_name="b", auth_provider="google", google_sub="dup-sub",
    ))
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()


@pytest.mark.asyncio
async def test_session_and_audit_roundtrip(db):
    user = User(username="u", password_hash="x", totp_secret="s",
                role=Role.TECHNICIAN, display_name="טכנאי")
    db.add(user)
    await db.flush()
    db.add(AuthSession(token_hash="th", user_id=user.id,
                       expires_at=datetime.now(UTC) + timedelta(hours=8)))
    db.add(AuditLog(actor="u", action="login_success", details={"ip": "test"}))
    await db.commit()

    sess = (await db.execute(select(AuthSession))).scalar_one()
    assert sess.revoked_at is None
    log = (await db.execute(select(AuditLog))).scalar_one()
    assert log.action == "login_success"
    assert log.details["ip"] == "test"
