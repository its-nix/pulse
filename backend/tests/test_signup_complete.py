"""Signup `/complete` tests (Plan 12 Task 3, RISKY — account creation +
one-email-one-account reconciliation).

`/complete` is the ONLY place `app.api.signup` creates a `User`. These
tests attack the invariants a Codex review will target:

- role/region are copied VERBATIM from the live allowlist entry, never from
  the request body (a bogus role/region in the body is ignored);
- a revoked-mid-flow allowlist entry can never complete;
- exactly ONE account is ever created for an email even under true
  concurrency (two independent flows racing on their own AsyncSessions),
  via the per-email transaction advisory lock — the loser 409s;
- a wrong TOTP code / weak password are user-correctable (the session
  SURVIVES for a retry), while a dead flow (revoked / already-registered)
  consumes the session;
- the confirmation TOTP code can't be replayed at the user's first login
  (`last_totp_step` is seeded to the confirmed step).

No real mailer/SMTP is ever used — `/request`/`/verify` run against the
same `FakeMailer` monkeypatch `test_signup_request_verify.py` uses.
"""

from __future__ import annotations

import asyncio
import secrets
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from fastapi import HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.signup as signup_module
from app.core.security import hash_token, new_totp_secret
from app.models.approved_email import ApprovedEmail, normalize_email
from app.models.audit import AuditLog
from app.models.signup import (
    MAX_SIGNUP_TOTP_ATTEMPTS,
    SIGNUP_SESSION_TTL_MINUTES,
    SignupSession,
)
from app.models.user import Role, User
from app.services import auth as auth_svc
from tests.helpers import fake_request

REQUEST = "/api/auth/signup/request"
VERIFY = "/api/auth/signup/verify"
COMPLETE = "/api/auth/signup/complete"

GOOD_PASSWORD = "goodpass99"


class FakeMailer:
    def __init__(self, *, enabled: bool = True) -> None:
        self._enabled = enabled
        self.sent: list[tuple[str, str, str]] = []

    def enabled(self) -> bool:
        return self._enabled

    async def send(self, *, to: str, subject: str, text: str) -> None:
        self.sent.append((to, subject, text))


def _install_mailer(monkeypatch: pytest.MonkeyPatch, mailer: FakeMailer) -> None:
    monkeypatch.setattr(signup_module, "get_mailer", lambda: mailer)


def _extract_code(text: str) -> str:
    return text.splitlines()[0].rsplit(": ", 1)[1].strip()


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


async def _flow_to_verify(
    client, db, monkeypatch, email: str, *,
    role: Role = Role.TECHNICIAN, region: str | None = "north",
) -> tuple[str, str]:
    """Drive `/request` + `/verify` for `email` and return
    `(signup_token, totp_secret)` — the inputs `/complete` needs."""
    await _add_allowlist(db, email, role=role, region=region)
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)

    r = await client.post(REQUEST, json={"email": email})
    assert r.status_code == 200
    code = _extract_code(mailer.sent[0][2])

    r = await client.post(VERIFY, json={"email": email, "code": code})
    assert r.status_code == 200
    body = r.json()
    return body["signup_token"], body["totp_secret"]


# --------------------------------------------------------------- happy path --


