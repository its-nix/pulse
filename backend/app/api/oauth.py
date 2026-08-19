"""Google OAuth login endpoints (Plan 11 Task 3, spec Track B): allowlist
gate + JIT provisioning + the SAME `pdm_session` cookie the local
username/password/TOTP login (`app.api.auth`, untouched by this module)
issues.

**Account-linking rule (read before touching `_find_or_provision_user`):**
an incoming Google identity is matched to a `User` row in this exact
order, to prevent a Google login from ever silently taking over an
existing LOCAL account:

  1. `User.google_sub == claims.sub` — the stable, unique per-account
     Google subject id. This is the normal path for every returning
     Google user; it can never match a local account (only a
     `auth_provider='google'` user ever has `google_sub` set).
  1b. One-email-one-account reconciliation (Plan 12, spec §6): only if (1)
     misses, check the `signup_completed` audit-trail mapping
     (`app.services.accounts.local_account_for_email`) for a self-registered
     LOCAL account that already owns this verified email. If found, LINK this
     Google `sub` onto that existing local account and log in as it — one
     human, one account, both sign-in methods — instead of provisioning a
     duplicate. This resolves ONLY accounts genuinely created through
     `app.api.signup`'s `/complete` (proven via the audit trail), and only
     while they are still `google_sub`-unbound; it never touches a
     coincidental `username == email` local account (case 3), so the Plan 11
     takeover guard is preserved. `auth_provider` stays `'local'` so the
     password+TOTP path keeps working; future Google logins resolve at (1).
  2. Only if (1)/(1b) miss: `User.username == normalize_email(claims.email)`
     **AND** that user's `auth_provider == 'google'` **AND** that user's
     `google_sub` is currently `None` — a defensive re-link for the
     (should-not-happen-in-practice) case where a Google user's
     `google_sub` lookup somehow missed. This still can never match a
     LOCAL user, because of the explicit `auth_provider == 'google'` guard.
     If that user's `google_sub` is already set to a *different* subject,
     it is never overwritten — case (3) below applies instead (JIT-provision
     a separate user), since re-linking to a different Google identity would
     silently reassign an existing account's OAuth binding.
  3. Anything else — no existing user, OR an existing user matched by
     username but it is `auth_provider='local'` — is **not linked**. A
     brand-new `auth_provider='google'` user is JIT-provisioned instead,
     with its `username` set to the full normalized email ("email IS the
     username"), disambiguated (`_unique_username`) only if that collides
     with an untouched local account whose username already equals the
     email (`email-2`, ...). The local account is never read from beyond
     this one lookup, never written to, and never logged into via this
     path.

This is deliberate: `User` has no `email` column (only `username`), so
"the same email" for an existing LOCAL account can only ever mean "a
local user whose username happens to equal that email string" — case (3)
above is exactly that scenario, and it always resolves to provisioning a
*separate* google user rather than hijacking the local one.

**Role/region source of truth:** JIT provisioning copies `role`/`region`
verbatim from the matched `ApprovedEmail` entry — never inferred from the
Google profile (Plan 11 Global Constraints) — see `_find_or_provision_user`.
This is not a one-time snapshot: the allowlist entry is re-consulted and
re-synced onto `User.role`/`User.region` on EVERY successful login, not just
at first provisioning (`_sync_role_region`, called from both the
found-by-`google_sub` and found-by-email-relink paths of
`_find_or_provision_user`) — an admin revoking/reactivating a grant at a
different role must have that change take effect the next time the person
logs in, in both directions (upgrade and downgrade), not just at
first-ever login. When a re-sync actually changes something, `google_callback`
records it on that login's `oauth_login` audit row (`role_changed_from`/
`to`, `region_changed_from`/`to`) so a privilege change effected purely by
logging in stays traceable.

**No TOTP, ever, on this path:** the session is issued directly via
`app.services.auth.issue_session` (added by this task specifically so
this module can reuse the exact same session-creation `login()` uses,
without weakening it) — a Google user is NEVER passed to
`app.services.auth.login()` (the local password+TOTP path). See that
function's own new guard (Task 3) for the defense-in-depth backstop if
this invariant is ever violated by a future change.

**Transient handshake state:** see `app.models.oauth_state.OAuthState`'s
module docstring for the DB-table-vs-in-process-dict decision. `state` is
single-use — consumed atomically (`DELETE ... RETURNING`, so two
concurrent callbacks can never both consume the same row) the instant
it's read by `/callback`, before even checking whether it's expired, so a
replayed `state` can never succeed twice regardless of how the rest of
the callback turns out.

**Login-CSRF hardening (RFC 6749 §10.12):** the DB row alone only proves
"some browser started a flow with this state" — it does not prove *this*
request came from *that* browser. `/start` therefore also sets a
short-lived `pdm_oauth_state` cookie (value = `state`) scoped to
`/api/auth/google`, `SameSite=Lax` (not `Strict` — the callback is a
cross-site top-level redirect from Google, which a `Strict` cookie would
not be sent on). `/callback` requires that cookie to be present and equal
to the `state` query param *before* it ever touches the DB row; a missing
or mismatched cookie is rejected as CSRF (400, nothing consumed, no
session created) without needing a DB round-trip to tell attacker from
victim.

**Every rejection is audited, not just success/denial (LOW fix, Plan 11
whole-plan review):** a missing/mismatched/expired `state` (CSRF rejection
or an abandoned/replayed handshake), an `OIDCError` from the token
exchange, and a consent-screen cancel (see `/callback` below) each write a
non-PII `AuditLog(action="oauth_login_failed", details={"reason": ...})`
row (`_audit_login_failed`) — `reason` is one of `invalid_state`,
`oidc_exchange`, `user_cancelled`; never the authorization `code`, a token,
or claim contents. This closes the previous gap where only the
allowlist-denial (`oauth_login_denied`) and success (`oauth_login`) paths
were audited, leaving pre-exchange failures invisible to the audit trail
(spec B.4 "every OAuth login/reject is audited").

**Consent-screen cancel (LOW fix):** Google redirects to `/callback` with
`?error=access_denied&state=...` and no `code` when the user declines at
the consent screen. `code` is therefore an *optional* query param (an
`error` param is also accepted) — a missing `code`/present `error` is
handled as its own early branch, redirecting to the same `auth_error=oidc`
Hebrew landing a real OIDC-exchange failure uses, rather than falling
through to FastAPI's default 422 JSON (which is what a required `code: str`
produced before this fix, a dead end raw-JSON response in the browser).

**Provider caching:** `GoogleOIDCProvider` caches Google's discovery
document/JWKS on the INSTANCE, not globally (Task 2 report) — so this
module holds one long-lived instance (`_provider`, lazily constructed on
first real use) rather than calling `get_oidc_provider()` fresh per
request, so that cache actually persists across logins. Tests never
exercise this cache: they override the `_get_provider` FastAPI dependency
with a `FakeProvider` entirely (same `app.dependency_overrides` pattern
`conftest.py` uses for `get_db`), so `_provider` is never touched by the
test suite.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Cookie, Depends, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SESSION_COOKIE
from app.auth.google import get_oidc_provider
from app.auth.provider import IDClaims, OIDCError, OIDCProvider
from app.core.config import settings
from app.core.db import get_db
from app.models.approved_email import ApprovedEmail, find_active, normalize_email
from app.models.audit import AuditLog
from app.models.oauth_state import OAuthState
from app.models.user import User
from app.services import auth as auth_svc
from app.services.accounts import local_account_for_email

router = APIRouter(prefix="/api/auth/google")

_STATE_TTL = timedelta(minutes=10)

# Login-CSRF binding cookie (RFC 6749 §10.12) — see module docstring. Scoped
# to this router's own prefix so it never leaks onto unrelated requests.
_OAUTH_STATE_COOKIE = "pdm_oauth_state"

# Module-level singleton so `GoogleOIDCProvider`'s discovery/JWKS cache
# persists across login attempts (see module docstring). `None` until the
# first real (non-test) request constructs it via `get_oidc_provider()`,
# which itself re-reads `settings` at that moment.
_provider: OIDCProvider | None = None


def _get_provider() -> OIDCProvider:
    """FastAPI dependency. Tests override this entirely
    (`app.dependency_overrides[oauth._get_provider] = lambda: fake`) rather
    than relying on/resetting this cache."""
    global _provider
    if _provider is None:
        _provider = get_oidc_provider()
    return _provider


def _new_code_verifier() -> str:
    """RFC 7636 PKCE code_verifier: 43-128 chars from the unreserved
    alphabet `[A-Za-z0-9-._~]`. `secrets.token_urlsafe` already emits only
    `[A-Za-z0-9_-]` (a subset), so no further re-encoding is needed;
    `token_urlsafe(64)` yields ~86 chars, comfortably in range."""
    return secrets.token_urlsafe(64)


def _code_challenge(verifier: str) -> str:
    """S256 PKCE code_challenge: base64url(sha256(verifier)), no padding."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _cookie_kwargs() -> dict:
    """Mirrors `app.api.auth._cookie_kwargs` exactly (that module is
    frozen/unchanged by this task, per brief, so this is a deliberate small
    duplication rather than an import of a private name across modules —
    keep any change to the local login cookie's shape mirrored here)."""
    return {
        "httponly": True,
        "samesite": "strict",
        # Not "dev" OR "test" — see `app.api.auth._cookie_kwargs`'s comment
        # (a `Secure` cookie is silently dropped by the pytest suite's
        # plain-http client, breaking every login-then-follow-up test).
        "secure": settings.env not in ("dev", "test"),
        "max_age": settings.session_ttl_minutes * 60,
        "path": "/",
    }


