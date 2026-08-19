"""Self-service password-reset endpoint tests (RISKY — auth/credential
surface; mirrors `test_signup_*`'s adversarial approach).

No real mailer/SMTP is ever used — `FakeMailer` is injected by monkeypatching
`app.api.password_reset.get_mailer` (the exact symbol the handlers resolve),
the same approach `test_signup_request_verify.py` uses.

Adversarial properties under test (the "Codex WILL attack" list):
- `/request`'s HTTP response is byte-identical across local-account,
  Google-only, unknown, and mailer-disabled inputs — no oracle; a code is
  emailed (backgrounded) ONLY for a resettable local account.
- `/verify` attempts are bounded even against the right code once capped.
- A `purpose='signup'` code can't be used at reset `/verify` and vice-versa.
- A weak new password is rejected 422, password unchanged.
- `/complete` revokes the user's OTHER active sessions and leaves TOTP intact.
- The rate limiter can't be bypassed; two concurrent `/request` issue one code.
- reset_token is returned raw, stored hashed; a completed reset lets the NEW
  password log in and the OLD one no longer does.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.password_reset as reset_module
from app.core.security import hash_password, hash_token, new_totp_secret
from app.models.approved_email import normalize_email
from app.models.audit import AuditLog
from app.models.signup import (
    MAX_CODE_ATTEMPTS,
    PURPOSE_RESET,
    PURPOSE_SIGNUP,
    EmailVerificationCode,
    PasswordResetSession,
    hash_code,
)
from app.models.user import AuthSession, Role, User
from app.services import auth as auth_svc
from tests.helpers import fake_request

ENABLED = "/api/auth/password-reset/enabled"
REQUEST = "/api/auth/password-reset/request"
VERIFY = "/api/auth/password-reset/verify"
COMPLETE = "/api/auth/password-reset/complete"

GENERIC_MESSAGE = "אם קיים חשבון עם סיסמה לכתובת זו, שלחנו אליה קוד לאיפוס"
OLD_PASSWORD = "old-password-1"
NEW_PASSWORD = "brand-new-pass-9"


class FakeMailer:
    def __init__(self, *, enabled: bool = True, raise_on_send: bool = False) -> None:
        self._enabled = enabled
        self.raise_on_send = raise_on_send
        self.sent: list[tuple[str, str, str]] = []

    def enabled(self) -> bool:
        return self._enabled

    async def send(self, *, to: str, subject: str, text: str) -> None:
        if self.raise_on_send:
            raise RuntimeError("smtp down")
        self.sent.append((to, subject, text))


def _install_mailer(monkeypatch: pytest.MonkeyPatch, mailer: FakeMailer) -> None:
    monkeypatch.setattr(reset_module, "get_mailer", lambda: mailer)


def _extract_code(text: str) -> str:
    return text.splitlines()[0].rsplit(": ", 1)[1].strip()


async def _make_local_account(
    db, email: str, *, username: str | None = None, password: str = OLD_PASSWORD,
    role: Role = Role.TECHNICIAN, region: str | None = "north",
) -> tuple[User, str]:
    """Create a self-registered LOCAL account the way
    `local_account_for_email` detects it: a `local` `User` PLUS a
    `signup_completed` audit row mapping the normalized email -> user_id.
    Returns `(user, totp_secret)`."""
    norm = normalize_email(email)
    secret = new_totp_secret()
    user = User(
        username=username or norm.split("@")[0],
        password_hash=hash_password(password),
        totp_secret=secret,
        role=role,
        region=region,
        display_name=norm,
        auth_provider="local",
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    db.add(AuditLog(
        action="signup_completed",
        details={"email": norm, "user_id": user.id, "role": role.value},
    ))
    await db.commit()
    return user, secret


async def _make_google_account(db, email: str) -> None:
    """A Google-only account for `email` — an `oauth_login` audit row and a
    `google` User. NOT resettable (no local password)."""
    norm = normalize_email(email)
    user = User(
        username=norm.split("@")[0], role=Role.TECHNICIAN, region="north",
        display_name=norm, auth_provider="google", google_sub=f"sub-{norm}",
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    db.add(AuditLog(action="oauth_login", details={"email": norm, "user_id": user.id}))
    await db.commit()


async def _request_verify(client, db, monkeypatch, email: str) -> str:
    """Drive `/request` + `/verify` against a resettable account, returning the
    raw reset_token."""
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)
    r = await client.post(REQUEST, json={"email": email})
    assert r.status_code == 200
    code = _extract_code(mailer.sent[0][2])
    r = await client.post(VERIFY, json={"email": email, "code": code})
    assert r.status_code == 200
    return r.json()["reset_token"]


# ----------------------------------------------------------------- enabled --


@pytest.mark.asyncio
async def test_enabled_reflects_mailer(client, monkeypatch):
    _install_mailer(monkeypatch, FakeMailer(enabled=True))
    assert (await client.get(ENABLED)).json() == {"enabled": True}
    _install_mailer(monkeypatch, FakeMailer(enabled=False))
    assert (await client.get(ENABLED)).json() == {"enabled": False}


# ----------------------------------------------------------------- request --


@pytest.mark.asyncio
async def test_request_local_account_emails_one_code(client, db, monkeypatch):
    await _make_local_account(db, "Hire@Example.com")
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)

    r = await client.post(REQUEST, json={"email": "Hire@Example.com"})
    assert r.status_code == 200
    assert r.json() == {"message": GENERIC_MESSAGE}

    # Backgrounded send ran (ASGITransport runs FastAPI background tasks).
    assert len(mailer.sent) == 1
    to, subject, text = mailer.sent[0]
    assert to == "hire@example.com"
    assert "איפוס" in subject
    code = _extract_code(text)
    assert len(code) == 8

    row = (await db.execute(
        select(EmailVerificationCode).where(
            EmailVerificationCode.email == "hire@example.com"
        )
    )).scalar_one()
    assert row.purpose == PURPOSE_RESET
    assert row.code_hash == hash_code(code)
    assert row.consumed_at is None


@pytest.mark.asyncio
async def test_request_responses_identical_across_ineligible_cases(client, db, monkeypatch):
    """Enumeration safety: response bytes IDENTICAL for unknown, Google-only,
    and mailer-disabled inputs — and no email is ever sent."""
    await _make_google_account(db, "google-only@example.com")
    await _make_local_account(db, "disabled-case@example.com", username="disabledcase")

    cases = {
        "unknown": ("nobody@example.com", True),
        "google-only": ("google-only@example.com", True),
        "mailer-disabled": ("disabled-case@example.com", False),
    }
    responses: dict[str, bytes] = {}
    for label, (email, enabled) in cases.items():
        mailer = FakeMailer(enabled=enabled)
        _install_mailer(monkeypatch, mailer)
        r = await client.post(REQUEST, json={"email": email})
        assert r.status_code == 200
        responses[label] = r.content
        assert mailer.sent == [], f"{label} must never send"

    assert len(set(responses.values())) == 1  # byte-for-byte identical

    # No reset codes were created for any of these.
    assert (await db.execute(
        select(EmailVerificationCode).where(EmailVerificationCode.purpose == PURPOSE_RESET)
    )).scalars().all() == []


@pytest.mark.asyncio
async def test_request_audit_records_has_account_truthfully(client, db, monkeypatch):
    _install_mailer(monkeypatch, FakeMailer(enabled=True))

    await client.post(REQUEST, json={"email": "ghost@example.com"})
    row = (await db.execute(
        select(AuditLog).where(
            AuditLog.action == "password_reset_requested",
            AuditLog.details["email"].astext == "ghost@example.com",
        )
    )).scalar_one()
    assert row.details == {"email": "ghost@example.com", "has_account": False, "sent": False}

    await _make_local_account(db, "real@example.com")
    await client.post(REQUEST, json={"email": "real@example.com"})
    row = (await db.execute(
        select(AuditLog).where(
            AuditLog.action == "password_reset_requested",
            AuditLog.details["email"].astext == "real@example.com",
        )
    )).scalar_one()
    assert row.details == {"email": "real@example.com", "has_account": True, "sent": True}


@pytest.mark.asyncio
async def test_request_rate_limited_within_60s(client, db, monkeypatch):
    await _make_local_account(db, "rapid@example.com")
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)

    r1 = await client.post(REQUEST, json={"email": "rapid@example.com"})
    assert r1.status_code == 200
    assert len(mailer.sent) == 1

    r2 = await client.post(REQUEST, json={"email": "rapid@example.com"})
    assert r2.status_code == 200
    assert r2.json() == {"message": GENERIC_MESSAGE}
    assert len(mailer.sent) == 1  # no second email

    rl = (await db.execute(
        select(AuditLog).where(AuditLog.action == "password_reset_rate_limited")
    )).scalars().all()
    assert len(rl) == 1
    assert rl[0].details["email"] == "rapid@example.com"


@pytest.mark.asyncio
async def test_request_send_is_backgrounded_not_awaited_inline(db, monkeypatch):
    """The SMTP send MUST be queued as a BackgroundTask (runs post-response),
    not awaited inline — else response latency leaks account existence."""
    await _make_local_account(db, "bg@example.com")
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)

    background = BackgroundTasks()
    resp = await reset_module.password_reset_request(
        fake_request(), reset_module.ResetRequestIn(email="bg@example.com"), db, background
    )
    assert resp.message == GENERIC_MESSAGE
    assert mailer.sent == []  # nothing sent inline
    assert len(background.tasks) == 1

    await background()  # FastAPI runs this after the response
    assert len(mailer.sent) == 1
    assert mailer.sent[0][0] == "bg@example.com"


@pytest.mark.asyncio
async def test_request_concurrent_same_email_issues_one_code(db, db_url, monkeypatch):
    """FIX (rate-limit TOCTOU): two genuinely concurrent `/request` for the
    same email, each on its own session/connection, must produce EXACTLY ONE
    reset code and ONE queued send — the advisory lock serializes them."""
    await _make_local_account(db, "race@example.com")
    _install_mailer(monkeypatch, FakeMailer(enabled=True))

    engine = create_async_engine(db_url, poolclass=None)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def _one() -> BackgroundTasks:
        async with maker() as session:
            bg = BackgroundTasks()
            await reset_module.password_reset_request(
                fake_request(), reset_module.ResetRequestIn(email="race@example.com"), session, bg
            )
            return bg

    bg1, bg2 = await asyncio.gather(_one(), _one())
    await engine.dispose()

    rows = (await db.execute(
        select(EmailVerificationCode).where(EmailVerificationCode.email == "race@example.com")
    )).scalars().all()
    assert len(rows) == 1
    assert len(bg1.tasks) + len(bg2.tasks) == 1
    rl = (await db.execute(
        select(AuditLog).where(AuditLog.action == "password_reset_rate_limited")
    )).scalars().all()
    assert len(rl) == 1


# ------------------------------------------------------------------ verify --


@pytest.mark.asyncio
async def test_verify_correct_code_returns_reset_token_bound_to_user(client, db, monkeypatch):
    email = "verify-ok@example.com"
    user, _ = await _make_local_account(db, email)
    token = await _request_verify(client, db, monkeypatch, email)

    code_row = (await db.execute(
        select(EmailVerificationCode).where(EmailVerificationCode.email == email)
    )).scalar_one()
    assert code_row.consumed_at is not None

    sess = (await db.execute(
        select(PasswordResetSession).where(
            PasswordResetSession.token_hash == hash_token(token)
        )
    )).scalar_one()
    assert sess.user_id == user.id  # bound at verify time
    assert sess.consumed_at is None


@pytest.mark.asyncio
async def test_verify_wrong_code_400_and_increments_attempts(client, db, monkeypatch):
    email = "wrong@example.com"
    await _make_local_account(db, email)
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)
    await client.post(REQUEST, json={"email": email})
    code = _extract_code(mailer.sent[0][2])
    wrong = "ZZZZZZZZ" if code != "ZZZZZZZZ" else "YYYYYYYY"

    r = await client.post(VERIFY, json={"email": email, "code": wrong})
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_code"}

    row = (await db.execute(
        select(EmailVerificationCode).where(EmailVerificationCode.email == email)
    )).scalar_one()
    assert row.attempts == 1
    assert row.consumed_at is None


@pytest.mark.asyncio
async def test_verify_five_attempts_kill_the_code(client, db, monkeypatch):
    email = "fivestrikes@example.com"
    await _make_local_account(db, email)
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)
    await client.post(REQUEST, json={"email": email})
    code = _extract_code(mailer.sent[0][2])
    wrong = "ZZZZZZZZ" if code != "ZZZZZZZZ" else "YYYYYYYY"

    for _ in range(MAX_CODE_ATTEMPTS):
        assert (await client.post(VERIFY, json={"email": email, "code": wrong})).status_code == 400

    # 6th attempt, even with the RIGHT code, must fail.
    r = await client.post(VERIFY, json={"email": email, "code": code})
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_code"}

    row = (await db.execute(
        select(EmailVerificationCode).where(EmailVerificationCode.email == email)
    )).scalar_one()
    assert row.attempts == MAX_CODE_ATTEMPTS
    assert row.consumed_at is not None
    assert (await db.execute(select(PasswordResetSession))).scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_verify_expired_code_400(client, db, monkeypatch):
    email = "expired@example.com"
    await _make_local_account(db, email)
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)
    await client.post(REQUEST, json={"email": email})
    code = _extract_code(mailer.sent[0][2])

    row = (await db.execute(
        select(EmailVerificationCode).where(EmailVerificationCode.email == email)
    )).scalar_one()
    row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await db.commit()

    r = await client.post(VERIFY, json={"email": email, "code": code})
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_code"}


@pytest.mark.asyncio
async def test_verify_consumed_code_400(client, db, monkeypatch):
    email = "reuse@example.com"
    await _make_local_account(db, email)
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)
    await client.post(REQUEST, json={"email": email})
    code = _extract_code(mailer.sent[0][2])

    assert (await client.post(VERIFY, json={"email": email, "code": code})).status_code == 200
    r2 = await client.post(VERIFY, json={"email": email, "code": code})
    assert r2.status_code == 400
    assert r2.json() == {"detail": "invalid_code"}


@pytest.mark.asyncio
async def test_verify_unknown_email_generic_400(client, db):
    r = await client.post(VERIFY, json={"email": "never@example.com", "code": "ABCD2345"})
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_code"}


@pytest.mark.asyncio
async def test_verify_account_vanished_after_request_generic_400(client, db, monkeypatch):
    """If the local account stops being resettable between `/request` and
    `/verify` (deleted / linked to Google), the valid code must NOT verify —
    same generic 400, code consumed, no reset session."""
    email = "vanish@example.com"
    user, _ = await _make_local_account(db, email)
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)
    await client.post(REQUEST, json={"email": email})
    code = _extract_code(mailer.sent[0][2])

    # Link the account to Google -> no longer a resettable local account.
    user.google_sub = "linked-now"
    await db.commit()

    r = await client.post(VERIFY, json={"email": email, "code": code})
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_code"}
    assert (await db.execute(select(PasswordResetSession))).scalar_one_or_none() is None
    code_row = (await db.execute(
        select(EmailVerificationCode).where(EmailVerificationCode.email == email)
    )).scalar_one()
    assert code_row.consumed_at is not None


# ----------------------------------------------------- purpose isolation --


@pytest.mark.asyncio
async def test_signup_code_cannot_be_used_at_reset_verify(client, db):
    """A `purpose='signup'` code is invisible to reset `/verify`."""
    email = "cross1@example.com"
    await _make_local_account(db, email)
    now = datetime.now(UTC)
    db.add(EmailVerificationCode(
        email=normalize_email(email), purpose=PURPOSE_SIGNUP,
        code_hash=hash_code("ABCD2345"), expires_at=now + timedelta(minutes=10),
    ))
    await db.commit()

    r = await client.post(VERIFY, json={"email": email, "code": "ABCD2345"})
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_code"}
    # The signup code was untouched (not consumed, no attempt burned).
    row = (await db.execute(
        select(EmailVerificationCode).where(EmailVerificationCode.purpose == PURPOSE_SIGNUP)
    )).scalar_one()
    assert row.attempts == 0
    assert row.consumed_at is None


@pytest.mark.asyncio
async def test_reset_code_cannot_be_used_at_signup_verify(client, db):
    """A `purpose='reset'` code is invisible to signup `/verify`."""
    email = "cross2@example.com"
    now = datetime.now(UTC)
    db.add(EmailVerificationCode(
        email=normalize_email(email), purpose=PURPOSE_RESET,
        code_hash=hash_code("ABCD2345"), expires_at=now + timedelta(minutes=10),
    ))
    await db.commit()

    r = await client.post("/api/auth/signup/verify", json={"email": email, "code": "ABCD2345"})
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_code"}
    row = (await db.execute(
        select(EmailVerificationCode).where(EmailVerificationCode.purpose == PURPOSE_RESET)
    )).scalar_one()
    assert row.attempts == 0
    assert row.consumed_at is None


# ---------------------------------------------------------------- complete --


@pytest.mark.asyncio
async def test_complete_sets_new_password_old_stops_working(client, db, monkeypatch):
    email = "full@example.com"
    user, secret = await _make_local_account(db, email, username="fulluser")
    token = await _request_verify(client, db, monkeypatch, email)

    r = await client.post(COMPLETE, json={"reset_token": token, "new_password": NEW_PASSWORD})
    assert r.status_code == 200
    assert r.json() == {"username": "fulluser"}

    # No auto-login cookie (they must re-login).
    assert "pdm_session" not in r.cookies

    sess = (await db.execute(
        select(PasswordResetSession).where(PasswordResetSession.token_hash == hash_token(token))
    )).scalar_one()
    assert sess.consumed_at is not None

    audit = (await db.execute(
        select(AuditLog).where(AuditLog.action == "password_reset_completed")
    )).scalar_one()
    assert audit.details == {"user_id": user.id}

    # OLD password no longer authenticates.
    with pytest.raises(auth_svc.LoginError):
        await auth_svc.login(
            db, username="fulluser", password=OLD_PASSWORD, totp_code=pyotp.TOTP(secret).now()
        )

    # NEW password + the SAME (untouched) TOTP secret logs in.
    got_user, session_token = await auth_svc.login(
        db, username="fulluser", password=NEW_PASSWORD, totp_code=pyotp.TOTP(secret).now()
    )
    assert got_user.id == user.id
    assert session_token


@pytest.mark.asyncio
async def test_complete_invalid_token_400(client, db):
    r = await client.post(COMPLETE, json={"reset_token": "nope", "new_password": NEW_PASSWORD})
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_reset"}


@pytest.mark.asyncio
async def test_complete_expired_session_400(client, db, monkeypatch):
    email = "expsess@example.com"
    await _make_local_account(db, email)
    token = await _request_verify(client, db, monkeypatch, email)

    sess = (await db.execute(
        select(PasswordResetSession).where(PasswordResetSession.token_hash == hash_token(token))
    )).scalar_one()
    sess.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await db.commit()

    r = await client.post(COMPLETE, json={"reset_token": token, "new_password": NEW_PASSWORD})
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_reset"}


@pytest.mark.asyncio
async def test_complete_consumed_session_400(client, db, monkeypatch):
    email = "reusesess@example.com"
    await _make_local_account(db, email)
    token = await _request_verify(client, db, monkeypatch, email)

    assert (await client.post(
        COMPLETE, json={"reset_token": token, "new_password": NEW_PASSWORD}
    )).status_code == 200
    r2 = await client.post(COMPLETE, json={"reset_token": token, "new_password": "another-pass-1"})
    assert r2.status_code == 400
    assert r2.json() == {"detail": "invalid_reset"}


@pytest.mark.asyncio
async def test_complete_weak_password_422_unchanged(client, db, monkeypatch):
    email = "weak@example.com"
    user, _ = await _make_local_account(db, email, username="weakuser")
    original_hash = user.password_hash
    token = await _request_verify(client, db, monkeypatch, email)

    for weak in ("short1", "aaaaaaaaaa"):
        r = await client.post(COMPLETE, json={"reset_token": token, "new_password": weak})
        assert r.status_code == 422
        assert r.json() == {"detail": "weak_password"}

    fresh = (await db.execute(select(User).where(User.id == user.id))).scalar_one()
    assert fresh.password_hash == original_hash  # unchanged

    # Session survives for a retry — a strong password now completes.
    sess = (await db.execute(
        select(PasswordResetSession).where(PasswordResetSession.token_hash == hash_token(token))
    )).scalar_one()
    assert sess.consumed_at is None
    r = await client.post(COMPLETE, json={"reset_token": token, "new_password": NEW_PASSWORD})
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_complete_revokes_other_active_sessions(client, db, monkeypatch):
    email = "revoke@example.com"
    user, _ = await _make_local_account(db, email, username="revokeuser")
    # Seed two active sessions for the user (a live login elsewhere).
    now = datetime.now(UTC)
    for i in range(2):
        db.add(AuthSession(
            token_hash=f"live-session-{i}", user_id=user.id,
            expires_at=now + timedelta(hours=1),
        ))
    await db.commit()

    token = await _request_verify(client, db, monkeypatch, email)
    r = await client.post(COMPLETE, json={"reset_token": token, "new_password": NEW_PASSWORD})
    assert r.status_code == 200

    sessions = (await db.execute(
        select(AuthSession).where(AuthSession.user_id == user.id)
    )).scalars().all()
    assert len(sessions) == 2
    assert all(s.revoked_at is not None for s in sessions)  # all logged out


@pytest.mark.asyncio
async def test_complete_leaves_totp_untouched_and_clears_lockout(client, db, monkeypatch):
    email = "totp@example.com"
    user, secret = await _make_local_account(db, email, username="totpuser")
    # Simulate a locked-out account.
    user.failed_attempts = 4
    user.locked_until = datetime.now(UTC) + timedelta(minutes=15)
    await db.commit()

    token = await _request_verify(client, db, monkeypatch, email)
    r = await client.post(COMPLETE, json={"reset_token": token, "new_password": NEW_PASSWORD})
    assert r.status_code == 200

    fresh = (await db.execute(select(User).where(User.id == user.id))).scalar_one()
    assert fresh.totp_secret == secret  # authenticator untouched
    assert fresh.failed_attempts == 0
    assert fresh.locked_until is None


@pytest.mark.asyncio
async def test_local_account_lookup_survives_corrupt_user_id(db):
    """A `signup_completed` audit row with a non-numeric `user_id` (corrupted /
    imported row) must not 500 the unauthenticated reset/signup lookup — it is
    treated as "no local account" (Codex-review LOW fix, app.services.accounts)."""
    from app.services.accounts import email_has_account, local_account_for_email

    email = normalize_email("corrupt-uid@example.com")
    db.add(
        AuditLog(
            actor="system",
            action="signup_completed",
            details={"email": email, "user_id": "not-a-number"},
        )
    )
    await db.commit()

    # No exception, resolves to "no account".
    assert await local_account_for_email(db, email) is None
    # email_has_account keys off the audit row's existence, not the int cast.
    assert await email_has_account(db, email) is True
