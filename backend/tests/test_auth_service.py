
import asyncio
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.security import hash_password, hash_token, new_session_token, new_totp_secret
from app.models.audit import AuditLog
from app.models.user import AuthSession, Role, User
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
async def test_login_by_email_username_is_case_insensitive(db):
    """An account whose `username` is its normalized email
    (`lior3226@gmail.com`) logs in when the entered identifier is that email in
    ANY case — `login()` falls back to `normalize_email` after the exact-match
    miss."""
    # Two independent users so each logs in with its own fresh TOTP step
    # without tripping the single-user replay guard.
    _, pw1, s1 = await make_user(db, username="lior3226@gmail.com")
    _, pw2, s2 = await make_user(db, username="dana@example.com")
    now = datetime.now(UTC)

    # Exact (already-normalized) email logs in.
    got1, t1 = await auth_svc.login(
        db, username="lior3226@gmail.com", password=pw1, totp_code=pyotp.TOTP(s1).at(now)
    )
    assert got1.username == "lior3226@gmail.com"
    assert t1

    # A DIFFERENT case + surrounding whitespace resolves to the same account —
    # `login()` falls back to `normalize_email` after the exact-match miss.
    got2, t2 = await auth_svc.login(
        db, username="  Dana@Example.COM  ", password=pw2, totp_code=pyotp.TOTP(s2).at(now)
    )
    assert got2.username == "dana@example.com"
    assert t2


@pytest.mark.asyncio
async def test_seeded_non_email_username_still_logs_in_exactly(db):
    """A seeded-style user with a NON-email username (`arik`) keeps logging in
    by that exact username — the exact-match lookup wins before the email
    fallback, and `normalize_email('arik') == 'arik'` skips the redundant
    second query."""
    _, password, secret = await make_user(db, username="arik")
    got, token = await auth_svc.login(
        db, username="arik", password=password, totp_code=pyotp.TOTP(secret).now()
    )
    assert got.username == "arik"
    assert token


@pytest.mark.asyncio
async def test_unknown_email_identifier_runs_dummy_path_and_401s(db):
    """An unknown email identifier (no exact NOR normalized match) still hits
    the timing-equalized dummy-verify path and fails as `bad_credentials` — no
    user enumeration, same error as any other unknown identifier."""
    await make_user(db, username="arik")
    with pytest.raises(auth_svc.LoginError) as exc:
        await auth_svc.login(
            db, username="Ghost@Nowhere.com", password="whatever", totp_code="000000"
        )
    assert exc.value.reason == "bad_credentials"
    actions = [a.action for a in (await db.execute(select(AuditLog))).scalars()]
    assert "login_failed" in actions


@pytest.mark.asyncio
async def test_unknown_user_same_error_as_wrong_password(db):
    await make_user(db)
    with pytest.raises(auth_svc.LoginError) as unknown_exc:
        await auth_svc.login(db, username="ghost", password="x", totp_code="000000")
    with pytest.raises(auth_svc.LoginError) as wrong_exc:
        await auth_svc.login(db, username="admin", password="x", totp_code="000000")
    assert unknown_exc.value.reason == wrong_exc.value.reason == "bad_credentials"


# --- TOTP replay prevention (Plan 9 Task 2c) --------------------------------


@pytest.mark.asyncio
async def test_totp_code_cannot_be_replayed(db):
    """The same TOTP code, valid within its window, is rejected on a second
    login — the step it consumed is recorded and can't be reused."""
    _, password, secret = await make_user(db)
    code = pyotp.TOTP(secret).now()

    _, token = await auth_svc.login(db, username="admin", password=password, totp_code=code)
    assert token

    # replay the SAME code -> rejected even though it's still in-window
    with pytest.raises(auth_svc.LoginError) as exc:
        await auth_svc.login(db, username="admin", password=password, totp_code=code)
    assert exc.value.reason == "bad_credentials"


@pytest.mark.asyncio
async def test_totp_records_consumed_step_on_success(db):
    """A successful login records the exact timestep it consumed, so the
    replay guard has a high-water mark to reject reuse against."""
    _, password, secret = await make_user(db)
    totp = pyotp.TOTP(secret)
    now = datetime.now(UTC)

    code = totp.at(now)
    await auth_svc.login(db, username="admin", password=password, totp_code=code)

    user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
    assert user.last_totp_step == totp.timecode(now)


@pytest.mark.asyncio
async def test_totp_new_later_code_accepted_when_prior_step_consumed(db):
    """A code whose step is strictly newer than the last consumed one is
    accepted — the replay guard blocks reuse (`step <= last`), not
    legitimate progression to a later step. Simulated by seeding
    `last_totp_step` one step in the PAST, then logging in with the current
    code (a strictly-later step)."""
    user, password, secret = await make_user(db)
    totp = pyotp.TOTP(secret)
    now = datetime.now(UTC)
    current_step = totp.timecode(now)

    # pretend an earlier step was already consumed
    user.last_totp_step = current_step - 1
    await db.commit()

    _, token = await auth_svc.login(
        db, username="admin", password=password, totp_code=totp.at(now)
    )
    assert token

    refreshed = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
    assert refreshed.last_totp_step == current_step


