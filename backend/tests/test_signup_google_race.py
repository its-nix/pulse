"""Cross-flow one-email-one-account true-concurrency tests (Plan 12 Task 3,
BLOCKER fix).

`app.api.signup`'s `/complete` and `app.api.oauth`'s Google `/callback` are
TWO independent account-creating paths for the same email, and `User` has no
`email` column (so no DB uniqueness backstop). Both used to run their
"no account yet" check lock-free relative to each other: a `/complete`
JIT-creating a LOCAL user and a Google `/callback` JIT-provisioning a GOOGLE
user for the SAME email could both pass and both create a `User` — a
duplicate identity for one human. The fix serializes BOTH flows on the SAME
per-email transaction advisory lock (`pg_advisory_xact_lock(hashtext(email))`
over the normalized email); the loser then sees the winner's committed
account and links/rejects instead of duplicating.

These mirror `test_signup_complete.py::test_complete_concurrent_same_email_...`:
real DB row/lock contention across independent AsyncSessions scheduled
together via `asyncio.gather`, not a monkeypatched ordering. The invariant
under test is EXACTLY ONE `User` per email, regardless of who wins the race.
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

import app.api.oauth as oauth_module
import app.api.signup as signup_module
from app.auth.provider import IDClaims
from app.core.security import hash_token, new_totp_secret
from app.models.approved_email import ApprovedEmail, normalize_email
from app.models.oauth_state import OAuthState
from app.models.signup import SIGNUP_SESSION_TTL_MINUTES, SignupSession
from app.models.user import Role, User
from tests.helpers import fake_request

GOOD_PASSWORD = "goodpass99"


class _FakeProvider:
    """Minimal enabled `OIDCProvider` returning canned claims — no real Google
    call. Passed directly to `google_callback` (no dependency_overrides needed
    since these tests invoke the endpoint function, not the ASGI app)."""

    def __init__(self, claims: IDClaims) -> None:
        self._claims = claims

    def enabled(self) -> bool:
        return True

    async def exchange_code(self, *, code: str, code_verifier: str, nonce: str) -> IDClaims:
        return self._claims


async def _add_allowlist(db, email: str) -> ApprovedEmail:
    entry = ApprovedEmail(
        email=normalize_email(email), role=Role.TECHNICIAN, region="north", revoked_at=None,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return entry


async def _seed_oauth_state(db, state: str) -> None:
    db.add(OAuthState(
        state=state, nonce=f"nonce-{state}", code_verifier=f"verifier-{state}",
        created_at=datetime.now(UTC),
    ))
    await db.commit()


@pytest.mark.asyncio
async def test_complete_and_google_callback_same_email_exactly_one_account(
    db, db_url, monkeypatch
):
    """The BLOCKER: a valid `/complete` (creating a LOCAL user) raced against a
    Google `/callback` (JIT-provisioning a GOOGLE user) for the SAME email,
    each on its own independent AsyncSession, must leave EXACTLY ONE `User` —
    never two. Whoever commits first wins under the shared per-email advisory
    lock; the loser sees the winner's committed account (via
    `email_has_account` on the `/complete` side, or `local_account_for_email`
    on the Google side) and rejects/links instead of duplicating."""
    email = "cross-race@example.com"
    await _add_allowlist(db, email)

    # A verified `/complete` flow: one live SignupSession + a valid TOTP code.
    secret = new_totp_secret()
    now = datetime.now(UTC)
    token = secrets.token_urlsafe(32)
    db.add(SignupSession(
        token_hash=hash_token(token), email=normalize_email(email), pending_totp_secret=secret,
        expires_at=now + timedelta(minutes=SIGNUP_SESSION_TTL_MINUTES),
    ))
    # A live Google handshake row for the callback to consume.
    state = "cross-race-state"
    db.add(OAuthState(
        state=state, nonce="n", code_verifier="v", created_at=datetime.now(UTC),
    ))
    await db.commit()
    code = pyotp.TOTP(secret).now()

    provider = _FakeProvider(IDClaims(
        sub="g-cross", email=email, email_verified=True, raw={"name": "Racer"},
    ))

    engine = create_async_engine(db_url, poolclass=None)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def _run_complete() -> tuple[str, object]:
        async with maker() as session:
            try:
                out = await signup_module.signup_complete(
                    fake_request(),
                    signup_module.SignupCompleteIn(
                        signup_token=token, password=GOOD_PASSWORD, totp_code=code
                    ),
                    Response(), session,
                )
                return ("complete_ok", out.username)
            except HTTPException as e:
                return ("complete_err", e.status_code)

    async def _run_google() -> tuple[str, int]:
        async with maker() as session:
            resp = await oauth_module.google_callback(
                state=state, provider=provider, db=session,
                code="c", error=None, oauth_state_cookie=state,
            )
            return ("google", resp.status_code)

    r_complete, r_google = await asyncio.gather(_run_complete(), _run_google())
    await engine.dispose()

    # No crash on either side.
    assert r_google[0] == "google"
    assert r_complete[0] in ("complete_ok", "complete_err")
    # `/complete` either won (200) or lost and 409'd — never created a second user.
    if r_complete[0] == "complete_err":
        assert r_complete[1] == 409

    # THE INVARIANT: exactly one User for this email, whoever won.
    count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    assert count == 1, f"duplicate identity: complete={r_complete}, google={r_google}"


@pytest.mark.asyncio
async def test_two_concurrent_google_callbacks_new_email_exactly_one_account(
    db, db_url, monkeypatch
):
    """Two genuinely concurrent Google `/callback`s for the SAME brand-new
    allowlisted email (same Google `sub` — a double-submitted login), each on
    its own AsyncSession, must JIT-provision EXACTLY ONE `User`. The per-email
    advisory lock serializes them; the loser resolves the winner's committed
    user by `google_sub` instead of provisioning a duplicate."""
    email = "double-google@example.com"
    await _add_allowlist(db, email)
    await _seed_oauth_state(db, "dg-state-1")
    await _seed_oauth_state(db, "dg-state-2")

    claims = IDClaims(sub="g-double", email=email, email_verified=True, raw={"name": "Dbl"})

    engine = create_async_engine(db_url, poolclass=None)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def _run_google(state: str) -> int:
        async with maker() as session:
            resp = await oauth_module.google_callback(
                state=state, provider=_FakeProvider(claims), db=session,
                code="c", error=None, oauth_state_cookie=state,
            )
            return resp.status_code

    s1, s2 = await asyncio.gather(_run_google("dg-state-1"), _run_google("dg-state-2"))
    await engine.dispose()

    # Both callbacks redirect (302) — one provisions, the other links.
    assert (s1, s2) == (302, 302)

    count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    assert count == 1
    user = (
        await db.execute(select(User).where(User.google_sub == "g-double"))
    ).scalar_one()
    assert user.auth_provider == "google"
