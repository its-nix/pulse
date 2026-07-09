from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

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