def _oauth_state_cookie_kwargs() -> dict:
    """Login-CSRF binding cookie (RFC 6749 §10.12) — see module docstring.

    `SameSite=Lax`, deliberately NOT `Strict`: `/callback` arrives as a
    cross-site top-level navigation (Google's redirect back to us), and a
    `Strict` cookie is dropped on exactly that request, which would break
    every real login. `Lax` still withholds the cookie from cross-site
    XHR/iframe/subrequests, which is all this binding needs to defeat.
    `Max-Age` matches `_STATE_TTL` — the cookie and the DB row it binds to
    go stale together. `Path` is scoped to this router's own prefix so it
    is only ever sent to `/start`/`/callback`, never other endpoints.
    """
    return {
        "httponly": True,
        "samesite": "lax",
        # Not "dev" OR "test" — see `app.api.auth._cookie_kwargs`'s comment.
        "secure": settings.env not in ("dev", "test"),
        "max_age": int(_STATE_TTL.total_seconds()),
        "path": "/api/auth/google",
    }


def _clear_oauth_state_cookie(response: RedirectResponse) -> None:
    """Expire the binding cookie on the terminal redirect — it is single-use,
    same as the DB row it's tied to."""
    response.delete_cookie(_OAUTH_STATE_COOKIE, path="/api/auth/google")


