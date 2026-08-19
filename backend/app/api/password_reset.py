"""Self-service PASSWORD RESET for LOCAL accounts — request/verify/complete.

The mirror image of `app.api.signup`, reusing every hardening that flow's
adversarial review already forced, because this is the same class of surface
(an email-keyed, enumeration-sensitive, brute-forceable credential path):

**Who can reset.** Only a self-registered LOCAL account (`auth_provider=
'local'`, resolved through the `signup_completed` audit trail by
`app.services.accounts.local_account_for_email`, since `User` has no `email`
column). A Google-only user, an unknown email, or an email-less seeded account
is simply "no local account" -> not eligible. A reset therefore can NEVER
target a Google user or an account it shouldn't, and can never escalate: the
new password lands on exactly the `user_id` bound at verify time.

**Enumeration safety (the load-bearing property, same as signup `/request`).**
`POST /request` returns a byte-identical generic 200 whether or not a local
account exists, whether or not the mailer is on, whether or not it was
rate-limited. The truth is recorded only into the audit trail
(`password_reset_requested{email, has_account, sent}`), never surfaced. The
SMTP send runs in a FastAPI `BackgroundTask` (`_send_reset_email`), AFTER the
response returns, so an eligible email does not block its response on a
blocking SMTP round-trip while an ineligible one returns instantly — closing
the LATENCY oracle that identical response bytes alone would not.

**No TOCTOU.** `/request` acquires a per-email `pg_advisory_xact_lock(
hashtext(email))` before its rate-limit check, so N concurrent requests for
the same email serialize and issue exactly one code (the same fix signup
carries). `/verify` locks the candidate code row `FOR UPDATE` and
increments+persists `attempts` BEFORE comparing, so brute force is bounded to
`MAX_CODE_ATTEMPTS` even under parallel requests. `/complete` locks the reset
session row `FOR UPDATE`, so a token can be redeemed at most once.

**Purpose-scoped codes.** Reset codes are `EmailVerificationCode` rows with
`purpose='reset'`; every query here filters on it, and every query in
`app.api.signup` filters `purpose='signup'`. A signup code can never reset a
password and a reset code can never complete a signup.

**Hashed, single-use secrets.** The emailed code is sha256-hashed
(`hash_code`), never stored in plaintext, single-use, TTL- and attempt-bounded.
The `reset_token` returned by `/verify` is raw once; only its sha256
(`hash_token`) is persisted, in `PasswordResetSession.token_hash`.

**Reset revokes other sessions.** `/complete` soft-revokes every still-active
`AuthSession` for the user (the same mechanism `app.api.allowlist`'s revoke
and `app.services.auth.logout` use) — a password reset logs out everywhere
else. It deliberately does NOT touch the user's `totp_secret`: they keep their
authenticator and re-login with the new password + their existing TOTP (this
endpoint never auto-logs-in).
"""

from __future__ import annotations

import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.signup import _password_ok
from app.core.db import SessionLocal, get_db
from app.core.ratelimit import limiter
from app.core.security import hash_password, hash_token
from app.mail.mailer import get_mailer
from app.models.approved_email import normalize_email
from app.models.audit import AuditLog
from app.models.signup import (
    CODE_TTL_MINUTES,
    MAX_CODE_ATTEMPTS,
    PASSWORD_RESET_SESSION_TTL_MINUTES,
    PURPOSE_RESET,
    EmailVerificationCode,
    PasswordResetSession,
    generate_code,
    hash_code,
)
from app.models.user import AuthSession, User
from app.services.accounts import local_account_for_email

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)

# Same window as signup `/request`: a new request within this many seconds of
# an existing live reset code is a silent no-op (still the generic 200) rather
# than issuing a second code — hammering `/request` can't spam an inbox.
_RATE_LIMIT_SECONDS = 60

# Identical for EVERY outcome of `/request` — no account-existence oracle via
# the body. Deliberately never states whether an account exists or the mailer
# is on.
_GENERIC_REQUEST_MESSAGE = "אם קיים חשבון עם סיסמה לכתובת זו, שלחנו אליה קוד לאיפוס"


class EnabledResponse(BaseModel):
    enabled: bool


class ResetRequestIn(BaseModel):
    email: str


class ResetRequestOut(BaseModel):
    message: str


class ResetVerifyIn(BaseModel):
    email: str
    code: str


class ResetVerifyOut(BaseModel):
    reset_token: str


class ResetCompleteIn(BaseModel):
    reset_token: str
    new_password: str


class ResetCompleteOut(BaseModel):
    username: str