@pytest.mark.asyncio
async def test_complete_happy_path_creates_local_user_logs_in_and_blocks_replay(
    client, db, monkeypatch
):
    email = "hire@example.com"
    token, secret = await _flow_to_verify(
        client, db, monkeypatch, email, role=Role.REGIONAL_MANAGER, region="south"
    )
    confirm_code = pyotp.TOTP(secret).now()

    r = await client.post(
        COMPLETE, json={"signup_token": token, "password": GOOD_PASSWORD, "totp_code": confirm_code}
    )
    assert r.status_code == 200
    username = r.json()["username"]
    # "Email IS the username": the created account's login identifier is the
    # FULL normalized email, not the local-part.
    assert username == "hire@example.com"
    assert username == normalize_email(email)
    assert "pdm_session" in r.cookies

    user = (await db.execute(select(User).where(User.username == username))).scalar_one()
    # role/region VERBATIM from the allowlist entry.
    assert user.role == Role.REGIONAL_MANAGER
    assert user.region == "south"
    assert user.auth_provider == "local"
    assert user.password_hash is not None
    assert user.totp_secret == secret
    assert user.google_sub is None
    # Confirmation code's step recorded, so it can't be replayed at first login.
    assert user.last_totp_step == pyotp.TOTP(secret).timecode(datetime.now(UTC))

    # The signup session is consumed; the code+session are single-use.
    session_row = (
        await db.execute(select(SignupSession).where(SignupSession.email == email))
    ).scalar_one()
    assert session_row.consumed_at is not None

    # `signup_completed` audit row carries the normalized email (the
    # one-email-one-account mapping) + user_id + role.
    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "signup_completed"))
    ).scalar_one()
    assert audit.details == {"email": email, "user_id": user.id, "role": "regional_manager"}

    # The auto-login cookie actually authenticates.
    me = await client.get("/api/me")
    assert me.status_code == 200
    assert me.json()["username"] == username

    # Replay guard: the SAME confirmation code is rejected at first login.
    with pytest.raises(auth_svc.LoginError):
        await auth_svc.login(db, username=username, password=GOOD_PASSWORD, totp_code=confirm_code)

    # A strictly-later step (a genuinely fresh code) still logs in — proving
    # the account's password+TOTP works and the guard blocks reuse, not
    # progression (mirrors test_auth_service's replay tests).
    now = datetime.now(UTC)
    user = (await db.execute(select(User).where(User.username == username))).scalar_one()
    user.last_totp_step = pyotp.TOTP(secret).timecode(now) - 1
    await db.commit()
    _, session_token = await auth_svc.login(
        db, username=username, password=GOOD_PASSWORD, totp_code=pyotp.TOTP(secret).at(now)
    )
    assert session_token


@pytest.mark.asyncio
async def test_complete_ignores_role_region_in_request_body(client, db, monkeypatch):
    """A bogus role/region in the request body must be ignored — the account
    is provisioned from the allowlist entry only."""
    email = "verbatim@example.com"
    token, secret = await _flow_to_verify(
        client, db, monkeypatch, email, role=Role.TECHNICIAN, region="north"
    )

    r = await client.post(COMPLETE, json={
        "signup_token": token, "password": GOOD_PASSWORD,
        "totp_code": pyotp.TOTP(secret).now(),
        # Attacker-supplied privilege escalation attempt — must be ignored.
        "role": "national_manager", "region": "south",
    })
    assert r.status_code == 200

    user = (
        await db.execute(select(User).where(User.username == "verbatim@example.com"))
    ).scalar_one()
    assert user.role == Role.TECHNICIAN  # from the allowlist, NOT the body
    assert user.region == "north"


@pytest.mark.asyncio
async def test_complete_then_login_by_uppercased_email(client, db, monkeypatch):
    """After signup, the user logs in with their EMAIL as the username, in a
    DIFFERENT case (`CASE.LOGIN@EXAMPLE.COM`) — email login is case-insensitive
    (`login()` falls back to `normalize_email`). (The happy-path test above
    already covers exact-email login.)"""
    email = "case.login@example.com"
    token, secret = await _flow_to_verify(client, db, monkeypatch, email)
    r = await client.post(
        COMPLETE,
        json={
            "signup_token": token, "password": GOOD_PASSWORD,
            "totp_code": pyotp.TOTP(secret).now(),
        },
    )
    assert r.status_code == 200
    assert r.json()["username"] == normalize_email(email)

    # Reset the replay high-water mark one step into the past so a fresh
    # current code is accepted, then log in via the UPPERCASED email.
    now = datetime.now(UTC)
    user = (
        await db.execute(select(User).where(User.username == normalize_email(email)))
    ).scalar_one()
    user.last_totp_step = pyotp.TOTP(secret).timecode(now) - 1
    await db.commit()

    got, session_token = await auth_svc.login(
        db, username=email.upper(), password=GOOD_PASSWORD, totp_code=pyotp.TOTP(secret).at(now)
    )
    assert got.username == normalize_email(email)
    assert session_token


# --------------------------------------------------- long email / collision --


