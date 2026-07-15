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

import httpx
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
from tests.helpers import login_as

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
    # "Email IS the username": a JIT-provisioned Google user's username is the
    # FULL normalized email, not the local-part.
    assert user.username == "new.hire@example.com"
    assert user.username == normalize_email("New.Hire@Example.com")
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
    # The untouched LOCAL account already holds `hijack@example.com` as its
    # username, so "email IS the username" must disambiguate the NEW google
    # user (email-2) rather than collide on the unique index — the takeover
    # guard (case 3) is preserved.
    assert google_user.username != local.username
    assert google_user.username == "hijack@example.com-2"
    assert google_user.role == Role.REGIONAL_MANAGER
    assert google_user.region == "south"


async def _self_register_local(
    db, email: str, *, role: Role = Role.TECHNICIAN, region: str | None = "north",
) -> User:
    """Reproduce the DB state `app.api.signup`'s `/complete` leaves for a
    self-registered LOCAL account: a `auth_provider='local'` user (with
    password+TOTP, no `google_sub`) AND the `signup_completed` audit row that
    carries the normalized email + user_id — the exact mapping the Google
    reconciliation path (`local_account_for_email`) reads."""
    user = User(
        username=email.split("@", 1)[0], display_name=email,
        password_hash=hash_password("localpass99"), totp_secret=new_totp_secret(),
        role=role, region=region, auth_provider="local",
    )
    db.add(user)
    await db.flush()
    db.add(AuditLog(
        actor=user.username, action="signup_completed",
        details={"email": normalize_email(email), "user_id": user.id, "role": role.value},
    ))
    await db.commit()
    return user


@pytest.mark.asyncio
async def test_google_login_reconciles_onto_self_registered_local_account(client, db):
    """One-email-one-account reconciliation (Plan 12, spec §6): a user who
    self-registered a LOCAL account for `email`, then signs in with Google
    for the SAME verified email, must resolve to the SAME single account —
    the Google `sub` is LINKED onto the existing local user (a returning-user
    path) rather than provisioning a duplicate. role/region re-sync from the
    live allowlist as any returning-user login does."""
    email = "recon@example.com"
    local = await _self_register_local(db, email, role=Role.TECHNICIAN, region="north")
    # Allowlist now grants a DIFFERENT role/region — the returning-user path
    # must re-sync it onto the linked account.
    await _add_allowlist(db, email, role=Role.REGIONAL_MANAGER, region="south")

    state = await _seed_state(client, db)
    _override_provider(FakeProvider(
        enabled=True, claims=_claims(sub="g-recon", email=email),
    ))
    r = await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/"
    assert "pdm_session" in r.cookies

    # Exactly ONE user — no duplicate was provisioned.
    count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    assert count == 1

    await db.refresh(local)
    assert local.google_sub == "g-recon"      # Google identity linked onto the local account
    assert local.auth_provider == "local"     # password+TOTP login still works
    assert local.password_hash is not None
    assert local.role == Role.REGIONAL_MANAGER  # re-synced from the live allowlist
    assert local.region == "south"

    # The login is audited against the reconciled account.
    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "oauth_login"))
    ).scalar_one()
    assert audit.details["user_id"] == local.id
    assert audit.details["role_changed_to"] == "regional_manager"


@pytest.mark.asyncio
async def test_google_relogin_after_reconciliation_no_duplicate(client, db):
    """After a Google identity is linked onto a self-registered local account,
    a SECOND Google login resolves at the `google_sub` match — no duplicate,
    no second link."""
    email = "recon2@example.com"
    local = await _self_register_local(db, email, role=Role.TECHNICIAN, region="north")
    await _add_allowlist(db, email, role=Role.TECHNICIAN, region="north")

    state1 = await _seed_state(client, db, state="r-a", nonce="rn-a", verifier="rv-a")
    _override_provider(FakeProvider(enabled=True, claims=_claims(sub="g-recon2", email=email)))
    r1 = await client.get(CALLBACK, params={"code": "c", "state": state1}, follow_redirects=False)
    assert r1.status_code == 302

    state2 = await _seed_state(client, db, state="r-b", nonce="rn-b", verifier="rv-b")
    r2 = await client.get(CALLBACK, params={"code": "c", "state": state2}, follow_redirects=False)
    assert r2.status_code == 302

    count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    assert count == 1
    await db.refresh(local)
    assert local.google_sub == "g-recon2"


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


