"""Migration backfill tests (`f1a2b3c4d5e6` — email IS the login username).

Exercise the EXACT function the migration runs
(`app.services.username_backfill.backfill_email_usernames`), driven the same
way the migration drives it: a synchronous `Connection` obtained via
`AsyncConnection.run_sync` (mirrors `op.get_bind()` inside
`migrations/env.py`'s `run_sync`). Covers: local-part -> email backfill from a
`signup_completed` row and an `oauth_login` row, seeded users (no audit row)
left untouched, an already-email username as an idempotent no-op, a username
collision skipped rather than crashing, and a corrupted `user_id` skipped.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.security import hash_password, new_totp_secret
from app.models.audit import AuditLog
from app.models.user import Role, User
from app.services.username_backfill import backfill_email_usernames


async def _make_user(db, username: str, *, auth_provider: str = "local") -> User:
    user = User(
        username=username,
        display_name=username,
        role=Role.TECHNICIAN,
        region="north",
        auth_provider=auth_provider,
        password_hash=hash_password("localpass99") if auth_provider == "local" else None,
        totp_secret=new_totp_secret() if auth_provider == "local" else None,
    )
    db.add(user)
    await db.flush()
    return user


async def _audit(db, action: str, *, user_id, email: str) -> None:
    db.add(AuditLog(action=action, details={"email": email, "user_id": user_id}))


async def _run_backfill(db_url: str) -> int:
    """Run the migration's backfill against the test DB the same way the
    migration does (a sync Connection via `run_sync`), committing its work."""
    engine = create_async_engine(db_url, poolclass=None)
    async with engine.begin() as conn:
        count = await conn.run_sync(backfill_email_usernames)
    await engine.dispose()
    return count


@pytest.mark.asyncio
async def test_backfill_signup_and_oauth_users_get_email_usernames(db, db_url):
    """A local self-registered user (local-part username + `signup_completed`
    row) and a Google user (`oauth_login` row) both get their username
    repointed to the full email."""
    local = await _make_user(db, "hire", auth_provider="local")
    google = await _make_user(db, "person", auth_provider="google")
    await _audit(db, "signup_completed", user_id=local.id, email="hire@example.com")
    await _audit(db, "oauth_login", user_id=google.id, email="Person@Example.com")
    await db.commit()

    count = await _run_backfill(db_url)
    assert count == 2

    db.expunge_all()
    local = (await db.execute(select(User).where(User.id == local.id))).scalar_one()
    google = (await db.execute(select(User).where(User.id == google.id))).scalar_one()
    assert local.username == "hire@example.com"
    assert google.username == "person@example.com"  # normalized (lowercased)


@pytest.mark.asyncio
async def test_backfill_leaves_seeded_users_untouched(db, db_url):
    """A seeded demo user (`arik`) has NO account-creation audit row, so the
    backfill never touches it."""
    await _make_user(db, "arik", auth_provider="local")
    await db.commit()

    count = await _run_backfill(db_url)
    assert count == 0

    db.expunge_all()
    user = (await db.execute(select(User).where(User.username == "arik"))).scalar_one()
    assert user.username == "arik"


@pytest.mark.asyncio
async def test_backfill_already_email_username_is_idempotent_noop(db, db_url):
    """A user whose username is ALREADY the email (e.g. user id=9 hand-migrated
    before this migration) is a no-op — not counted, not rewritten."""
    user = await _make_user(db, "lior3226@gmail.com", auth_provider="local")
    await _audit(db, "signup_completed", user_id=user.id, email="lior3226@gmail.com")
    await db.commit()

    count = await _run_backfill(db_url)
    assert count == 0

    db.expunge_all()
    user = (await db.execute(select(User).where(User.id == user.id))).scalar_one()
    assert user.username == "lior3226@gmail.com"

    # Running it a SECOND time is still a no-op (idempotent).
    assert await _run_backfill(db_url) == 0


@pytest.mark.asyncio
async def test_backfill_skips_username_collision_without_crashing(db, db_url):
    """If the target email is already taken as a username by a DIFFERENT user,
    the collision is skipped — the migration must never crash on the unique
    index."""
    occupier = await _make_user(db, "taken@example.com", auth_provider="local")
    other = await _make_user(db, "b-local", auth_provider="google")
    # `other`'s audit row would map it onto `taken@example.com` — already used.
    await _audit(db, "oauth_login", user_id=other.id, email="taken@example.com")
    await db.commit()

    count = await _run_backfill(db_url)
    assert count == 0  # skipped on collision, no crash

    db.expunge_all()
    occupier = (await db.execute(select(User).where(User.id == occupier.id))).scalar_one()
    other = (await db.execute(select(User).where(User.id == other.id))).scalar_one()
    assert occupier.username == "taken@example.com"
    assert other.username == "b-local"  # unchanged


@pytest.mark.asyncio
async def test_backfill_long_email_no_truncation(db, db_url):
    """A `signup_completed` row carrying a 200-char email backfills the username
    without truncating or crashing — the migration widens `users.username` to
    String(256) BEFORE this backfill runs, so a long email fits."""
    long_email = "a" * 200 + "@example.com"
    assert len(long_email) > 64
    user = await _make_user(db, "longlocal", auth_provider="local")
    await _audit(db, "signup_completed", user_id=user.id, email=long_email)
    await db.commit()

    count = await _run_backfill(db_url)
    assert count == 1

    db.expunge_all()
    user = (await db.execute(select(User).where(User.id == user.id))).scalar_one()
    assert user.username == long_email  # already lowercase; not truncated
    assert len(user.username) == len(long_email)


@pytest.mark.asyncio
async def test_backfill_skips_corrupted_user_id(db, db_url):
    """A corrupted/non-numeric `details.user_id` is skipped, not fatal — a
    valid row in the same batch still applies."""
    valid = await _make_user(db, "good", auth_provider="local")
    await _audit(db, "signup_completed", user_id="not-a-number", email="junk@example.com")
    await _audit(db, "signup_completed", user_id=valid.id, email="good@example.com")
    await db.commit()

    count = await _run_backfill(db_url)
    assert count == 1

    db.expunge_all()
    valid = (await db.execute(select(User).where(User.id == valid.id))).scalar_one()
    assert valid.username == "good@example.com"