@pytest.mark.asyncio
async def test_users_username_column_holds_long_email(db):
    """`users.username` is String(256) (widened to match `approved_email.email`,
    which has no length cap): a full-email username far longer than the old
    String(64) column persists without truncation or a
    `StringDataRightTruncation` 500 on the INSERT. Validated at the column
    level — the end-to-end `/complete` path also writes the email into
    `audit_log.actor` (String(64)) and `users.display_name` (String(128)),
    narrower columns outside THIS fix's scope, so the schema property the
    username finding is about is asserted here directly."""
    long_username = "a" * 200 + "@example.com"
    assert len(long_username) > 64  # would 500 under the old String(64) column
    user = User(
        username=long_username, display_name="x", role=Role.TECHNICIAN,
        region="north", auth_provider="local",
    )
    db.add(user)
    await db.flush()

    fetched = (
        await db.execute(select(User).where(User.id == user.id))
    ).scalar_one()
    assert fetched.username == long_username  # full length preserved
    assert len(fetched.username) == len(long_username)


@pytest.mark.asyncio
async def test_complete_username_collision_without_audit_row_returns_409(client, db, monkeypatch):
    """A pre-existing `User` whose `username` already equals the email but that
    has NO `signup_completed`/`oauth_login` audit row (seeded/imported/hand-
    migrated) slips past the audit-trail `email_has_account` 409 guard and
    collides on the `username` unique index at flush. That must surface as the
    SAME clean 409 already_registered, never a 500 IntegrityError."""
    email = "collide@example.com"
    # A hand-imported/seeded account already owns this username, with NO
    # account-creation audit row — so `email_has_account` cannot see it.
    existing = User(
        username=email, display_name=email, role=Role.TECHNICIAN,
        region="north", auth_provider="local",
    )
    db.add(existing)
    await db.commit()

    token, secret = await _flow_to_verify(client, db, monkeypatch, email)
    r = await client.post(COMPLETE, json={
        "signup_token": token, "password": GOOD_PASSWORD, "totp_code": pyotp.TOTP(secret).now(),
    })
    assert r.status_code == 409
    assert r.json() == {"detail": "already_registered"}

    # Still exactly one account for this username — the pre-existing one, and
    # no partial/duplicate row from the failed flush.
    users = (
        await db.execute(select(User).where(User.username == email))
    ).scalars().all()
    assert len(users) == 1


# ------------------------------------------------------ user-correctable --


@pytest.mark.asyncio
async def test_complete_wrong_totp_400_no_user_session_survives(client, db, monkeypatch):
    email = "badtotp@example.com"
    token, secret = await _flow_to_verify(client, db, monkeypatch, email)

    r = await client.post(COMPLETE, json={
        "signup_token": token, "password": GOOD_PASSWORD, "totp_code": "000000",
    })
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_totp"}

    assert (await db.execute(select(User))).scalar_one_or_none() is None
    session_row = (
        await db.execute(select(SignupSession).where(SignupSession.email == email))
    ).scalar_one()
    assert session_row.consumed_at is None  # survives for retry

    # Retry with the correct code on the same session token now succeeds.
    r = await client.post(COMPLETE, json={
        "signup_token": token, "password": GOOD_PASSWORD, "totp_code": pyotp.TOTP(secret).now(),
    })
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_complete_weak_password_422_no_user_session_survives(client, db, monkeypatch):
    email = "weakpw@example.com"
    token, secret = await _flow_to_verify(client, db, monkeypatch, email)

    # Too short.
    r = await client.post(COMPLETE, json={
        "signup_token": token, "password": "short1", "totp_code": pyotp.TOTP(secret).now(),
    })
    assert r.status_code == 422
    assert r.json() == {"detail": "weak_password"}

    # All-same-char, long enough by length alone — still rejected.
    r = await client.post(COMPLETE, json={
        "signup_token": token, "password": "aaaaaaaaaa", "totp_code": pyotp.TOTP(secret).now(),
    })
    assert r.status_code == 422

    assert (await db.execute(select(User))).scalar_one_or_none() is None
    session_row = (
        await db.execute(select(SignupSession).where(SignupSession.email == email))
    ).scalar_one()
    assert session_row.consumed_at is None  # survives for retry

    r = await client.post(COMPLETE, json={
        "signup_token": token, "password": GOOD_PASSWORD, "totp_code": pyotp.TOTP(secret).now(),
    })
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_complete_totp_attempts_capped_consumes_session(client, db, monkeypatch):
    """Spec invariant #4: wrong `totp_code` guesses at /complete are
    attempt-bounded, not just TTL-bounded. After `MAX_SIGNUP_TOTP_ATTEMPTS`
    wrong codes the session is consumed, so the NEXT attempt — even with the
    CORRECT code — gets `invalid_signup` (the flow is dead)."""
    email = "totpbrute@example.com"
    token, secret = await _flow_to_verify(client, db, monkeypatch, email)

    for _ in range(MAX_SIGNUP_TOTP_ATTEMPTS):
        r = await client.post(COMPLETE, json={
            "signup_token": token, "password": GOOD_PASSWORD, "totp_code": "000000",
        })
        assert r.status_code == 400
        assert r.json() == {"detail": "invalid_totp"}

    # Session consumed at the cap — the correct code no longer completes.
    r = await client.post(COMPLETE, json={
        "signup_token": token, "password": GOOD_PASSWORD, "totp_code": pyotp.TOTP(secret).now(),
    })
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_signup"}

    assert (await db.execute(select(User))).scalar_one_or_none() is None
    session_row = (
        await db.execute(select(SignupSession).where(SignupSession.email == email))
    ).scalar_one()
    assert session_row.consumed_at is not None
    assert session_row.totp_attempts == MAX_SIGNUP_TOTP_ATTEMPTS


