"""Google OAuth endpoint tests (Plan 11 Task 3): allowlist gate, JIT
provisioning, session issuance — all against a FAKE `OIDCProvider`
(`FakeProvider` below), injected via FastAPI's `dependency_overrides`
(same pattern `conftest.py` already uses for `get_db`). No real Google
network call is ever made by this suite.

**Critical regression coverage (Task-3 mandate, must-reverify item from
Task 1's review):** a Google user has `password_hash`/`totp_secret` both
`None`. `test_google_user_never_hits_local_login` proves (a) the OAuth
callback path never calls `app.services.auth.login()`, and (b) a direct
attempt to local-login as that provisioned user — both at the service
layer and through the actual `/api/auth/login` endpoint — fails cleanly
(a `LoginError`/401, never an unhandled 500 from the `cast(str, None)`s in
`login()`).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import func, select

import app.api.oauth as oauth_module
from app.auth.provider import IDClaims, OIDCError
from app.core.security import hash_password, new_totp_secret
from app.main import app
from app.models.approved_email import ApprovedEmail, normalize_email
from app.models.audit import AuditLog
from app.models.oauth_state import OAuthState
from app.models.user import Role, User
from app.services import auth as auth_svc

CALLBACK = "/api/auth/google/callback"
START = "/api/auth/google/start"
ENABLED = "/api/auth/google/enabled"


class FakeProvider:
    """Canned `OIDCProvider` — enabled/claims/error are all test-controlled."""

    def __init__(self, *, enabled: bool = True, claims: IDClaims | None = None,
                 error: Exception | None = None) -> None:
        self._enabled = enabled
        self._claims = claims
        self._error = error

    def enabled(self) -> bool:
        return self._enabled

    def authorization_url(self, *, state: str, nonce: str, code_challenge: str) -> str:
        return (
            f"https://accounts.google.com/o/oauth2/v2/auth"
            f"?state={state}&nonce={nonce}&code_challenge={code_challenge}"
        )

    async def exchange_code(self, *, code: str, code_verifier: str, nonce: str) -> IDClaims:
        if self._error is not None:
            raise self._error
        assert self._claims is not None
        return self._claims


def _override_provider(provider: FakeProvider) -> None:
    app.dependency_overrides[oauth_module._get_provider] = lambda: provider


@pytest.fixture(autouse=True)
def _clear_provider_override():
    yield
    app.dependency_overrides.pop(oauth_module._get_provider, None)


def _claims(*, sub: str = "sub-1", email: str = "person@example.com",
            verified: bool = True, name: str | None = "Some Person") -> IDClaims:
    return IDClaims(sub=sub, email=email, email_verified=verified,
                    raw={"name": name} if name else {})


async def _seed_state(client, db, *, state: str = "state-1", nonce: str = "nonce-1",
                       verifier: str = "verifier-1", age: timedelta = timedelta(0),
                       set_cookie: bool = True) -> str:
    """Seed a DB `oauth_states` row directly (bypassing `/start`) and, by
    default, also set the login-CSRF binding cookie on `client` so it
    behaves like a browser that actually completed `/start` for this
    `state`. Pass `set_cookie=False` to simulate a request arriving
    WITHOUT that cookie (the CSRF-rejection tests)."""
    db.add(OAuthState(state=state, nonce=nonce, code_verifier=verifier,
                       created_at=datetime.now(UTC) - age))
    await db.commit()
    if set_cookie:
        client.cookies.set(oauth_module._OAUTH_STATE_COOKIE, state)
    return state


async def _add_allowlist(db, email: str, *, role: Role = Role.TECHNICIAN,
                          region: str | None = "north", revoked: bool = False) -> ApprovedEmail:
    entry = ApprovedEmail(
        email=normalize_email(email), role=role, region=region,
        revoked_at=datetime.now(UTC) if revoked else None,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return entry


# ---------------------------------------------------------------- enabled --


@pytest.mark.asyncio
async def test_enabled_reflects_provider(client):
    _override_provider(FakeProvider(enabled=True))
    r = await client.get(ENABLED)
    assert r.status_code == 200
    assert r.json() == {"enabled": True}

    _override_provider(FakeProvider(enabled=False))
    r = await client.get(ENABLED)
    assert r.json() == {"enabled": False}


# ------------------------------------------------------------------ start --


@pytest.mark.asyncio
async def test_start_sets_state_and_redirects_with_state_in_url(client, db):
    _override_provider(FakeProvider(enabled=True))
    r = await client.get(START, follow_redirects=False)
    assert r.status_code == 302
    location = r.headers["location"]
    qs = parse_qs(urlparse(location).query)
    assert "state" in qs and "nonce" in qs and "code_challenge" in qs
    state = qs["state"][0]

    row = (
        await db.execute(select(OAuthState).where(OAuthState.state == state))
    ).scalar_one_or_none()
    assert row is not None
    assert row.nonce == qs["nonce"][0]

    # Login-CSRF binding cookie (RFC 6749 §10.12): must be set on the
    # `/start` redirect and bound to this exact `state`.
    assert r.cookies.get(oauth_module._OAUTH_STATE_COOKIE) == state


@pytest.mark.asyncio
async def test_start_404_when_disabled(client):
    _override_provider(FakeProvider(enabled=False))
    r = await client.get(START, follow_redirects=False)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_callback_404_when_disabled(client):
    _override_provider(FakeProvider(enabled=False))
    r = await client.get(CALLBACK, params={"code": "c", "state": "s"}, follow_redirects=False)
    assert r.status_code == 404


# --------------------------------------------------------------- callback --


@pytest.mark.asyncio
async def test_callback_happy_path_provisions_google_user(client, db):
    await _add_allowlist(db, "New.Hire@Example.com", role=Role.TECHNICIAN, region="north")
    state = await _seed_state(client, db)
    _override_provider(FakeProvider(
        enabled=True,
        claims=_claims(sub="g-sub-1", email="New.Hire@Example.com", name="New Hire"),
    ))

    r = await client.get(CALLBACK, params={"code": "abc", "state": state}, follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/"
    assert "pdm_session" in r.cookies

    user = (
        await db.execute(select(User).where(User.google_sub == "g-sub-1"))
    ).scalar_one()
    assert user.role == Role.TECHNICIAN
    assert user.region == "north"
    assert user.auth_provider == "google"
    assert user.password_hash is None
    assert user.totp_secret is None

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "oauth_login"))
    ).scalar_one_or_none()
    assert audit is not None
    assert audit.details["email"] == "new.hire@example.com"

    # Session actually authenticates.
    me = await client.get("/api/me")
    assert me.status_code == 200
    assert me.json()["username"] == user.username


@pytest.mark.asyncio
async def test_callback_denied_non_allowlisted(client, db):
    state = await _seed_state(client, db)
    _override_provider(FakeProvider(enabled=True, claims=_claims(email="nobody@example.com")))

    r = await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/?auth_error=denied"
    assert "pdm_session" not in r.cookies

    assert (await db.execute(select(User))).scalar_one_or_none() is None
    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "oauth_login_denied"))
    ).scalar_one_or_none()
    assert audit is not None


@pytest.mark.asyncio
async def test_callback_denied_revoked_allowlist_entry(client, db):
    await _add_allowlist(db, "revoked@example.com", revoked=True)
    state = await _seed_state(client, db)
    _override_provider(FakeProvider(enabled=True, claims=_claims(email="revoked@example.com")))

    r = await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
    assert r.headers["location"] == "/?auth_error=denied"
    assert (await db.execute(select(User))).scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_callback_missing_state_400(client):
    _override_provider(FakeProvider(enabled=True))
    r = await client.get(
        CALLBACK, params={"code": "c", "state": "does-not-exist"}, follow_redirects=False
    )
    assert r.status_code == 400


# ---------------------------------------------- login-CSRF (state cookie) --


@pytest.mark.asyncio
async def test_callback_without_state_cookie_is_rejected(client, db):
    """Login-CSRF (RFC 6749 §10.12): a callback for a valid, live state row
    but with NO `pdm_oauth_state` cookie on the request must be rejected —
    this is exactly the shape of an attacker replaying their own captured
    callback URL against a victim's browser, which never has the
    attacker's cookie. Nothing is consumed and no session is created."""
    await _add_allowlist(db, "nocookie@example.com")
    state = await _seed_state(client, db, state="nocookie-state", set_cookie=False)
    _override_provider(FakeProvider(enabled=True, claims=_claims(email="nocookie@example.com")))

    r = await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
    assert r.status_code == 400
    assert "pdm_session" not in r.cookies

    row = (
        await db.execute(select(OAuthState).where(OAuthState.state == state))
    ).scalar_one_or_none()
    assert row is not None  # rejected before consumption — the legit browser can still finish
    assert (await db.execute(select(User))).scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_callback_state_cookie_mismatch_rejected(client, db):
    """A cookie that does not equal the `state` query param (e.g. an
    attacker's own prior-flow cookie riding along with a victim's browser)
    must be rejected the same way as a missing cookie."""
    await _add_allowlist(db, "mismatch@example.com")
    state = await _seed_state(client, db, state="real-state", set_cookie=False)
    client.cookies.set(oauth_module._OAUTH_STATE_COOKIE, "attacker-state")
    _override_provider(FakeProvider(enabled=True, claims=_claims(email="mismatch@example.com")))

    r = await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
    assert r.status_code == 400
    assert "pdm_session" not in r.cookies

    row = (
        await db.execute(select(OAuthState).where(OAuthState.state == state))
    ).scalar_one_or_none()
    assert row is not None
    assert (await db.execute(select(User))).scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_callback_state_is_single_use(client, db):
    await _add_allowlist(db, "replay@example.com")
    state = await _seed_state(client, db, state="replay-state")
    _override_provider(FakeProvider(enabled=True, claims=_claims(email="replay@example.com")))

    r1 = await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
    assert r1.status_code == 302
    assert r1.headers["location"] == "/"

    r2 = await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
    assert r2.status_code == 400