# ------------------------ role/region re-sync from allowlist (Task 4 HIGH) --
#
# Plan 11 Task 4 re-review HIGH: an already-provisioned Google `User` was
# returned UNCHANGED by `_find_or_provision_user`'s found-by-`google_sub`
# path — role/region were only ever written at first JIT-provisioning, so a
# national manager who revoked and reactivated the SAME email at a
# DIFFERENT role via `app.api.allowlist`'s admin API got no actual change:
# the returning Google user's stale role/region lived on forever. These
# tests drive the full admin-API-revoke -> admin-API-reactivate -> re-login
# cycle and assert the live allowlist entry wins, in both directions, with
# no audit noise when nothing actually changed.


async def _admin_client() -> httpx.AsyncClient:
    """A separate `httpx.AsyncClient` (own cookie jar) for allowlist admin
    actions, so the admin's session cookie never collides with the `client`
    fixture's Google-user `pdm_session` cookie — same two-browsers pattern
    `test_allowlist_api.py`'s `test_delete_kills_active_google_sessions`
    uses. Both clients hit the SAME `app`/`get_db` override, so they share
    the same `db` session/transaction (see `conftest.client`)."""
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://test")


@pytest.mark.asyncio
async def test_returning_google_user_downgraded_on_reactivation(client, db):
    """The load-bearing regression: first login provisions a
    NATIONAL_MANAGER; the allowlist entry is then revoked and reactivated at
    a LOWER role (REGIONAL_MANAGER, with a region) via this project's
    allowlist admin API; the SAME Google identity logs in again. The
    returning user must actually be downgraded (and region-synced) — not
    stuck at the stale, higher role forever."""
    entry = await _add_allowlist(db, "manager@example.com", role=Role.NATIONAL_MANAGER,
                                  region=None)

    state1 = await _seed_state(client, db, state="s-first", nonce="n-first", verifier="v-first")
    _override_provider(FakeProvider(
        enabled=True, claims=_claims(sub="sub-mgr", email="manager@example.com"),
    ))
    r1 = await client.get(CALLBACK, params={"code": "c", "state": state1}, follow_redirects=False)
    assert r1.status_code == 302

    user = (await db.execute(select(User).where(User.google_sub == "sub-mgr"))).scalar_one()
    assert user.role == Role.NATIONAL_MANAGER
    assert user.region is None

    async with await _admin_client() as admin:
        await login_as(admin, db, Role.NATIONAL_MANAGER, username="admin-1")
        assert (await admin.delete(f"/api/allowlist/{entry.id}")).status_code == 200
        r = await admin.post("/api/allowlist", json={
            "email": "manager@example.com", "role": "regional_manager", "region": "צפון",
        })
        assert r.status_code == 201

    state2 = await _seed_state(client, db, state="s-second", nonce="n-second", verifier="v-second")
    r2 = await client.get(CALLBACK, params={"code": "c", "state": state2}, follow_redirects=False)
    assert r2.status_code == 302

    await db.refresh(user)
    assert user.role == Role.REGIONAL_MANAGER  # downgraded — the bug this fixes
    assert user.region == "צפון"  # region synced too

    logins = (
        await db.execute(
            select(AuditLog).where(AuditLog.action == "oauth_login").order_by(AuditLog.id)
        )
    ).scalars().all()
    assert len(logins) == 2
    second = logins[-1].details
    assert second["role_changed_from"] == "national_manager"
    assert second["role_changed_to"] == "regional_manager"
    assert second["region_changed_from"] is None
    assert second["region_changed_to"] == "צפון"