@pytest.mark.asyncio
async def test_complete_correct_code_within_totp_cap_still_completes(client, db, monkeypatch):
    """Wrong guesses strictly BELOW the cap leave the session alive; the
    correct code then still completes (only WRONG guesses are counted, a
    correct code never touches the counter)."""
    email = "totpretry@example.com"
    token, secret = await _flow_to_verify(client, db, monkeypatch, email)

    for _ in range(MAX_SIGNUP_TOTP_ATTEMPTS - 1):
        r = await client.post(COMPLETE, json={
            "signup_token": token, "password": GOOD_PASSWORD, "totp_code": "000000",
        })
        assert r.status_code == 400
        assert r.json() == {"detail": "invalid_totp"}

    r = await client.post(COMPLETE, json={
        "signup_token": token, "password": GOOD_PASSWORD, "totp_code": pyotp.TOTP(secret).now(),
    })
    assert r.status_code == 200


# ----------------------------------------------------------- dead flows --


@pytest.mark.asyncio
async def test_complete_invalid_signup_token_400(client, db):
    r = await client.post(COMPLETE, json={
        "signup_token": "nope-not-a-real-token", "password": GOOD_PASSWORD, "totp_code": "000000",
    })
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_signup"}
    assert (await db.execute(select(User))).scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_complete_expired_session_400(client, db, monkeypatch):
    email = "expired-session@example.com"
    token, secret = await _flow_to_verify(client, db, monkeypatch, email)

    session_row = (
        await db.execute(select(SignupSession).where(SignupSession.email == email))
    ).scalar_one()
    session_row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await db.commit()

    r = await client.post(COMPLETE, json={
        "signup_token": token, "password": GOOD_PASSWORD, "totp_code": pyotp.TOTP(secret).now(),
    })
    assert r.status_code == 400
    assert r.json() == {"detail": "invalid_signup"}
    assert (await db.execute(select(User))).scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_complete_allowlist_revoked_mid_flow_400_consumes_session(client, db, monkeypatch):
    email = "revoked-mid@example.com"
    entry = await _add_allowlist(db, email)
    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)
    r = await client.post(REQUEST, json={"email": email})
    code = _extract_code(mailer.sent[0][2])
    r = await client.post(VERIFY, json={"email": email, "code": code})
    body = r.json()
    token, secret = body["signup_token"], body["totp_secret"]

    # Admin revokes the allowlist entry AFTER verify, before complete.
    entry.revoked_at = datetime.now(UTC)
    await db.commit()

    r = await client.post(COMPLETE, json={
        "signup_token": token, "password": GOOD_PASSWORD, "totp_code": pyotp.TOTP(secret).now(),
    })
    assert r.status_code == 400
    assert r.json() == {"detail": "not_allowlisted"}

    assert (await db.execute(select(User))).scalar_one_or_none() is None
    session_row = (
        await db.execute(select(SignupSession).where(SignupSession.email == email))
    ).scalar_one()
    assert session_row.consumed_at is not None  # dead flow — session consumed