async def _unique_username(db: AsyncSession, base: str) -> str:
    """`base`, or `base-2`, `base-3`, ... — the first not already taken by
    ANY user (local or google). Used only for JIT provisioning (with the
    full normalized email as `base`), so a collision with an existing LOCAL
    user's username is resolved by picking a different username for the NEW
    google user, never by touching the existing one (see module docstring's
    account-linking rule, case 3)."""
    candidate = base
    suffix = 2
    while (
        await db.execute(select(User.id).where(User.username == candidate))
    ).scalar_one_or_none() is not None:
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def _sync_role_region(user: User, entry: ApprovedEmail) -> dict[str, Any]:
    """Re-sync `user.role`/`user.region` from the CURRENT active
    `ApprovedEmail` entry — called on every login for an ALREADY-existing
    user (see module docstring "Role/region source of truth"). The
    allowlist is the live authority, not a first-login snapshot: a returning
    user gets whatever the allowlist says right now, including a downgrade
    (the HIGH this fixes: a revoked-then-reactivated-at-a-lower-role Google
    user must actually lose the old, higher role on next login) or an
    upgrade. Mutates `user` in place; returns an audit-detail dict with
    `{role,region}_changed_{from,to}` keys ONLY for the fields that actually
    changed (empty dict = no-op, so a same-role re-login writes no spurious
    audit noise)."""
    changes: dict[str, Any] = {}
    if user.role != entry.role:
        changes["role_changed_from"] = user.role.value
        changes["role_changed_to"] = entry.role.value
        user.role = entry.role
    if user.region != entry.region:
        changes["region_changed_from"] = user.region
        changes["region_changed_to"] = entry.region
        user.region = entry.region
    return changes