@pytest.mark.asyncio
async def test_returning_google_user_upgraded_on_reactivation(client, db):
    """The reverse direction: reactivating at a HIGHER role must also apply
    on the next login (the pre-fix code never wrote role/region again after
    first provisioning, in either direction)."""
    entry = await _add_allowlist(db, "riser@example.com", role=Role.TECHNICIAN, region=None)

    state1 = await _seed_state(client, db, state="u-first", nonce="un-first", verifier="uv-first")
    _override_provider(FakeProvider(
        enabled=True, claims=_claims(sub="sub-riser", email="riser@example.com"),
    ))
    r1 = await client.get(CALLBACK, params={"code": "c", "state": state1}, follow_redirects=False)
    assert r1.status_code == 302

    user = (await db.execute(select(User).where(User.google_sub == "sub-riser"))).scalar_one()
    assert user.role == Role.TECHNICIAN

    async with await _admin_client() as admin:
        await login_as(admin, db, Role.NATIONAL_MANAGER, username="admin-2")
        assert (await admin.delete(f"/api/allowlist/{entry.id}")).status_code == 200
        r = await admin.post("/api/allowlist", json={
            "email": "riser@example.com", "role": "national_manager",
        })
        assert r.status_code == 201

    state2 = await _seed_state(
        client, db, state="u-second", nonce="un-second", verifier="uv-second",
    )
    r2 = await client.get(CALLBACK, params={"code": "c", "state": state2}, follow_redirects=False)
    assert r2.status_code == 302

    await db.refresh(user)
    assert user.role == Role.NATIONAL_MANAGER  # upgraded

    logins = (
        await db.execute(
            select(AuditLog).where(AuditLog.action == "oauth_login").order_by(AuditLog.id)
        )
    ).scalars().all()
    second = logins[-1].details
    assert second["role_changed_from"] == "technician"
    assert second["role_changed_to"] == "national_manager"


@pytest.mark.asyncio
async def test_returning_google_user_same_role_no_audit_noise(client, db):
    """Reactivating at the SAME role/region must still work (login succeeds,
    role/region unchanged) but must not write spurious
    role_changed_from/to (or region_changed_from/to) audit noise — the
    re-sync is a genuine no-op in this case."""
    entry = await _add_allowlist(db, "steady@example.com", role=Role.TECHNICIAN, region="צפון")

    state1 = await _seed_state(client, db, state="n-first", nonce="nn-first", verifier="nv-first")
    _override_provider(FakeProvider(
        enabled=True, claims=_claims(sub="sub-steady", email="steady@example.com"),
    ))
    r1 = await client.get(CALLBACK, params={"code": "c", "state": state1}, follow_redirects=False)
    assert r1.status_code == 302

    user = (await db.execute(select(User).where(User.google_sub == "sub-steady"))).scalar_one()
    assert user.role == Role.TECHNICIAN

    async with await _admin_client() as admin:
        await login_as(admin, db, Role.NATIONAL_MANAGER, username="admin-3")
        assert (await admin.delete(f"/api/allowlist/{entry.id}")).status_code == 200
        r = await admin.post("/api/allowlist", json={
            "email": "steady@example.com", "role": "technician", "region": "צפון",
        })
        assert r.status_code == 201

    state2 = await _seed_state(
        client, db, state="n-second", nonce="nn-second", verifier="nv-second",
    )
    r2 = await client.get(CALLBACK, params={"code": "c", "state": state2}, follow_redirects=False)
    assert r2.status_code == 302

    await db.refresh(user)
    assert user.role == Role.TECHNICIAN  # unchanged, still works

    logins = (
        await db.execute(
            select(AuditLog).where(AuditLog.action == "oauth_login").order_by(AuditLog.id)
        )
    ).scalars().all()
    assert len(logins) == 2
    second = logins[-1].details
    assert "role_changed_from" not in second
    assert "role_changed_to" not in second
    assert "region_changed_from" not in second
    assert "region_changed_to" not in second
    assert second == {"email": "steady@example.com", "user_id": user.id}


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


