"""Authentication: login with throttling, DB-backed sessions, audit trail."""

from datetime import UTC, datetime, timedelta
from typing import cast

from sqlalchemy import CursorResult, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    hash_password,
    hash_token,
    new_session_token,
    totp_step_for,
    verify_password,
)
from app.models.approved_email import normalize_email
from app.models.audit import AuditLog
from app.models.user import AuthSession, User

MAX_FAILED_ATTEMPTS = 5
LOCK_MINUTES = 15

# Computed once; used to equalize timing for unknown-user login attempts.
_DUMMY_HASH = hash_password("timing-equalizer-dummy-password")


class LoginError(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def _audit(db: AsyncSession, actor: str | None, action: str, **details: object) -> None:
    db.add(AuditLog(actor=actor, action=action, details=dict(details)))


async def login(
    db: AsyncSession, *, username: str, password: str, totp_code: str
) -> tuple[User, str]:
    # `.with_for_update()`: closes the TOTP-replay TOCTOU window a plain
    # read-then-write would otherwise leave (see
    # `.superpowers/sdd/task-2-rereview.md`, HIGH finding — two concurrent
    # logins presenting the same still-valid TOTP code could both read the
    # same stale `last_totp_step`, both pass the `totp_step >
    # last_totp_step` check below, and both commit). A matched row is
    # locked for the rest of this transaction, so a second concurrent
    # `login()` for the same user blocks on this same SELECT until the
    # first commits/rolls back, then re-reads the now-updated
    # `last_totp_step` under its own lock and correctly rejects the reused
    # code. `FOR UPDATE` only takes effect on a matched row, so the
    # unknown-user path (`user is None`) below is unaffected — the
    # timing-equalizer dummy-hash branch still runs identically. Same
    # pattern as `_scoped_insight(..., for_update=True)` in
    # `app/api/insights.py`.
    user = (
        await db.execute(select(User).where(User.username == username).with_for_update())
    ).scalar_one_or_none()

    # "Email IS the username": email-provisioned accounts store the full
    # normalized email as their `username` (see `app.api.signup`/`app.api.oauth`
    # provisioning + the `f1a2b3c4d5e6` backfill), so the entered identifier may
    # be an email in any case (`Lior3226@Gmail.com`) whose stored form is the
    # normalized `lior3226@gmail.com`. The exact-match lookup above still wins
    # first, so a seeded user with a non-email username (`arik`, `dana.north`)
    # keeps logging in by that exact username; this fallback only runs when the
    # identifier didn't match verbatim AND normalizing actually changes it
    # (case/whitespace), keeping the email path case-insensitive. `.with_for_update()`
    # is preserved so the TOTP-replay TOCTOU lock still covers the matched row.
    if user is None:
        normalized = normalize_email(username)
        if normalized != username:
            user = (
                await db.execute(
                    select(User).where(User.username == normalized).with_for_update()
                )
            ).scalar_one_or_none()

    if user is None:
        verify_password(_DUMMY_HASH, password)  # equalize timing vs known-user path
        _audit(db, username, "login_failed", why="unknown_user")
        await db.commit()
        raise LoginError("bad_credentials")

    now = datetime.now(UTC)
    if user.locked_until is not None and user.locked_until > now:
        _audit(db, username, "login_locked")
        await db.commit()
        raise LoginError("locked")
    if not user.is_active:
        _audit(db, username, "login_failed", why="inactive")
        await db.commit()
        raise LoginError("inactive")

    # Plan 11 Task 3 mandate: this function is the LOCAL password+TOTP path
    # only. A `auth_provider='google'` user (Plan 11) has neither
    # `password_hash` nor `totp_secret` set — without this guard, the
    # `cast(str, ...)`s below would hand a real `None` to
    # `verify_password`/`totp_step_for` at runtime and raise an unhandled
    # `AttributeError`/crash (a 500), not a clean login rejection. Reject
    # here instead, the same way an unknown/locked/inactive user is
    # rejected. Every `auth_provider='local'` user still has both fields
    # set (unchanged invariant) — this does not weaken the local path.
    if user.auth_provider != "local" or user.password_hash is None or user.totp_secret is None:
        _audit(db, username, "login_failed", why="not_local_auth")
        await db.commit()
        raise LoginError("bad_credentials")

    # TOTP replay guard (Plan 9 Task 2c): `totp_step_for` matches `totp_code`
    # against the same ±1-step clock-skew window `verify_totp` used to, but
    # also returns WHICH step matched. A step already recorded as consumed
    # (<= `user.last_totp_step`) is rejected here even though the code is
    # still cryptographically valid — each step is usable at most once.
    #
    # `totp_secret`/`password_hash` are `str | None` at the type level as of
    # Plan 11 Task 1 (Google OAuth users have neither — see
    # `app.models.user.User` docstring). This login function is the LOCAL
    # (`auth_provider='local'`) path only, and every local user still has
    # both set (unchanged invariant); the `cast`s below document that, not
    # weaken it. A `google` user reaching this endpoint would `cast` a
    # `None` and crash on the TOTP/hash call rather than silently
    # succeed — Task 3 is responsible for keeping such a user off this path
    # entirely (its own login endpoint dispatches by `auth_provider`).
    totp_step = totp_step_for(cast(str, user.totp_secret), totp_code, now=now)
    totp_ok = totp_step is not None and (
        user.last_totp_step is None or totp_step > user.last_totp_step
    )
    credentials_ok = verify_password(cast(str, user.password_hash), password) and totp_ok
    if not credentials_ok:
        user.failed_attempts += 1
        if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            user.failed_attempts = 0
            _audit(db, username, "login_locked", lock_minutes=LOCK_MINUTES)
        else:
            _audit(db, username, "login_failed", why="bad_credentials")
        await db.commit()
        raise LoginError("bad_credentials")

    user.failed_attempts = 0
    user.locked_until = None
    user.last_totp_step = totp_step
    token = issue_session(db, user, now=now)
    _audit(db, username, "login_success")
    await db.commit()
    return user, token


def issue_session(db: AsyncSession, user: User, *, now: datetime | None = None) -> str:
    """Create + stage a `pdm_session` `AuthSession` row for `user` (caller
    commits). No credential/TOTP check happens here — the caller has
    already established trust (this module's own `login()` after its
    password+TOTP check, or Plan 11 Task 3's `app/api/oauth.py` callback
    after a validated Google identity + allowlist match). Returns the raw
    token (never persisted itself; only its sha256 hash is, same as
    `login()`'s prior inline version of this same logic, which this
    function replaces — Task 3's OAuth callback reuses this exact
    session-creation rather than duplicating or weakening it).
    """
    if now is None:
        now = datetime.now(UTC)
    token = new_session_token()
    db.add(
        AuthSession(
            token_hash=hash_token(token),
            user_id=user.id,
            expires_at=now + timedelta(minutes=settings.session_ttl_minutes),
        )
    )
    return token


async def get_session_user(db: AsyncSession, token: str) -> User | None:
    now = datetime.now(UTC)
    row = (
        await db.execute(
            select(AuthSession, User)
            .join(User, AuthSession.user_id == User.id)
            .where(AuthSession.token_hash == hash_token(token))
        )
    ).one_or_none()
    if row is None:
        return None
    session, user = row
    if session.revoked_at is not None or session.expires_at <= now or not user.is_active:
        return None
    return user


async def logout(db: AsyncSession, token: str) -> None:
    session = (
        await db.execute(
            select(AuthSession).where(AuthSession.token_hash == hash_token(token))
        )
    ).scalar_one_or_none()
    if session is not None and session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)
        _audit(db, None, "logout", session_id=session.id)
        await db.commit()


async def purge_expired_sessions(db: AsyncSession, *, now: datetime) -> int:
    """Delete `AuthSession` rows past `expires_at` (Plan 9 Task 2d, spec
    §7.3). Revocation and expiry are already enforced at read time
    (`get_session_user` above rejects an expired/revoked session on every
    request); this is pure housekeeping so the table doesn't grow
    unbounded — safe to run repeatedly, deletes only rows already unusable.
    Returns the number of rows deleted.
    """
    result = cast(
        CursorResult, await db.execute(delete(AuthSession).where(AuthSession.expires_at <= now))
    )
    await db.commit()
    return result.rowcount or 0
