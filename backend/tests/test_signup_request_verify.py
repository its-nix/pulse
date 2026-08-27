"""Signup request/verify/enabled endpoint tests (Plan 12 Task 2, RISKY —
enumeration/registration surface).

No real mailer is ever used — `FakeMailer` (below) is injected by
monkeypatching `app.api.signup.get_mailer` directly (the module-level name
the endpoint handlers call), the same "override the exact symbol the
handler resolves" approach `test_oauth_api.py` uses for `_get_provider`
via `app.dependency_overrides`. `signup_enabled_endpoint` and
`signup_request` both call `get_mailer()` fresh, so patching this one name
controls the enabled-gate, the send, and any captured messages uniformly.

**Core adversarial properties under test (mirrors the module's docstring
"Codex review will attack" list in the task brief):**
- `/request`'s HTTP response is byte-identical across allowlisted,
  non-allowlisted, revoked, already-registered, and mailer-disabled inputs
  — no oracle.
- A code is emailed ONLY for the allowlisted+enabled+not-yet-registered
  case, exactly once.
- Codes are never stored/compared in plaintext.
- `/verify` attempts are bounded even against the right code once the cap
  is hit.
- The rate limiter can't be bypassed by hammering `/request`.
- `signup_token` is returned raw, stored hashed.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.signup as signup_module
from app.core.security import hash_token
from app.models.approved_email import ApprovedEmail, normalize_email
from app.models.audit import AuditLog
from app.models.signup import (
    MAX_CODE_ATTEMPTS,
    EmailVerificationCode,
    SignupSession,
    hash_code,
)
from app.models.user import Role
from tests.helpers import fake_request

ENABLED = "/api/auth/signup/enabled"
REQUEST = "/api/auth/signup/request"
VERIFY = "/api/auth/signup/verify"

GENERIC_MESSAGE = "אם הכתובת מאושרת, שלחנו אליה קוד אימות."


class FakeMailer:
    """Records every send instead of talking to real SMTP."""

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
    monkeypatch.setattr(signup_module, "get_mailer", lambda: mailer)


def _extract_code(text: str) -> str:
    first_line = text.splitlines()[0]
    return first_line.rsplit(": ", 1)[1].strip()


async def _add_allowlist(
    db, email: str, *, role: Role = Role.TECHNICIAN,
    region: str | None = "north", revoked: bool = False,
) -> ApprovedEmail:
    entry = ApprovedEmail(
        email=normalize_email(email), role=role, region=region,
        revoked_at=datetime.now(UTC) if revoked else None,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return entry


async def _mark_registered(db, email: str) -> None:
    """Simulate an already-registered account for `email` the way
    `_email_has_account` detects it — a prior `oauth_login` audit row
    carrying `details["email"]` (see `app.api.signup._email_has_account`
    docstring)."""
    db.add(AuditLog(
        action="oauth_login",
        details={"email": normalize_email(email), "user_id": 999},
    ))
    await db.commit()


# ---------------------------------------------------------------- enabled --


@pytest.mark.asyncio
async def test_enabled_reflects_mailer(client, monkeypatch: pytest.MonkeyPatch):
    _install_mailer(monkeypatch, FakeMailer(enabled=True))
    r = await client.get(ENABLED)
    assert r.status_code == 200
    assert r.json() == {"enabled": True}

    _install_mailer(monkeypatch, FakeMailer(enabled=False))
    r = await client.get(ENABLED)
    assert r.json() == {"enabled": False}


# ---------------------------------------------------------------- request --


@pytest.mark.asyncio
async def test_request_allowlisted_sends_exactly_one_code(client, db, monkeypatch):
    await _add_allowlist(db, "New.Hire@Example.com")
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)

    r = await client.post(REQUEST, json={"email": "New.Hire@Example.com"})
    assert r.status_code == 200
    assert r.json() == {"message": GENERIC_MESSAGE}

    assert len(mailer.sent) == 1
    to, subject, text = mailer.sent[0]
    assert to == "new.hire@example.com"
    assert "קוד אימות" in subject
    code = _extract_code(text)
    assert len(code) == 8

    row = (
        await db.execute(
            select(EmailVerificationCode).where(
                EmailVerificationCode.email == "new.hire@example.com"
            )
        )
    ).scalar_one()
    assert row.code_hash == hash_code(code)
    assert row.consumed_at is None
    assert row.attempts == 0


@pytest.mark.asyncio
async def test_request_responses_identical_across_ineligible_cases(client, db, monkeypatch):
    """The load-bearing enumeration-safety property: response bytes are
    IDENTICAL for non-allowlisted, revoked, already-registered, and
    mailer-disabled inputs — and no email is ever sent for any of them."""
    await _add_allowlist(db, "revoked-case@example.com", revoked=True)
    await _add_allowlist(db, "already-registered@example.com")
    await _mark_registered(db, "already-registered@example.com")

    cases = {
        "not-allowlisted": ("not-allowlisted@example.com", True),
        "revoked": ("revoked-case@example.com", True),
        "already-registered": ("already-registered@example.com", True),
        "mailer-disabled": ("would-be-eligible@example.com", False),
    }
    responses: dict[str, bytes] = {}

    for label, (email, mailer_enabled) in cases.items():
        if label == "mailer-disabled":
            await _add_allowlist(db, email)
        mailer = FakeMailer(enabled=mailer_enabled)
        _install_mailer(monkeypatch, mailer)

        r = await client.post(REQUEST, json={"email": email})
        assert r.status_code == 200
        responses[label] = r.content
        assert mailer.sent == [], f"{label} must never send an email"

    assert len(set(responses.values())) == 1  # byte-for-byte identical across every case
    for body in responses.values():
        assert json.loads(body) == {"message": GENERIC_MESSAGE}

    # No verification codes were ever created for any of these.
    count = (await db.execute(select(EmailVerificationCode))).scalars().all()
    assert count == []


@pytest.mark.asyncio
async def test_request_rapid_reretry_within_60s_is_rate_limited(client, db, monkeypatch):
    await _add_allowlist(db, "rapid@example.com")
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)

    r1 = await client.post(REQUEST, json={"email": "rapid@example.com"})
    assert r1.status_code == 200
    assert len(mailer.sent) == 1

    r2 = await client.post(REQUEST, json={"email": "rapid@example.com"})
    assert r2.status_code == 200
    assert r2.json() == {"message": GENERIC_MESSAGE}
    assert len(mailer.sent) == 1  # no second email

    rate_limited_rows = (
        await db.execute(select(AuditLog).where(AuditLog.action == "signup_rate_limited"))
    ).scalars().all()
    assert len(rate_limited_rows) == 1
    assert rate_limited_rows[0].details["email"] == "rapid@example.com"


@pytest.mark.asyncio
async def test_request_new_code_supersedes_prior_unconsumed_code(client, db, monkeypatch):
    await _add_allowlist(db, "super@example.com")
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)

    r1 = await client.post(REQUEST, json={"email": "super@example.com"})
    assert r1.status_code == 200
    first_code = _extract_code(mailer.sent[0][2])

    # Force past the rate-limit window so a second request actually issues
    # a fresh code (this test targets supersession, not rate-limiting).
    rows = (
        await db.execute(
            select(EmailVerificationCode).where(EmailVerificationCode.email == "super@example.com")
        )
    ).scalars().all()
    for row in rows:
        row.created_at = datetime.now(UTC) - timedelta(seconds=61)
    await db.commit()

    r2 = await client.post(REQUEST, json={"email": "super@example.com"})
    assert r2.status_code == 200
    assert len(mailer.sent) == 2
    second_code = _extract_code(mailer.sent[1][2])
    assert second_code != first_code

    active_rows = (
        await db.execute(
            select(EmailVerificationCode).where(
                EmailVerificationCode.email == "super@example.com",
                EmailVerificationCode.consumed_at.is_(None),
            )
        )
    ).scalars().all()
    assert len(active_rows) == 1
    assert active_rows[0].code_hash == hash_code(second_code)


@pytest.mark.asyncio
async def test_request_mailer_send_failure_still_returns_generic_200(
    client, db, db_url, monkeypatch
):
    await _add_allowlist(db, "smtpdown@example.com")
    mailer = FakeMailer(enabled=True, raise_on_send=True)
    _install_mailer(monkeypatch, mailer)
    # The send is now backgrounded (FIX1) and audits `signup_email_failed`
    # on a FRESH session (the request session is closed post-response), so
    # point that module-level `SessionLocal` at the test container for this
    # test — otherwise the best-effort audit would target the app default
    # DB and silently no-op.
    engine = create_async_engine(db_url, poolclass=None)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(signup_module, "SessionLocal", maker)

    r = await client.post(REQUEST, json={"email": "smtpdown@example.com"})
    assert r.status_code == 200
    assert r.json() == {"message": GENERIC_MESSAGE}

    # The background task ran (httpx's ASGITransport runs FastAPI background
    # tasks after the response) and recorded the delivery failure.
    failed_rows = (
        await db.execute(select(AuditLog).where(AuditLog.action == "signup_email_failed"))
    ).scalars().all()
    assert len(failed_rows) == 1
    assert failed_rows[0].details["email"] == "smtpdown@example.com"

    # `sent` now means "code issued + send QUEUED" (FIX1) — a code WAS issued
    # here, so it is True; the post-response SMTP failure is recorded
    # separately as `signup_email_failed` above, not folded back into this row.
    requested = (
        await db.execute(select(AuditLog).where(AuditLog.action == "signup_requested"))
    ).scalar_one()
    assert requested.details["sent"] is True
    assert requested.details["allowlisted"] is True
    await engine.dispose()


@pytest.mark.asyncio
async def test_request_audit_records_allowlisted_truthfully(client, db, monkeypatch):
    """The HTTP body stays generic, but `signup_requested`'s `allowlisted`
    detail must be the TRUTH, both when true and when false."""
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)

    await client.post(REQUEST, json={"email": "no-such-entry@example.com"})
    row = (
        await db.execute(select(AuditLog).where(AuditLog.action == "signup_requested"))
    ).scalar_one()
    assert row.details == {
        "email": "no-such-entry@example.com", "allowlisted": False, "sent": False,
    }

    await _add_allowlist(db, "truthful@example.com")
    await client.post(REQUEST, json={"email": "truthful@example.com"})
    rows = (
        await db.execute(
            select(AuditLog).where(
                AuditLog.action == "signup_requested",
                AuditLog.details["email"].astext == "truthful@example.com",
            )
        )
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].details == {
        "email": "truthful@example.com", "allowlisted": True, "sent": True,
    }


@pytest.mark.asyncio
async def test_request_send_is_backgrounded_not_awaited_inline(db, monkeypatch):
    """FIX1 (timing oracle): the SMTP send MUST NOT be awaited inline in the
    request path. An inline `await mailer.send(...)` made an eligible email's
    response block on a full SMTP round-trip while ineligible emails returned
    instantly — identical body, but latency leaked allowlist/registration
    membership. Assert the handler returns having only QUEUED the send as a
    FastAPI BackgroundTask (which runs AFTER the response), with nothing sent
    inline; running the task then sends exactly once."""
    await _add_allowlist(db, "bg@example.com")
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)

    background = BackgroundTasks()
    resp = await signup_module.signup_request(
        fake_request(), signup_module.SignupRequestIn(email="bg@example.com"), db, background
    )
    # Response is ready and the code row already committed — but the SMTP
    # send has NOT happened inline; it is only queued.
    assert resp.message == GENERIC_MESSAGE
    assert mailer.sent == []
    assert len(background.tasks) == 1
    code_row = (
        await db.execute(
            select(EmailVerificationCode).where(EmailVerificationCode.email == "bg@example.com")
        )
    ).scalar_one()
    assert code_row.consumed_at is None

    # Running the background task (as FastAPI does post-response) sends once.
    await background()
    assert len(mailer.sent) == 1
    assert mailer.sent[0][0] == "bg@example.com"


@pytest.mark.asyncio
async def test_request_concurrent_same_email_issues_exactly_one_code(db, db_url, monkeypatch):
    """FIX2 (rate-limit TOCTOU, the pdm check-then-act pattern): two GENUINELY
    concurrent `/request` for the same allowlisted email, each on its own
    independent AsyncSession/connection and scheduled together via
    `asyncio.gather`, must produce EXACTLY ONE code row and ONE queued send.
    The per-email transaction advisory lock serializes them, so the loser
    sees the winner's committed code and rate-limits. Mirrors the true-
    concurrency TOTP-replay test in `test_auth_service.py` (real DB row
    contention, not a monkeypatch-simulated ordering)."""
    await _add_allowlist(db, "race@example.com")
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)

    engine = create_async_engine(db_url, poolclass=None)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def _request_on_own_session() -> BackgroundTasks:
        async with maker() as session:
            background = BackgroundTasks()
            await signup_module.signup_request(
                fake_request(),
                signup_module.SignupRequestIn(email="race@example.com"),
                session,
                background,
            )
            return background

    bg1, bg2 = await asyncio.gather(
        _request_on_own_session(), _request_on_own_session()
    )
    await engine.dispose()

    # Exactly one code row across both concurrent requests.
    rows = (
        await db.execute(
            select(EmailVerificationCode).where(EmailVerificationCode.email == "race@example.com")
        )
    ).scalars().all()
    assert len(rows) == 1

    # Exactly one send queued across the two requests; the other rate-limited.
    assert len(bg1.tasks) + len(bg2.tasks) == 1
    rate_limited = (
        await db.execute(select(AuditLog).where(AuditLog.action == "signup_rate_limited"))
    ).scalars().all()
    assert len(rate_limited) == 1
    assert rate_limited[0].details["email"] == "race@example.com"


# ----------------------------------------------------------------- verify --


async def _request_and_get_code(client, db, monkeypatch, email: str) -> str:
    await _add_allowlist(db, email)
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)
    r = await client.post(REQUEST, json={"email": email})
    assert r.status_code == 200
    return _extract_code(mailer.sent[0][2])


@pytest.mark.asyncio
async def test_verify_correct_code_returns_signup_session(client, db, monkeypatch):
    email = "verify-ok@example.com"
    code = await _request_and_get_code(client, db, monkeypatch, email)

    r = await client.post(VERIFY, json={"email": email, "code": code})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"signup_token", "totp_provisioning_uri", "totp_secret"}
    assert body["totp_secret"] in body["totp_provisioning_uri"]
    # `pyotp.provisioning_uri` URL-encodes the name (e.g. `@` -> `%40`).
    assert "verify-ok" in body["totp_provisioning_uri"]

    # code row consumed
    code_row = (
        await db.execute(
            select(EmailVerificationCode).where(EmailVerificationCode.email == email)
        )
    ).scalar_one()
    assert code_row.consumed_at is not None

    # SignupSession persisted hashed, matching the returned raw token + secret
    session_row = (
        await db.execute(select(SignupSession).where(SignupSession.email == email))
    ).scalar_one()
    assert session_row.token_hash == hash_token(body["signup_token"])
    assert session_row.pending_totp_secret == body["totp_secret"]
    assert session_row.consumed_at is None


@pytest.mark.asyncio
async def test_verify_wrong_code_is_generic_400_and_increments_attempts(client, db, monkeypatch):
    email = "wrong-code@example.com"
    code = await _request_and_get_code(client, db, monkeypatch, email)
    wrong = "ZZZZZZZZ" if code != "ZZZZZZZZ" else "YYYYYYYY"

    r = await client.post(VERIFY, json={"email": email, "code": wrong})
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_code"}

    row = (
        await db.execute(
            select(EmailVerificationCode).where(EmailVerificationCode.email == email)
        )
    ).scalar_one()
    assert row.attempts == 1
    assert row.consumed_at is None


@pytest.mark.asyncio
async def test_verify_five_wrong_attempts_kill_the_code(client, db, monkeypatch):
    email = "five-strikes@example.com"
    code = await _request_and_get_code(client, db, monkeypatch, email)
    wrong = "ZZZZZZZZ" if code != "ZZZZZZZZ" else "YYYYYYYY"

    for _ in range(MAX_CODE_ATTEMPTS):
        r = await client.post(VERIFY, json={"email": email, "code": wrong})
        assert r.status_code == 400

    # 6th attempt, even with the RIGHT code, must still fail.
    r = await client.post(VERIFY, json={"email": email, "code": code})
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_code"}

    row = (
        await db.execute(
            select(EmailVerificationCode).where(EmailVerificationCode.email == email)
        )
    ).scalar_one()
    assert row.attempts == MAX_CODE_ATTEMPTS
    assert row.consumed_at is not None

    assert (await db.execute(select(SignupSession))).scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_verify_expired_code_is_400(client, db, monkeypatch):
    email = "expired@example.com"
    code = await _request_and_get_code(client, db, monkeypatch, email)

    row = (
        await db.execute(
            select(EmailVerificationCode).where(EmailVerificationCode.email == email)
        )
    ).scalar_one()
    row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await db.commit()

    r = await client.post(VERIFY, json={"email": email, "code": code})
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_code"}


@pytest.mark.asyncio
async def test_verify_reusing_consumed_code_is_400(client, db, monkeypatch):
    email = "reuse@example.com"
    code = await _request_and_get_code(client, db, monkeypatch, email)

    r1 = await client.post(VERIFY, json={"email": email, "code": code})
    assert r1.status_code == 200

    r2 = await client.post(VERIFY, json={"email": email, "code": code})
    assert r2.status_code == 400
    assert r2.json() == {"detail": "invalid_code"}


@pytest.mark.asyncio
async def test_verify_unknown_email_is_same_generic_400(client, db):
    r = await client.post(VERIFY, json={"email": "never-requested@example.com", "code": "ABCD2345"})
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_code"}


@pytest.mark.asyncio
async def test_verify_failed_attempts_are_audited(client, db, monkeypatch):
    email = "audited-fail@example.com"
    code = await _request_and_get_code(client, db, monkeypatch, email)
    wrong = "ZZZZZZZZ" if code != "ZZZZZZZZ" else "YYYYYYYY"

    await client.post(VERIFY, json={"email": email, "code": wrong})

    rows = (
        await db.execute(select(AuditLog).where(AuditLog.action == "signup_verify_failed"))
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].details["email"] == email
    assert rows[0].details["reason"] == "mismatch"


@pytest.mark.asyncio
async def test_verify_after_allowlist_revoked_is_generic_400(client, db, monkeypatch):
    """FIX3 (defense-in-depth): if the admin revokes the allowlist entry in
    the window between `/request` and `/verify` (a code lives ~10 min), the
    still-valid code must NOT verify. `/verify` re-checks `find_active` and
    rejects with the SAME generic 400 — no signup_token issued, code consumed,
    no distinguishable error."""
    email = "revoke-mid-flow@example.com"
    entry = await _add_allowlist(db, email)
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)
    r = await client.post(REQUEST, json={"email": email})
    assert r.status_code == 200
    code = _extract_code(mailer.sent[0][2])

    # Admin revokes the allowlist entry while the code is still valid.
    entry.revoked_at = datetime.now(UTC)
    await db.commit()

    r = await client.post(VERIFY, json={"email": email, "code": code})
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_code"}

    # No signup session was issued and the code was consumed.
    assert (await db.execute(select(SignupSession))).scalar_one_or_none() is None
    code_row = (
        await db.execute(
            select(EmailVerificationCode).where(EmailVerificationCode.email == email)
        )
    ).scalar_one()
    assert code_row.consumed_at is not None

    revoked_audit = (
        await db.execute(
            select(AuditLog).where(
                AuditLog.action == "signup_verify_failed",
                AuditLog.details["reason"].astext == "revoked",
            )
        )
    ).scalars().all()
    assert len(revoked_audit) == 1
