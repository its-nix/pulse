"""Self-service allowlisted registration — request/verify code endpoints
(Plan 12 Task 2, spec: self-service allowlisted registration).

**Two-phase flow, this module owns phase one:** `POST .../request` proves
nothing yet — it only decides, server-side, whether a code is worth
sending, and either way returns an IDENTICAL generic response. `POST
.../verify` proves the caller controls the emailed address by returning
the matching code, and in exchange hands back a short-lived `signup_token`
(the bridge to Task 3's `POST .../complete`, which is the only place a
`User` row is ever created). `GET .../enabled` is the config gate the
frontend button and this whole flow key off of (same optional-feature
pattern as `app.auth.google`/`app.mail.mailer`).

**Enumeration-safety is the load-bearing property of `/request` (Global
Constraints, Codex review mandate):** the HTTP response — status code,
JSON shape, and body bytes — is byte-for-byte identical whether the email
is allowlisted or not, already has an account or not, the code was just
rate-limited, or the mailer is disabled entirely. All of that nuance is
computed and recorded, but only into the audit trail
(`signup_requested{email, allowlisted, sent}`), never surfaced to the
caller. `get_mailer()` is called exactly ONCE per request and its result
reused for both the enabled-check and the actual send, so a test (or a
future caller) that swaps the mailer via `app.api.signup.get_mailer` gets
consistent behavior across the whole handler — see `signup_enabled_endpoint`
too, which uses the same `get_mailer().enabled()` call rather than the
`app.mail.mailer.signup_enabled()` convenience (that convenience calls
`app.mail.mailer.get_mailer()` directly, which a per-module monkeypatch of
`app.api.signup.get_mailer` would NOT reach).

**Already-registered detection:** `User` has no `email` column. As of
"email IS the username" an email-provisioned user's `username` IS the
normalized email, but this module still does NOT key off `username`: a
seeded/non-email account, or a Google JIT collision disambiguated to
`email-2`, would be missed, and matching `username` can't tell a genuine
account from a coincidence. Rather than guess, this module reuses the same audit-trail
mapping `app.api.allowlist`'s "Revoke-session mapping" already established
for exactly this reason: every account-creating path is required to write
an `AuditLog` row carrying `details["email"]` — `oauth_login` (Google JIT
provisioning, `app.api.oauth.google_callback`) and `signup_completed`
(Task 3's local self-registration). `app.services.accounts.email_has_account`
(shared with the Google path and Task 3's `/complete`, kept in
`app.services` to avoid a circular import) treats the existence of EITHER
row for this normalized email as proof an account already exists, and
`/request` then never emails that address (Global Constraints "one email ->
one account" — Task 3's `/complete` re-checks this at creation time too,
under a per-email advisory lock, as the authoritative guard against a race
between two flows for the same email; this check is merely the best-effort,
preferred-to-block first line, per task brief).

**Code lifecycle security (every one of these is a Codex review target):**
- Codes are compared HASHED only (`hash_code`, sha256) — the plaintext
  code is never persisted, only ever held in a local variable long enough
  to email it.
- A new `/request` supersedes any prior *unconsumed* code for the same
  email (marks it `consumed_at`) rather than leaving multiple valid codes
  live at once.
- `/verify` locks the candidate row with `SELECT ... FOR UPDATE` and
  increments+persists `attempts` BEFORE ever comparing the hash — on EVERY
  attempt, success or failure — so a concurrent brute-force run is bounded
  to `MAX_CODE_ATTEMPTS` even under parallel requests, and a request that
  happens to guess right on what would have been attempt 6 still fails
  (the cap is checked as part of the WHERE clause, not just applied
  after the fact).
- `/verify`'s failure response is a single generic `400 {"detail":
  "invalid_code"}` for every failure mode (unknown email, expired,
  consumed, wrong code, attempts exhausted) — no oracle distinguishing
  "this email never had a code" from "this code was wrong".
- The `signup_token` returned to the client is the raw, one-time value;
  only its sha256 (`hash_token`, the same primitive `AuthSession` uses)
  is ever persisted, in `SignupSession.token_hash`.

**Rate limiting (Global Constraints "Rate-limited per email"):** an
eligible `/request` that would otherwise send is instead silently no-op'd
(still the same generic 200) if an unconsumed, unexpired code for this
email was created within the last `_RATE_LIMIT_SECONDS` — hammering
`/request` cannot be used to spam an inbox, exhaust the mailer, or churn
through codes faster than a human could plausibly re-enter one.
"""