async def _find_or_provision_user(
    db: AsyncSession, *, claims: IDClaims, entry: ApprovedEmail
) -> tuple[User, dict[str, Any]]:
    """See module docstring's "Account-linking rule" for the full
    reasoning — this is that rule's implementation, in the same order.
    Returns `(user, role_region_changes)`: the resolved user (found or
    newly-provisioned) plus an audit-detail dict describing any role/region
    re-sync this call performed on an EXISTING user (empty for a
    freshly-created one, whose role/region are already correct from `entry`
    at creation — see `_sync_role_region`)."""
    user = (
        await db.execute(select(User).where(User.google_sub == claims.sub))
    ).scalar_one_or_none()
    if user is not None:
        return user, _sync_role_region(user, entry)

    email = normalize_email(claims.email)

    # One-email-one-account reconciliation (Plan 12, spec §6): before ever
    # JIT-creating, check whether a self-registered LOCAL account
    # (`app.api.signup`'s `/complete`) already owns this email. Because
    # `User` has no `email` column, this is resolved through the
    # `signup_completed` audit-trail mapping (`local_account_for_email`),
    # NOT by matching `username`. If found, LINK this Google identity onto
    # that existing account (a returning-user path) rather than creating a
    # duplicate: the local user PROVED control of this email at signup
    # (emailed-code + confirmed TOTP) and this Google login PROVES control of
    # the same `email_verified` address — one human, one account, two
    # sign-in methods. `auth_provider` is left `'local'` so the password+TOTP
    # login keeps working; the `google_sub` binding makes future Google
    # logins resolve at the `google_sub` match above. `local_account_for_email`
    # only returns a linkable account (`auth_provider='local'`,
    # `google_sub is None`) that was genuinely self-registered — a
    # coincidental `username == email` local account with no `signup_completed`
    # row returns `None` here, so Plan 11's takeover guard (case 3 below) is
    # untouched.
    local_user = await local_account_for_email(db, email)
    if local_user is not None:
        # `local_account_for_email` only ever returns a `google_sub is None`
        # account, so this is normally a plain assignment. Guard it defensively
        # anyway (belt-and-suspenders with the caller's per-email advisory
        # lock): only bind when currently unbound, and NEVER overwrite an
        # already-set (different) sub — falling through to the safe existing
        # behavior rather than silently reassigning an account's OAuth binding.
        if local_user.google_sub is None:
            local_user.google_sub = claims.sub
        return local_user, _sync_role_region(local_user, entry)

    existing = (
        await db.execute(select(User).where(User.username == email))
    ).scalar_one_or_none()
    if (
        existing is not None
        and existing.auth_provider == "google"
        and existing.google_sub is None
    ):
        # Defensive re-link only — see module docstring case 2. Cannot
        # match a local user: guarded by `auth_provider == "google"`. Only
        # re-link when `google_sub` is currently unset — if it's already
        # bound to a DIFFERENT subject, do not overwrite it (that would
        # silently reassign an existing account's OAuth binding); fall
        # through to JIT-provisioning a separate user instead.
        existing.google_sub = claims.sub
        return existing, _sync_role_region(existing, entry)

    # No existing user, OR an existing LOCAL user whose username happens
    # to equal this email — do not touch/link it (account-takeover
    # prevention). JIT-provision a separate google user.
    name = claims.raw.get("name") if claims.raw else None
    display_name = name if isinstance(name, str) and name.strip() else email
    # "Email IS the username": a JIT-provisioned Google user's login identifier
    # is the full normalized email. `_unique_username` is retained ONLY as the
    # takeover-guard's collision resolver (case 3): the sole way to reach here
    # with the email already taken as a username is an untouched, NON-self-
    # registered LOCAL account whose username happens to equal this email (no
    # `signup_completed` row, so `local_account_for_email` returned None above)
    # — that account must never be hijacked, so the new Google user takes a
    # disambiguated `email-2` username instead of colliding on the unique index.
    # In the normal case (no such collision) the username is exactly the email.
    username = await _unique_username(db, email)
    new_user = User(
        username=username,
        display_name=display_name,
        role=entry.role,
        region=entry.region,
        auth_provider="google",
        google_sub=claims.sub,
        password_hash=None,
        totp_secret=None,
    )
    db.add(new_user)
    return new_user, {}