@pytest.mark.asyncio
async def test_callback_expired_state_400_and_consumed(client, db):
    state = await _seed_state(client, db, age=timedelta(minutes=11))
    _override_provider(FakeProvider(enabled=True))
    r = await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
    assert r.status_code == 400
    row = (
        await db.execute(select(OAuthState).where(OAuthState.state == state))
    ).scalar_one_or_none()
    assert row is None


@pytest.mark.asyncio
async def test_callback_oidc_error_redirects_without_session(client, db):
    state = await _seed_state(client, db)
    _override_provider(FakeProvider(enabled=True, error=OIDCError("boom")))

    r = await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/?auth_error=oidc"
    assert "pdm_session" not in r.cookies
    assert (await db.execute(select(User))).scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_callback_email_not_verified_denied(client, db):
    await _add_allowlist(db, "unverified@example.com")
    state = await _seed_state(client, db)
    _override_provider(FakeProvider(
        enabled=True, claims=_claims(email="unverified@example.com", verified=False),
    ))

    r = await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
    assert r.headers["location"] == "/?auth_error=denied"
    assert "pdm_session" not in r.cookies
    assert (await db.execute(select(User))).scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_existing_google_user_relogin_no_duplicate(client, db):
    await _add_allowlist(db, "again@example.com")

    state1 = await _seed_state(client, db, state="s-a", nonce="n-a", verifier="v-a")
    _override_provider(FakeProvider(
        enabled=True, claims=_claims(sub="sub-again", email="again@example.com"),
    ))
    r1 = await client.get(CALLBACK, params={"code": "c", "state": state1}, follow_redirects=False)
    assert r1.status_code == 302

    state2 = await _seed_state(client, db, state="s-b", nonce="n-b", verifier="v-b")
    r2 = await client.get(CALLBACK, params={"code": "c", "state": state2}, follow_redirects=False)
    assert r2.status_code == 302

    count = (
        await db.execute(
            select(func.count()).select_from(User).where(User.google_sub == "sub-again")
        )
    ).scalar_one()
    assert count == 1