from __future__ import annotations

import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SESSION_COOKIE
from app.api.oauth import _cookie_kwargs
from app.core.db import SessionLocal, get_db
from app.core.ratelimit import limiter
from app.core.security import (
    hash_password,
    hash_token,
    new_totp_secret,
    totp_provisioning_uri,
    totp_step_for,
    verify_totp,
)
from app.mail.mailer import get_mailer
from app.models.approved_email import find_active, normalize_email
from app.models.audit import AuditLog
from app.models.signup import (
    CODE_TTL_MINUTES,
    MAX_CODE_ATTEMPTS,
    MAX_SIGNUP_TOTP_ATTEMPTS,
    PURPOSE_SIGNUP,
    SIGNUP_SESSION_TTL_MINUTES,
    EmailVerificationCode,
    SignupSession,
    generate_code,
    hash_code,
)
from app.models.user import User
from app.services.accounts import email_has_account
from app.services.auth import issue_session

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)

# A new request within this window of an existing live code is a no-op
# (still the generic 200) rather than superseding it — see module
# docstring "Rate limiting".
_RATE_LIMIT_SECONDS = 60

# Identical for every outcome of `/request` (see module docstring) —
# deliberately never mentions allowlist membership, account existence, or
# whether the mailer is even configured.
_GENERIC_REQUEST_MESSAGE = "אם הכתובת מאושרת, שלחנו אליה קוד אימות."

# No pre-existing password policy in this codebase (grep confirms), so
# `/complete` enforces this minimal one: at least this many characters and
# not a single character repeated. Deliberately conservative — the account
# also carries mandatory TOTP, so the password is a second factor, not the
# sole gate.
_MIN_PASSWORD_LENGTH = 10


def _password_ok(password: str) -> bool:
    return len(password) >= _MIN_PASSWORD_LENGTH and len(set(password)) > 1


class EnabledResponse(BaseModel):
    enabled: bool


class SignupRequestIn(BaseModel):
    email: str


class SignupRequestOut(BaseModel):
    message: str


class SignupVerifyIn(BaseModel):
    email: str
    code: str


class SignupVerifyOut(BaseModel):
    signup_token: str
    totp_provisioning_uri: str
    totp_secret: str


class SignupCompleteIn(BaseModel):
    signup_token: str
    password: str
    totp_code: str


class SignupCompleteOut(BaseModel):
    username: str