@pytest.mark.asyncio
async def test_totp_pm1_skew_still_works_for_fresh_step(db):
    """±1-step clock-skew tolerance is preserved: a code generated one step
    in the past (never yet consumed) still logs in."""
    _, password, secret = await make_user(db)
    totp = pyotp.TOTP(secret)
    now = datetime.now(UTC)
    prev_step_code = totp.at(now - timedelta(seconds=totp.interval))

    _, token = await auth_svc.login(
        db, username="admin", password=password, totp_code=prev_step_code
    )
    assert token


@pytest.mark.asyncio
async def test_totp_replay_concurrent_race_exactly_one_succeeds(db, db_url):
    """Regression for the task-2 re-review HIGH finding
    (`.superpowers/sdd/task-2-rereview.md`): two concurrent `login()` calls
    presenting the SAME still-valid TOTP code must not both succeed — the
    fix is a `SELECT ... FOR UPDATE` on the `User` row (see `login`'s
    opening comment in `app/services/auth.py`), so exactly one caller wins
    and the other blocks-then-rejects once it re-reads `last_totp_step`
    under its own lock.

    True concurrency, for real — not a monkeypatch simulation. Mirrors
    `test_convert_concurrent_race_returns_409_not_second_work_order` in
    `tests/test_insights_api.py`: calls `auth_svc.login` directly, twice,
    each on its own independent `AsyncSession`/connection against the same
    test database, scheduled together via `asyncio.gather`. Because both
    calls are genuinely concurrent coroutines on separate connections, the
    loser's own `FOR UPDATE` really blocks on Postgres's row lock until the
    winner commits — not a simulated ordering.
    """
    user, password, secret = await make_user(db)
    totp = pyotp.TOTP(secret)
    now = datetime.now(UTC)
    code = totp.at(now)
    expected_step = totp.timecode(now)

    engine = create_async_engine(db_url, poolclass=None)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def _login_on_own_session() -> tuple[str, str]:
        async with maker() as session:
            try:
                _, token = await auth_svc.login(
                    session, username="admin", password=password, totp_code=code
                )
                return "ok", token
            except auth_svc.LoginError as exc:
                return "error", exc.reason

    results = await asyncio.gather(_login_on_own_session(), _login_on_own_session())
    await engine.dispose()

    statuses = sorted(r[0] for r in results)
    assert statuses == ["error", "ok"]
    winner = next(r for r in results if r[0] == "ok")
    loser = next(r for r in results if r[0] == "error")
    assert loser[1] == "bad_credentials"
    assert winner[1]  # the winner's session token is a real, non-empty value

    # exactly one AuthSession was created, and it belongs to the winner
    sessions = (await db.execute(select(AuthSession))).scalars().all()
    assert len(sessions) == 1
    assert hash_token(winner[1]) == sessions[0].token_hash

    # the user's `last_totp_step` reflects the single consumed step, not
    # double-bumped or left stale. `user` is still tracked in `db`'s
    # identity map from `make_user` above -- a plain `select` would return
    # that same cached object without re-fetching attributes, masking the
    # other session's committed write (same pitfall called out in
    # `test_convert_concurrent_race_returns_409_not_second_work_order`).
    # `refresh()` forces a real read.
    await db.refresh(user)
    assert user.last_totp_step == expected_step


# --- expired-session purge job (Plan 9 Task 2d) -----------------------------


@pytest.mark.asyncio
async def test_purge_expired_sessions_deletes_only_expired(db):
    user, _, _ = await make_user(db)
    now = datetime.now(UTC)

    expired = AuthSession(
        token_hash=hash_token(new_session_token()),
        user_id=user.id,
        expires_at=now - timedelta(minutes=1),
    )
    valid = AuthSession(
        token_hash=hash_token(new_session_token()),
        user_id=user.id,
        expires_at=now + timedelta(hours=1),
    )
    db.add_all([expired, valid])
    await db.commit()

    deleted = await auth_svc.purge_expired_sessions(db, now=now)
    assert deleted == 1

    remaining = (await db.execute(select(AuthSession))).scalars().all()
    assert len(remaining) == 1
    assert remaining[0].expires_at > now


@pytest.mark.asyncio
async def test_purge_expired_sessions_noop_when_none_expired(db):
    user, _, _ = await make_user(db)
    now = datetime.now(UTC)
    db.add(
        AuthSession(
            token_hash=hash_token(new_session_token()),
            user_id=user.id,
            expires_at=now + timedelta(hours=1),
        )
    )
    await db.commit()

    deleted = await auth_svc.purge_expired_sessions(db, now=now)
    assert deleted == 0
    count = (await db.execute(select(func.count()).select_from(AuthSession))).scalar_one()
    assert count == 1