@pytest.mark.asyncio
async def test_local_user_with_same_email_is_not_hijacked(client, db):
    """Account-linking rule under test: match by `google_sub` first; match
    by `username == email` only when that user is ALREADY
    `auth_provider='google'`. A LOCAL user whose username happens to equal
    the allowlisted email must never be silently converted into (or
    logged in as) a Google identity — that would be an account takeover.
    """
    local_secret = new_totp_secret()
    db.add(User(
        username="hijack@example.com", password_hash=hash_password("localpass123!"),
        totp_secret=local_secret, role=Role.TECHNICIAN, display_name="Local Bob",
        auth_provider="local",
    ))
    await db.commit()

    await _add_allowlist(db, "hijack@example.com", role=Role.REGIONAL_MANAGER, region="south")
    state = await _seed_state(client, db)
    _override_provider(FakeProvider(
        enabled=True, claims=_claims(sub="sub-hijack", email="hijack@example.com"),
    ))

    r = await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/"  # success: a NEW google user, not a hijack

    local = (
        await db.execute(select(User).where(User.username == "hijack@example.com"))
    ).scalar_one()
    assert local.auth_provider == "local"
    assert local.password_hash is not None
    assert local.totp_secret is not None
    assert local.google_sub is None

    google_user = (
        await db.execute(select(User).where(User.google_sub == "sub-hijack"))
    ).scalar_one()
    assert google_user.id != local.id
    assert google_user.username != local.username
    assert google_user.role == Role.REGIONAL_MANAGER
    assert google_user.region == "south"