@pytest.mark.asyncio
async def test_complete_already_registered_409_and_consumes_session(client, db, monkeypatch):
    """An account claimed the email between verify and complete (e.g. a
    Google login) — the authoritative `email_has_account` guard rejects with
    409 and consumes the (dead) session."""
    email = "claimed@example.com"
    token, secret = await _flow_to_verify(client, db, monkeypatch, email)

    # Simulate a Google login having claimed the email meanwhile.
    db.add(AuditLog(action="oauth_login", details={"email": email, "user_id": 42}))
    await db.commit()

    r = await client.post(COMPLETE, json={
        "signup_token": token, "password": GOOD_PASSWORD, "totp_code": pyotp.TOTP(secret).now(),
    })
    assert r.status_code == 409
    assert r.json() == {"detail": "already_registered"}

    # No NEW user created by this path.
    assert (await db.execute(select(User))).scalar_one_or_none() is None
    session_row = (
        await db.execute(select(SignupSession).where(SignupSession.email == email))
    ).scalar_one()
    assert session_row.consumed_at is not None


# ---------------------------------------------- true-concurrency one-account --


@pytest.mark.asyncio
async def test_complete_concurrent_same_email_exactly_one_account(db, db_url, monkeypatch):
    """Two GENUINELY concurrent completions for the SAME email (two distinct
    verified flows/tokens), each on its own independent AsyncSession/
    connection and scheduled together via `asyncio.gather`, must create
    EXACTLY ONE `User` — the other gets 409 already_registered. The per-email
    transaction advisory lock serializes them; the loser sees the winner's
    committed `signup_completed` row. Mirrors the pdm TOCTOU true-concurrency
    pattern (real DB row/lock contention, not a monkeypatched ordering)."""
    email = "race-complete@example.com"
    await _add_allowlist(db, email, role=Role.TECHNICIAN, region="north")

    # Two valid signup sessions for the same email (two independent flows),
    # sharing one pending TOTP secret so one confirmation code is valid for
    # both. This is exactly the DB state two successful `/verify` calls leave.
    secret = new_totp_secret()
    now = datetime.now(UTC)
    token1 = secrets.token_urlsafe(32)
    token2 = secrets.token_urlsafe(32)
    for tok in (token1, token2):
        db.add(SignupSession(
            token_hash=hash_token(tok), email=email, pending_totp_secret=secret,
            expires_at=now + timedelta(minutes=SIGNUP_SESSION_TTL_MINUTES),
        ))
    await db.commit()
    code = pyotp.TOTP(secret).now()

    engine = create_async_engine(db_url, poolclass=None)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def _complete_on_own_session(tok: str) -> tuple[str, object]:
        async with maker() as session:
            resp = Response()
            try:
                out = await signup_module.signup_complete(
                    fake_request(),
                    signup_module.SignupCompleteIn(
                        signup_token=tok, password=GOOD_PASSWORD, totp_code=code
                    ),
                    resp, session,
                )
                return ("ok", out.username)
            except HTTPException as e:
                return ("err", e.status_code)

    r1, r2 = await asyncio.gather(
        _complete_on_own_session(token1), _complete_on_own_session(token2)
    )
    await engine.dispose()

    outcomes = sorted([r1[0], r2[0]])
    assert outcomes == ["err", "ok"], f"expected exactly one winner, got {r1} / {r2}"
    err = r1 if r1[0] == "err" else r2
    assert err[1] == 409  # already_registered

    # Exactly one account, one signup_completed audit row.
    count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    assert count == 1
    completed = (
        await db.execute(select(AuditLog).where(AuditLog.action == "signup_completed"))
    ).scalars().all()
    assert len(completed) == 1


# --------------------------------------- one-account reconciliation (reverse) --


@pytest.mark.asyncio
async def test_google_registered_email_blocks_local_signup_request(client, db, monkeypatch):
    """Reverse reconciliation (spec §6): if a Google login already claimed an
    email (an `oauth_login` audit row), a later local `/signup/request` for
    that same allowlisted email is treated as already-registered — no code is
    ever emailed (the generic 200 is still returned)."""
    email = "google-first@example.com"
    await _add_allowlist(db, email)
    # A prior Google login claimed this email.
    db.add(AuditLog(action="oauth_login", details={"email": email, "user_id": 7}))
    await db.commit()

    mailer = FakeMailer(enabled=True)
    _install_mailer(monkeypatch, mailer)

    r = await client.post(REQUEST, json={"email": email})
    assert r.status_code == 200
    assert mailer.sent == []  # no code emailed — already registered

    requested = (
        await db.execute(select(AuditLog).where(AuditLog.action == "signup_requested"))
    ).scalar_one()
    assert requested.details["allowlisted"] is True
    assert requested.details["sent"] is False