# --------------------------------------------------- oauth_login_failed audit --
# Plan 11 whole-plan review LOW fix: every rejected/failed callback (not just
# the allowlist-denial / email-not-verified paths, which already audited via
# `oauth_login_denied`) must write a non-PII `oauth_login_failed` row.


@pytest.mark.asyncio
async def test_missing_state_writes_oauth_login_failed_invalid_state(client, db):
    _override_provider(FakeProvider(enabled=True))
    r = await client.get(
        CALLBACK, params={"code": "c", "state": "does-not-exist"}, follow_redirects=False
    )
    assert r.status_code == 400

    rows = (
        await db.execute(select(AuditLog).where(AuditLog.action == "oauth_login_failed"))
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].details == {"reason": "invalid_state"}
    assert rows[0].actor is None  # no identity was ever established on this path


@pytest.mark.asyncio
async def test_state_cookie_mismatch_writes_oauth_login_failed_invalid_state(client, db):
    state = await _seed_state(client, db, state="real-state-2", set_cookie=False)
    client.cookies.set(oauth_module._OAUTH_STATE_COOKIE, "attacker-state")
    _override_provider(FakeProvider(enabled=True))

    r = await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
    assert r.status_code == 400

    rows = (
        await db.execute(select(AuditLog).where(AuditLog.action == "oauth_login_failed"))
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].details == {"reason": "invalid_state"}


@pytest.mark.asyncio
async def test_expired_state_writes_oauth_login_failed_invalid_state(client, db):
    state = await _seed_state(client, db, age=timedelta(minutes=11))
    _override_provider(FakeProvider(enabled=True))
    r = await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
    assert r.status_code == 400

    rows = (
        await db.execute(select(AuditLog).where(AuditLog.action == "oauth_login_failed"))
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].details == {"reason": "invalid_state"}


@pytest.mark.asyncio
async def test_oidc_error_writes_oauth_login_failed_oidc_exchange(client, db):
    state = await _seed_state(client, db)
    _override_provider(FakeProvider(enabled=True, error=OIDCError("boom")))

    r = await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/?auth_error=oidc"

    rows = (
        await db.execute(select(AuditLog).where(AuditLog.action == "oauth_login_failed"))
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].details == {"reason": "oidc_exchange"}
    # No PII: never the code, a token, or claim contents.
    assert "code" not in rows[0].details
    assert "email" not in rows[0].details


# ------------------------------------------------- consent-screen cancel --
# Plan 11 whole-plan review LOW fix: Google redirects here with
# `?error=access_denied&state=...` and no `code` when the user declines at
# the consent screen. `code` used to be a required `str`, so this landed as a
# raw FastAPI 422 JSON page instead of the Hebrew `auth_error=oidc` handler.


@pytest.mark.asyncio
async def test_consent_cancel_no_code_redirects_to_auth_error_oidc(client, db):
    state = await _seed_state(client, db)
    _override_provider(FakeProvider(enabled=True))

    r = await client.get(
        CALLBACK, params={"error": "access_denied", "state": state}, follow_redirects=False
    )
    assert r.status_code == 302
    assert r.headers["location"] == "/?auth_error=oidc"
    assert "pdm_session" not in r.cookies
    assert (await db.execute(select(User))).scalar_one_or_none() is None

    rows = (
        await db.execute(select(AuditLog).where(AuditLog.action == "oauth_login_failed"))
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].details == {"reason": "user_cancelled"}

    # The handshake cookie is cleared on this terminal redirect, same as any
    # other failure landing.
    set_cookie_headers = r.headers.get_list("set-cookie")
    assert any(
        oauth_module._OAUTH_STATE_COOKIE in h and ("Max-Age=0" in h or "expires=" in h.lower())
        for h in set_cookie_headers
    )