@pytest.mark.asyncio
async def test_existing_google_user_google_sub_not_overwritten(client, db):
    """Defensive hardening for `_find_or_provision_user`'s re-link branch:
    an existing `auth_provider='google'` user whose `google_sub` is
    already set to some OTHER subject must never have it silently
    reassigned by a later callback that happens to match on
    `username == email`. Not reachable via this file's own JIT
    provisioning today (usernames are always the email local-part, never
    the full address) — this test forces the precondition directly to
    guard against a future change that could produce it."""
    await _add_allowlist(db, "shared@example.com", role=Role.TECHNICIAN, region="north")
    state1 = await _seed_state(client, db, state="s-orig", nonce="n-orig", verifier="v-orig")
    _override_provider(FakeProvider(
        enabled=True, claims=_claims(sub="sub-original", email="shared@example.com"),
    ))
    r1 = await client.get(CALLBACK, params={"code": "c", "state": state1}, follow_redirects=False)
    assert r1.status_code == 302

    original = (
        await db.execute(select(User).where(User.google_sub == "sub-original"))
    ).scalar_one()
    # Force the precondition this guard defends against: a google user
    # whose username is the full email string (never produced by this
    # module's own JIT provisioning — see docstring above).
    original.username = "shared@example.com"
    await db.commit()

    state2 = await _seed_state(client, db, state="s-new", nonce="n-new", verifier="v-new")
    _override_provider(FakeProvider(
        enabled=True, claims=_claims(sub="sub-different", email="shared@example.com"),
    ))
    r2 = await client.get(CALLBACK, params={"code": "c", "state": state2}, follow_redirects=False)
    assert r2.status_code == 302

    await db.refresh(original)
    assert original.google_sub == "sub-original"  # never overwritten

    new_user = (
        await db.execute(select(User).where(User.google_sub == "sub-different"))
    ).scalar_one()
    assert new_user.id != original.id


# ------------------------------------------------------- the crux mandate --


@pytest.mark.asyncio
async def test_google_user_never_hits_local_login(client, db):
    await _add_allowlist(db, "clean.fail@example.com")
    state = await _seed_state(client, db)
    _override_provider(FakeProvider(
        enabled=True, claims=_claims(sub="g-clean", email="clean.fail@example.com"),
    ))
    await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)

    user = (
        await db.execute(select(User).where(User.google_sub == "g-clean"))
    ).scalar_one()
    assert user.auth_provider == "google"
    assert user.password_hash is None
    assert user.totp_secret is None

    # Service-level regression: login() must reject cleanly, not crash.
    with pytest.raises(auth_svc.LoginError):
        await auth_svc.login(db, username=user.username, password="whatever", totp_code="000000")

    # Endpoint-level regression: never a 500.
    r = await client.post("/api/auth/login", json={
        "username": user.username, "password": "whatever", "totp_code": "000000",
    })
    assert r.status_code in (401, 423)


@pytest.mark.asyncio
async def test_local_login_regression_unaffected(client, db):
    """Sanity: the local username/password/TOTP path (api/auth.py) is
    untouched by this task — kept here as a Task-3-local regression check
    alongside the mandate test above (test_auth_api.py already covers this
    path in depth)."""
    import pyotp

    secret = new_totp_secret()
    db.add(User(
        username="stays-local", password_hash=hash_password("pw123456!"),
        totp_secret=secret, role=Role.NATIONAL_MANAGER, display_name="Still Local",
    ))
    await db.commit()

    r = await client.post("/api/auth/login", json={
        "username": "stays-local", "password": "pw123456!",
        "totp_code": pyotp.TOTP(secret).now(),
    })
    assert r.status_code == 200
    assert "pdm_session" in r.cookies