async def _recently_requested(db: AsyncSession, email: str, *, now: datetime) -> bool:
    """True if an unconsumed, unexpired code for this email was created
    within the last `_RATE_LIMIT_SECONDS` — see module docstring "Rate
    limiting". `email` must already be normalized."""
    cutoff = now - timedelta(seconds=_RATE_LIMIT_SECONDS)
    stmt = (
        select(EmailVerificationCode.id)
        .where(
            EmailVerificationCode.email == email,
            EmailVerificationCode.purpose == PURPOSE_SIGNUP,
            EmailVerificationCode.consumed_at.is_(None),
            EmailVerificationCode.expires_at > now,
            EmailVerificationCode.created_at > cutoff,
        )
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none() is not None


async def _send_code_email(email: str, code: str) -> None:
    """Deliver the verification code OFF the request/response path.

    Runs as a FastAPI `BackgroundTask` — i.e. AFTER the HTTP response has
    already been returned. This closes a timing oracle that would otherwise
    defeat `/request`'s enumeration safety: `SMTPMailer.send` does a full
    blocking SMTP connect/starttls/login/send round-trip (via
    `asyncio.to_thread`, 100s of ms), so awaiting it INLINE made an eligible
    (allowlisted + unregistered + mailer-on) email's response block on SMTP
    while every ineligible email returned instantly. The JSON body was
    byte-identical, but LATENCY leaked allowlist/registration membership; an
    attacker could probe distinct emails (per-email rate-limit is no help)
    and read membership off response time. With the send here, eligible and
    ineligible requests do the same INLINE work and return the same generic
    200 at the same speed. The only residual inline asymmetry for an eligible
    email is a single extra INSERT — negligible next to an SMTP round-trip.

    The request-scoped db session is closed by the time this runs, so a send
    failure is audited on a FRESH `SessionLocal` session (never the request's
    `db`). That audit is best-effort: a failure to even record it is logged
    and swallowed, so the background task never crashes unhandled.
    """
    try:
        await get_mailer().send(
            to=email,
            subject="קוד אימות — אחזקה חזויה",
            text=f"קוד האימות שלך: {code}\nהקוד תקף ל-{CODE_TTL_MINUTES} דקות.",
        )
    except Exception:
        logger.exception("signup verification email send failed")
        try:
            async with SessionLocal() as session:
                session.add(
                    AuditLog(action="signup_email_failed", details={"email": email})
                )
                await session.commit()
        except Exception:
            logger.exception("failed to audit signup_email_failed")


@router.get("/auth/signup/enabled", response_model=EnabledResponse)
async def signup_enabled_endpoint() -> EnabledResponse:
    return EnabledResponse(enabled=get_mailer().enabled())


@router.post("/auth/signup/request", response_model=SignupRequestOut)
@limiter.limit("10/minute")
async def signup_request(
    request: Request,
    body: SignupRequestIn,
    db: Annotated[AsyncSession, Depends(get_db)],
    background: BackgroundTasks,
) -> SignupRequestOut:
    now = datetime.now(UTC)
    email = normalize_email(body.email)
    mailer = get_mailer()  # one instance for both the gate-check and the send

    # `allowlisted` is recorded into the audit row TRUTHFULLY (module
    # docstring) even though it never reaches the HTTP response — do not
    # fold this into `eligible` for the audit detail.
    allowlisted = await find_active(db, email) is not None
    already_registered = await email_has_account(db, email)
    eligible = mailer.enabled() and allowlisted and not already_registered

    rate_limited = False
    queued = False
    if eligible:
        # Serialize concurrent `/request` for the SAME email (the pdm
        # check-then-act TOCTOU pattern the review consistently flags):
        # `email` is a NON-unique index and `_recently_requested` is a
        # lock-free SELECT, so without this N concurrent requests would all
        # read "not recently requested", all INSERT a code, and all queue a
        # send — a mail-bomb plus multiple simultaneously-live codes. A
        # transaction-level advisory lock keyed on `hashtext(email)` forces
        # them through one at a time and auto-releases at commit/rollback;
        # the second waiter then sees the first's committed code and
        # rate-limits. Acquire it BEFORE the recently-requested check.
        # Collisions between different emails hashing to the same bigint only
        # cause rare, harmless extra serialization — never a wrong answer.
        await db.execute(select(func.pg_advisory_xact_lock(func.hashtext(email))))
        if await _recently_requested(db, email, now=now):
            rate_limited = True
        else:
            # A new request supersedes any prior unconsumed code for this
            # email (Global Constraints) — invalidate before issuing the new
            # one so at most one code is ever verifiable at a time.
            await db.execute(
                update(EmailVerificationCode)
                .where(
                    EmailVerificationCode.email == email,
                    EmailVerificationCode.purpose == PURPOSE_SIGNUP,
                    EmailVerificationCode.consumed_at.is_(None),
                )
                .values(consumed_at=now)
            )
            code = generate_code()
            db.add(
                EmailVerificationCode(
                    email=email,
                    purpose=PURPOSE_SIGNUP,
                    code_hash=hash_code(code),
                    expires_at=now + timedelta(minutes=CODE_TTL_MINUTES),
                )
            )
            # Move the SMTP send OFF the response path (see `_send_code_email`):
            # it runs only AFTER this response returns, so an eligible email no
            # longer blocks its response on a blocking SMTP round-trip while
            # ineligible ones return instantly — the timing oracle is closed.
            background.add_task(_send_code_email, email, code)
            queued = True

    if rate_limited:
        db.add(AuditLog(action="signup_rate_limited", details={"email": email}))

    db.add(
        AuditLog(
            action="signup_requested",
            # `sent` now means "a code was issued and its send was QUEUED" —
            # the send itself happens post-response in the background task, so
            # its actual success/failure is recorded separately as
            # `signup_email_failed`, never folded back into this row.
            details={"email": email, "allowlisted": allowlisted, "sent": queued},
        )
    )
    await db.commit()
    return SignupRequestOut(message=_GENERIC_REQUEST_MESSAGE)


@router.post("/auth/signup/verify", response_model=SignupVerifyOut)
@limiter.limit("20/minute")
async def signup_verify(
    request: Request,
    body: SignupVerifyIn,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SignupVerifyOut:
    now = datetime.now(UTC)
    email = normalize_email(body.email)

    # Row-locked so a concurrent verify attempt against the SAME code row
    # can never both read `attempts` before either persists its increment
    # (the pdm TOCTOU pattern this project's review consistently flags) —
    # the attempts cap must hold even under parallel brute-force requests.
    # The attempts-under-cap condition is part of the WHERE clause itself
    # (not just checked after the fact), so a row already at the cap is
    # simply invisible here, same generic 400 as "no code at all".
    stmt = (
        select(EmailVerificationCode)
        .where(
            EmailVerificationCode.email == email,
            EmailVerificationCode.purpose == PURPOSE_SIGNUP,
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
                action="signup_verify_failed",
                details={"email": email, "reason": "no_active_code"},
            )
        )
        await db.commit()
        raise HTTPException(status_code=400, detail="invalid_code")

    # Increment + persist BEFORE comparing, on every attempt — including
    # this one, even if it turns out to match — so brute force is bounded
    # regardless of outcome (module docstring; Codex review mandate).
    row.attempts += 1
    matched = hash_code(body.code) == row.code_hash

    if not matched:
        reason = "mismatch"
        if row.attempts >= MAX_CODE_ATTEMPTS:
            # This was the last permitted attempt — invalidate the code
            # outright rather than leaving it technically "active but
            # uncrackable" (the WHERE clause above would already exclude
            # it, but consuming it explicitly makes the row's terminal
            # state unambiguous for anyone reading the table directly).
            row.consumed_at = now
            reason = "max_attempts"
        db.add(
            AuditLog(
                action="signup_verify_failed",
                details={"email": email, "reason": reason},
            )
        )
        await db.commit()
        raise HTTPException(status_code=400, detail="invalid_code")

    # Defense-in-depth (FIX3): the allowlist entry can be revoked in the
    # window between `/request` and `/verify` (a code lives ~10 min). The
    # code above is otherwise valid, so re-check `find_active` HERE before
    # issuing a signup_token; if the entry is no longer active, reject with
    # the SAME generic 400 and consume the code — no distinguishable error,
    # no oracle. Task 3's `/complete` re-checks `find_active` as the
    # authoritative creation-time guard; this is the earlier best-effort
    # block so a revoked holder cannot even obtain a signup_token.
    if await find_active(db, email) is None:
        row.consumed_at = now
        db.add(
            AuditLog(
                action="signup_verify_failed",
                details={"email": email, "reason": "revoked"},
            )
        )
        await db.commit()
        raise HTTPException(status_code=400, detail="invalid_code")

    row.consumed_at = now
    pending_totp_secret = new_totp_secret()
    raw_token = secrets.token_urlsafe(32)
    db.add(
        SignupSession(
            token_hash=hash_token(raw_token),
            email=email,
            pending_totp_secret=pending_totp_secret,
            expires_at=now + timedelta(minutes=SIGNUP_SESSION_TTL_MINUTES),
        )
    )
    await db.commit()
    return SignupVerifyOut(
        signup_token=raw_token,
        totp_provisioning_uri=totp_provisioning_uri(pending_totp_secret, email),
        totp_secret=pending_totp_secret,
    )


@router.post("/auth/signup/complete", response_model=SignupCompleteOut)
@limiter.limit("10/minute")
async def signup_complete(
    request: Request,
    body: SignupCompleteIn,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SignupCompleteOut:
    """Phase two: turn a verified `SignupSession` into a real `User` and
    auto-login (the ONLY place this module creates an account).

    **Role/region come VERBATIM from the live allowlist entry, never the
    request** — `SignupCompleteIn` has no role/region field, so a bogus one
    in the body is silently ignored by Pydantic; the account's `role`/
    `region` are copied from `find_active`'s `ApprovedEmail` re-read here.

    **One-email-one-account (spec §6):** the authoritative guard is step 4
    below (`email_has_account`) run UNDER a per-email transaction advisory
    lock (step 2), the same `pg_advisory_xact_lock(hashtext(email))` pattern
    `/request` uses. Two concurrent completions for the same email (two
    distinct flows/tokens) serialize on that lock; the loser then sees the
    winner's committed `signup_completed` audit row and gets `409
    already_registered`. Two completions of the SAME token additionally
    contend on the `SELECT ... FOR UPDATE` of the session row, so the second
    re-reads it consumed and gets `400 invalid_signup`.

    **Ordering of the terminal checks matters for retry-ability:** the
    allowlist-revoked (step 3) and already-registered (step 4) checks CONSUME
    the session (the flow is dead — a revoked/claimed email can never
    complete), but a wrong TOTP code (step 5) or a weak password (step 6)
    do NOT — those are user-correctable, so the session survives for a retry
    within its TTL. TOTP is checked before the password so a stolen
    `signup_token` alone (without the confirmation code) can never even
    reach password validation.

    **Immediate-replay guard:** `last_totp_step` is set to the confirmation
    code's step at creation, so that exact code cannot be replayed at the
    user's first `login()` (`app.services.auth.login`'s replay guard rejects
    a step `<= last_totp_step`).
    """
    now = datetime.now(UTC)

    # `.with_for_update()` locks the session row so two completions of the
    # SAME token can't both pass the active-check before either consumes it
    # (the pdm TOCTOU pattern) — the second blocks here, then re-reads it
    # consumed and falls into `invalid_signup` below.
    session = (
        await db.execute(
            select(SignupSession)
            .where(SignupSession.token_hash == hash_token(body.signup_token))
            .with_for_update()
        )
    ).scalar_one_or_none()
    if session is None or not session.is_active(now):
        raise HTTPException(status_code=400, detail="invalid_signup")

    email = session.email  # already normalized at `/verify`

    # Serialize concurrent completions for the SAME email (distinct
    # flows/tokens): `email_has_account` below is a lock-free SELECT over the
    # audit trail, so without this two flows could both read "no account",
    # both create a user. A transaction-level advisory lock keyed on
    # `hashtext(email)` forces them one at a time and auto-releases at
    # commit/rollback; the loser then sees the winner's committed
    # `signup_completed` row and 409s. Same pattern as `/request`.
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtext(email))))

    # Re-check the allowlist NOW — the entry can be revoked in the up-to-15-min
    # window since `/verify`. A revoked/absent entry can never register
    # (Global Constraints): consume the (now-dead) session and reject.
    entry = await find_active(db, email)
    if entry is None:
        session.consumed_at = now
        db.add(AuditLog(
            action="signup_complete_failed",
            details={"email": email, "reason": "not_allowlisted"},
        ))
        await db.commit()
        raise HTTPException(status_code=400, detail="not_allowlisted")

    # Authoritative one-email-one-account guard (see docstring) — an account
    # may have been claimed meanwhile by a Google login or a racing
    # completion. The session is dead either way: consume it and 409.
    if await email_has_account(db, email):
        session.consumed_at = now
        db.add(AuditLog(
            action="signup_complete_failed",
            details={"email": email, "reason": "already_registered"},
        ))
        await db.commit()
        raise HTTPException(status_code=409, detail="already_registered")

    # Confirmed TOTP before activation (Global Constraints). A wrong code is
    # user-correctable — do NOT consume the session, let them retry the code
    # within the session TTL. Checked before the password so a stolen
    # `signup_token` alone cannot proceed. BUT bound the guessing (spec
    # invariant #4): the session is already `SELECT ... FOR UPDATE`-locked, so
    # increment+persist `totp_attempts` on each wrong code and, once it hits
    # `MAX_SIGNUP_TOTP_ATTEMPTS`, CONSUME the session so further tries (even
    # with the correct code) get `invalid_signup` instead of unlimited retries
    # for the full 15-min TTL. A correct code below the cap never touches the
    # counter and completes normally.
    if not verify_totp(session.pending_totp_secret, body.totp_code):
        session.totp_attempts += 1
        reason = "invalid_totp"
        if session.totp_attempts >= MAX_SIGNUP_TOTP_ATTEMPTS:
            session.consumed_at = now
            reason = "max_totp_attempts"
        db.add(AuditLog(
            action="signup_complete_failed",
            details={"email": email, "reason": reason},
        ))
        await db.commit()
        raise HTTPException(status_code=400, detail="invalid_totp")

    # Password strength — also user-correctable, session survives for retry.
    if not _password_ok(body.password):
        db.add(AuditLog(
            action="signup_complete_failed",
            details={"email": email, "reason": "weak_password"},
        ))
        await db.commit()
        raise HTTPException(status_code=422, detail="weak_password")

    # "Email IS the username": the account's login identifier is the full
    # normalized email, not a local-part derivation. `email` is already
    # normalized (from `/verify`) and unique per the one-email-one-account
    # invariant — the authoritative `email_has_account` 409 guard above has
    # already run under the per-email advisory lock, so no `_unique_username`
    # disambiguation is needed (and a residual `username == email` collision
    # would mean an account already exists, which that guard rejects).
    username = normalize_email(email)
    user = User(
        username=username,
        display_name=email,
        role=entry.role,  # VERBATIM from the allowlist, never the request
        region=entry.region,
        auth_provider="local",
        password_hash=hash_password(body.password),
        totp_secret=session.pending_totp_secret,
        # Confirmation code's step, so it can't be replayed at first login.
        last_totp_step=totp_step_for(session.pending_totp_secret, body.totp_code, now=now),
    )
    db.add(user)
    try:
        await db.flush()  # assigns user.id
    except IntegrityError:
        # The `email_has_account` guard above keys off the AUDIT trail, not the
        # `users` table, so a `User` whose `username` already equals this email
        # but that has NO `signup_completed`/`oauth_login` row (seeded, imported
        # or hand-migrated) slips past the 409 and only collides here on the
        # `username` unique index. Turn that into the SAME clean 409 the
        # audit-trail guard raises rather than a 500. Roll back the failed
        # flush (which also releases the per-email advisory lock this ran
        # under); the account already exists, so the session is dead anyway.
        await db.rollback()
        raise HTTPException(status_code=409, detail="already_registered") from None

    session.consumed_at = now
    # This `signup_completed` row (with the normalized email) is ALSO how
    # `email_has_account`/`local_account_for_email` detect this account later
    # — the one-email-one-account mapping for the Google path.
    db.add(AuditLog(
        actor=username,
        action="signup_completed",
        details={"email": email, "user_id": user.id, "role": entry.role.value},
    ))

    # Auto-login: same `pdm_session` cookie + flags login/oauth use (reused
    # `issue_session` + `_cookie_kwargs`, never duplicated).
    token = issue_session(db, user, now=now)
    await db.commit()

    response.set_cookie(SESSION_COOKIE, token, **_cookie_kwargs())
    return SignupCompleteOut(username=username)