async def _recently_requested(db: AsyncSession, email: str, *, now: datetime) -> bool:
    """True if an unconsumed, unexpired RESET code for `email` was created
    within the last `_RATE_LIMIT_SECONDS`. `email` must already be normalized.
    Scoped to `purpose='reset'` so a live signup code never rate-limits a
    reset (and vice-versa)."""
    cutoff = now - timedelta(seconds=_RATE_LIMIT_SECONDS)
    stmt = (
        select(EmailVerificationCode.id)
        .where(
            EmailVerificationCode.email == email,
            EmailVerificationCode.purpose == PURPOSE_RESET,
            EmailVerificationCode.consumed_at.is_(None),
            EmailVerificationCode.expires_at > now,
            EmailVerificationCode.created_at > cutoff,
        )
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none() is not None


async def _send_reset_email(email: str, code: str) -> None:
    """Deliver the reset code OFF the request/response path (FastAPI
    BackgroundTask — runs AFTER the response returns), mirroring
    `app.api.signup._send_code_email`: awaiting the blocking SMTP round-trip
    inline would leak account existence via response LATENCY even with a
    byte-identical body. The request session is already closed by the time
    this runs, so a send failure is audited on a FRESH `SessionLocal` (never
    the request `db`); a failure to even record it is logged and swallowed so
    the background task never crashes unhandled."""
    try:
        await get_mailer().send(
            to=email,
            subject="קוד לאיפוס סיסמה — אחזקה חזויה",
            text=f"קוד האיפוס שלך: {code}\nהקוד תקף ל-{CODE_TTL_MINUTES} דקות.",
        )
    except Exception:
        logger.exception("password reset email send failed")
        try:
            async with SessionLocal() as session:
                session.add(
                    AuditLog(action="password_reset_email_failed", details={"email": email})
                )
                await session.commit()
        except Exception:
            logger.exception("failed to audit password_reset_email_failed")


@router.get("/auth/password-reset/enabled", response_model=EnabledResponse)
async def password_reset_enabled() -> EnabledResponse:
    """Reset needs email delivery, so it keys off the exact same SMTP gate as
    signup (`get_mailer().enabled()`, equivalent to `signup_enabled()`). Uses
    this module's `get_mailer` symbol so a test monkeypatching it controls the
    gate and the send uniformly (same reasoning as signup's endpoint)."""
    return EnabledResponse(enabled=get_mailer().enabled())


@router.post("/auth/password-reset/request", response_model=ResetRequestOut)
@limiter.limit("10/minute")
async def password_reset_request(
    request: Request,
    body: ResetRequestIn,
    db: Annotated[AsyncSession, Depends(get_db)],
    background: BackgroundTasks,
) -> ResetRequestOut:
    now = datetime.now(UTC)
    email = normalize_email(body.email)
    mailer = get_mailer()  # one instance for both the gate-check and the send

    # Eligible ONLY for a resettable LOCAL account: a self-registered
    # (`auth_provider='local'`, not Google-linked) user resolved via the
    # `signup_completed` audit trail. Google-only / unknown / email-less
    # seeded accounts resolve to None -> not eligible -> no code, no email.
    account = await local_account_for_email(db, email)
    has_account = account is not None
    eligible = mailer.enabled() and has_account

    rate_limited = False
    queued = False
    if eligible:
        # Serialize concurrent `/request` for the SAME email (the pdm
        # check-then-act TOCTOU pattern): without this, N concurrent requests
        # all read "not recently requested" and all issue a code + queue a
        # send. A transaction-level advisory lock keyed on `hashtext(email)`
        # forces them one at a time (auto-released at commit/rollback); the
        # loser then sees the winner's committed code and rate-limits.
        await db.execute(select(func.pg_advisory_xact_lock(func.hashtext(email))))
        if await _recently_requested(db, email, now=now):
            rate_limited = True
        else:
            # A new request supersedes any prior unconsumed RESET code for this
            # email so at most one reset code is ever verifiable at a time.
            await db.execute(
                update(EmailVerificationCode)
                .where(
                    EmailVerificationCode.email == email,
                    EmailVerificationCode.purpose == PURPOSE_RESET,
                    EmailVerificationCode.consumed_at.is_(None),
                )
                .values(consumed_at=now)
            )
            code = generate_code()
            db.add(
                EmailVerificationCode(
                    email=email,
                    purpose=PURPOSE_RESET,
                    code_hash=hash_code(code),
                    expires_at=now + timedelta(minutes=CODE_TTL_MINUTES),
                )
            )
            # Send OFF the response path (see `_send_reset_email`) — closes the
            # timing oracle that identical response bytes alone leave open.
            background.add_task(_send_reset_email, email, code)
            queued = True

    if rate_limited:
        db.add(AuditLog(action="password_reset_rate_limited", details={"email": email}))

    # Truthful audit (`has_account`/`sent`) even though the HTTP body stays
    # generic — `sent` means "a code was issued and its send QUEUED"; the
    # actual delivery outcome is recorded separately as
    # `password_reset_email_failed`, never folded back here.
    db.add(
        AuditLog(
            action="password_reset_requested",
            details={"email": email, "has_account": has_account, "sent": queued},
        )
    )
    await db.commit()
    return ResetRequestOut(message=_GENERIC_REQUEST_MESSAGE)


@router.post("/auth/password-reset/verify", response_model=ResetVerifyOut)
@limiter.limit("20/minute")
async def password_reset_verify(
    request: Request,
    body: ResetVerifyIn,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ResetVerifyOut:
    now = datetime.now(UTC)
    email = normalize_email(body.email)

    # Row-locked so a concurrent verify against the SAME code row can't both
    # read `attempts` before either persists its increment — the cap must hold
    # under parallel brute force. The under-cap condition is part of the WHERE
    # clause, so a row already at the cap is invisible (same generic 400 as
    # "no code"). Scoped to `purpose='reset'`: a signup code is never matched.
    stmt = (
        select(EmailVerificationCode)
        .where(
            EmailVerificationCode.email == email,
            EmailVerificationCode.purpose == PURPOSE_RESET,
            EmailVerificationCode.consumed_at.is_(None),
            EmailVerificationCode.expires_at > now,
            EmailVerificationCode.attempts < MAX_CODE_ATTEMPTS,
        )
        .order_by(EmailVerificationCode.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        db.add(
            AuditLog(
                action="password_reset_verify_failed",
                details={"email": email, "reason": "no_active_code"},
            )
        )
        await db.commit()
        raise HTTPException(status_code=400, detail="invalid_code")

    # Increment + persist BEFORE comparing, on every attempt (including a
    # matching one), so brute force is bounded regardless of outcome.
    row.attempts += 1
    matched = hash_code(body.code) == row.code_hash

    if not matched:
        reason = "mismatch"
        if row.attempts >= MAX_CODE_ATTEMPTS:
            row.consumed_at = now  # terminal — no more attempts possible
            reason = "max_attempts"
        db.add(
            AuditLog(
                action="password_reset_verify_failed",
                details={"email": email, "reason": reason},
            )
        )
        await db.commit()
        raise HTTPException(status_code=400, detail="invalid_code")

    # Resolve the LOCAL account NOW and bind the reset session to its user_id,
    # so `/complete` sets the password on exactly this user (no re-mapping).
    # The account can vanish or be linked to Google in the ~10-min code window
    # -> same generic 400, code consumed, no oracle.
    account = await local_account_for_email(db, email)
    if account is None:
        row.consumed_at = now
        db.add(
            AuditLog(
                action="password_reset_verify_failed",
                details={"email": email, "reason": "no_local_account"},
            )
        )
        await db.commit()
        raise HTTPException(status_code=400, detail="invalid_code")

    row.consumed_at = now
    raw_token = secrets.token_urlsafe(32)
    db.add(
        PasswordResetSession(
            token_hash=hash_token(raw_token),
            user_id=account.id,
            expires_at=now + timedelta(minutes=PASSWORD_RESET_SESSION_TTL_MINUTES),
        )
    )
    db.add(
        AuditLog(
            action="password_reset_verified",
            details={"email": email, "user_id": account.id},
        )
    )
    await db.commit()
    return ResetVerifyOut(reset_token=raw_token)


@router.post("/auth/password-reset/complete", response_model=ResetCompleteOut)
@limiter.limit("10/minute")
async def password_reset_complete(
    request: Request,
    body: ResetCompleteIn,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ResetCompleteOut:
    """Set the new password on the reset session's bound user, revoke the
    user's other active sessions, and consume the session. Never auto-logs-in
    and never touches TOTP."""
    now = datetime.now(UTC)

    # Lock the session row so the SAME token can't be redeemed twice: a second
    # concurrent `/complete` blocks here, then re-reads it consumed below.
    session = (
        await db.execute(
            select(PasswordResetSession)
            .where(PasswordResetSession.token_hash == hash_token(body.reset_token))
            .with_for_update()
        )
    ).scalar_one_or_none()
    if session is None or not session.is_active(now):
        raise HTTPException(status_code=400, detail="invalid_reset")

    # Load + lock the bound user. A vanished user (deleted after verify) is a
    # dead flow: consume the session and reject generically.
    user = (
        await db.execute(
            select(User).where(User.id == session.user_id).with_for_update()
        )
    ).scalar_one_or_none()
    if user is None:
        session.consumed_at = now
        db.add(
            AuditLog(
                action="password_reset_failed",
                details={"user_id": session.user_id, "reason": "user_gone"},
            )
        )
        await db.commit()
        raise HTTPException(status_code=400, detail="invalid_reset")

    # Password strength — same policy as signup (`_password_ok`, min length +
    # not a single repeated char). User-correctable: the session SURVIVES for
    # a retry within its TTL (not consumed), mirroring signup's weak-password.
    if not _password_ok(body.new_password):
        db.add(
            AuditLog(
                action="password_reset_failed",
                details={"user_id": user.id, "reason": "weak_password"},
            )
        )
        await db.commit()
        raise HTTPException(status_code=422, detail="weak_password")

    user.password_hash = hash_password(body.new_password)
    # A successful reset clears any lockout so the user can log in immediately.
    user.failed_attempts = 0
    user.locked_until = None
    # TOTP is deliberately untouched — the user keeps their authenticator.

    session.consumed_at = now

    # Log the user out everywhere else: soft-revoke every still-active session
    # (same mechanism as `app.api.allowlist` revoke / `auth.logout`).
    await db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )

    db.add(
        AuditLog(
            actor=user.username,
            action="password_reset_completed",
            details={"user_id": user.id},
        )
    )
    await db.commit()
    return ResetCompleteOut(username=user.username)