class EnabledResponse(BaseModel):
    enabled: bool


@router.get("/enabled", response_model=EnabledResponse)
async def google_enabled(
    provider: Annotated[OIDCProvider, Depends(_get_provider)],
) -> EnabledResponse:
    return EnabledResponse(enabled=provider.enabled())


@router.get("/start")
async def google_start(
    provider: Annotated[OIDCProvider, Depends(_get_provider)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RedirectResponse:
    if not provider.enabled():
        raise HTTPException(status_code=404)

    # Opportunistic sweep of stale handshake rows (see
    # `app.models.oauth_state` module docstring: no dedicated scheduler job
    # for this — bounds table growth from abandoned handshakes for free).
    cutoff = datetime.now(UTC) - _STATE_TTL
    await db.execute(delete(OAuthState).where(OAuthState.created_at < cutoff))

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    code_verifier = _new_code_verifier()
    code_challenge = _code_challenge(code_verifier)

    db.add(OAuthState(state=state, nonce=nonce, code_verifier=code_verifier))
    await db.commit()

    url = provider.authorization_url(state=state, nonce=nonce, code_challenge=code_challenge)
    redirect = RedirectResponse(url=url, status_code=302)
    redirect.set_cookie(_OAUTH_STATE_COOKIE, state, **_oauth_state_cookie_kwargs())
    return redirect


async def _audit_login_failed(db: AsyncSession, *, reason: str) -> None:
    """Non-PII audit row for a rejected/failed OAuth attempt (LOW fix, Plan
    11 whole-plan review — spec B.4 "every OAuth login/reject is audited",
    previously only the allowlist-denial and email-not-verified paths did
    this). Never pass the authorization `code`, any token, or claim
    contents as `reason` — only a fixed, closed set of short reason strings
    (`invalid_state`, `oidc_exchange`, `user_cancelled`). Committed in its
    own small transaction so the caller's subsequent redirect response is
    unaffected either way."""
    db.add(AuditLog(action="oauth_login_failed", details={"reason": reason}))
    await db.commit()


@router.get("/callback")
async def google_callback(
    state: str,
    provider: Annotated[OIDCProvider, Depends(_get_provider)],
    db: Annotated[AsyncSession, Depends(get_db)],
    code: str | None = None,
    error: str | None = None,
    oauth_state_cookie: Annotated[str | None, Cookie(alias=_OAUTH_STATE_COOKIE)] = None,
) -> RedirectResponse:
    if not provider.enabled():
        raise HTTPException(status_code=404)

    # Consent-screen cancel (LOW fix, Plan 11 whole-plan review): Google
    # redirects here with `?error=access_denied&state=...` and NO `code`
    # when the user declines at the consent screen. `code` used to be a
    # required `str`, so FastAPI rejected this as a raw 422 JSON response in
    # the browser instead of the Hebrew-handled landing every other failure
    # gets. Treat "no code" or "an explicit error param" the same as any
    # other pre-exchange failure: redirect to the existing `auth_error=oidc`
    # landing (`LoginPage.tsx` already renders it), clear the handshake
    # cookie, and audit it distinctly from a real OIDC-exchange failure.
    if code is None or error is not None:
        await _audit_login_failed(db, reason="user_cancelled")
        redirect = RedirectResponse(url="/?auth_error=oidc", status_code=302)
        _clear_oauth_state_cookie(redirect)
        return redirect

    # Login-CSRF binding check (RFC 6749 §10.12) — see module docstring.
    # Must hold BEFORE we ever touch the DB row: a missing/mismatched
    # cookie means this request did not originate from the browser that
    # called `/start`, so we reject it without consuming anything or
    # creating a session. The row stays intact for the legitimate browser
    # (the one actually holding the matching cookie) to still complete.
    if oauth_state_cookie is None or oauth_state_cookie != state:
        await _audit_login_failed(db, reason="invalid_state")
        raise HTTPException(status_code=400, detail="invalid_state")

    # Atomic single-use consume: `DELETE ... RETURNING` in one statement so
    # two concurrent callbacks for the same `state` can never both read a
    # live row before either delete commits (the select-then-delete this
    # replaces was a genuine, if narrow, TOCTOU).
    result = await db.execute(
        delete(OAuthState)
        .where(OAuthState.state == state)
        .returning(OAuthState.nonce, OAuthState.code_verifier, OAuthState.created_at)
    )
    row = result.first()
    await db.commit()
    if row is None:
        await _audit_login_failed(db, reason="invalid_state")
        raise HTTPException(status_code=400, detail="invalid_state")

    nonce, code_verifier, created_at = row
    expired = created_at < datetime.now(UTC) - _STATE_TTL
    if expired:
        await _audit_login_failed(db, reason="invalid_state")
        raise HTTPException(status_code=400, detail="invalid_state")

    try:
        claims = await provider.exchange_code(code=code, code_verifier=code_verifier, nonce=nonce)
    except OIDCError:
        # No PII beyond "an OIDC exchange failed" — never log/audit the code
        # or any claim contents on this path.
        await _audit_login_failed(db, reason="oidc_exchange")
        redirect = RedirectResponse(url="/?auth_error=oidc", status_code=302)
        _clear_oauth_state_cookie(redirect)
        return redirect

    if not claims.email_verified:
        # Defense-in-depth only: `GoogleOIDCProvider.exchange_code` (Task 2)
        # already enforces `email_verified is True` before ever returning
        # claims, so this should be unreachable against the real provider —
        # kept so a differently-behaved `OIDCProvider` can never bypass it.
        db.add(AuditLog(action="oauth_login_denied", details={"reason": "email_not_verified"}))
        await db.commit()
        redirect = RedirectResponse(url="/?auth_error=denied", status_code=302)
        _clear_oauth_state_cookie(redirect)
        return redirect

    email = normalize_email(claims.email)
    entry = await find_active(db, email)
    if entry is None:
        db.add(AuditLog(actor=email, action="oauth_login_denied", details={"email": email}))
        await db.commit()
        redirect = RedirectResponse(url="/?auth_error=denied", status_code=302)
        _clear_oauth_state_cookie(redirect)
        return redirect

    # Serialize this callback against a concurrent `app.api.signup`'s
    # `/complete` (and against another concurrent Google callback) for the
    # SAME email, using the EXACT same per-email transaction advisory lock key
    # `/complete` and `/request` use (`pg_advisory_xact_lock(hashtext(email))`
    # over the normalized email). Without this, a `/complete` JIT-creating a
    # LOCAL user and this callback JIT-provisioning a GOOGLE user would both
    # pass their independent "no account yet" checks and both create a `User`
    # for one email (there is no DB uniqueness backstop — `User` has no `email`
    # column); two concurrent Google callbacks for a brand-new email would
    # likewise both provision. Acquired in THIS request's transaction (after
    # the last intermediate commit above, before any account read/write), it
    # is held through the final commit below and auto-released then. The loser
    # then sees the winner's committed `signup_completed`/`oauth_login` account
    # via `_find_or_provision_user`'s `local_account_for_email`/`google_sub`
    # lookups and LINKS/returns the single account instead of duplicating it.
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtext(email))))

    user, role_region_changes = await _find_or_provision_user(db, claims=claims, entry=entry)
    await db.flush()  # assigns user.id for a freshly-created user

    # Issue the SAME session mechanism `app.services.auth.login()` uses —
    # never `login()` itself (see module + `login()`'s own docstrings for
    # why a google user must never reach that function).
    token = auth_svc.issue_session(db, user)
    audit_details: dict[str, Any] = {"email": email, "user_id": user.id}
    # Only present when this login actually re-synced an existing user's
    # role/region from the allowlist (see `_sync_role_region`) — a
    # privilege change effected purely by logging in must be traceable.
    audit_details.update(role_region_changes)
    db.add(AuditLog(
        actor=user.username, action="oauth_login",
        details=audit_details,
    ))
    await db.commit()

    redirect = RedirectResponse(url="/", status_code=302)
    redirect.set_cookie(SESSION_COOKIE, token, **_cookie_kwargs())
    _clear_oauth_state_cookie(redirect)
    return redirect
