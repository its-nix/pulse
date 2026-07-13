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
  2. Only if (1) misses: `User.username == normalize_email(claims.email)`
     **AND** that user's `auth_provider == 'google'` — a defensive re-link
     for the (should-not-happen-in-practice) case where a Google user's
     `google_sub` lookup somehow missed. This still can never match a
     LOCAL user, because of the explicit `auth_provider == 'google'` guard.
  3. Anything else — no existing user, OR an existing user matched by
     username but it is `auth_provider='local'` — is **not linked**. A
     brand-new `auth_provider='google'` user is JIT-provisioned instead,
     with a username derived from the email's local-part and
     disambiguated (`_unique_username`) if that collides with anything
     (including the untouched local account). The local account is never
     read from beyond this one lookup, never written to, and never
     logged into via this path.

This is deliberate: `User` has no `email` column (only `username`), so
"the same email" for an existing LOCAL account can only ever mean "a
local user whose username happens to equal that email string" — case (3)
above is exactly that scenario, and it always resolves to provisioning a
*separate* google user rather than hijacking the local one.

**Role/region source of truth:** JIT provisioning copies `role`/`region`
verbatim from the matched `ApprovedEmail` entry — never inferred from the
Google profile (Plan 11 Global Constraints) — see `_find_or_provision_user`.

**No TOTP, ever, on this path:** the session is issued directly via
`app.services.auth.issue_session` (added by this task specifically so
this module can reuse the exact same session-creation `login()` uses,
without weakening it) — a Google user is NEVER passed to
`app.services.auth.login()` (the local password+TOTP path). See that
function's own new guard (Task 3) for the defense-in-depth backstop if
this invariant is ever violated by a future change.

**Transient handshake state:** see `app.models.oauth_state.OAuthState`'s
module docstring for the DB-table-vs-in-process-dict decision. `state` is
single-use — deleted the instant it's read by `/callback`, before even
checking whether it's expired, so a replayed `state` can never succeed
twice regardless of how the rest of the callback turns out.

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
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import delete, select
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

router = APIRouter(prefix="/api/auth/google")

_STATE_TTL = timedelta(minutes=10)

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
        "secure": settings.env != "dev",
        "max_age": settings.session_ttl_minutes * 60,
        "path": "/",
    }


def _username_base(email: str) -> str:
    local_part = email.split("@", 1)[0].strip()
    return local_part[:56] or "google-user"


async def _unique_username(db: AsyncSession, base: str) -> str:
    """`base`, or `base-2`, `base-3`, ... — the first not already taken by
    ANY user (local or google). Used only for JIT provisioning, so a
    collision with an existing LOCAL user's username is resolved by
    picking a different username for the NEW google user, never by
    touching the existing one (see module docstring's account-linking
    rule, case 3)."""
    candidate = base
    suffix = 2
    while (
        await db.execute(select(User.id).where(User.username == candidate))
    ).scalar_one_or_none() is not None:
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


async def _find_or_provision_user(
    db: AsyncSession, *, claims: IDClaims, entry: ApprovedEmail
) -> User:
    """See module docstring's "Account-linking rule" for the full
    reasoning — this is that rule's implementation, in the same order."""
    user = (
        await db.execute(select(User).where(User.google_sub == claims.sub))
    ).scalar_one_or_none()
    if user is not None:
        return user

    email = normalize_email(claims.email)
    existing = (
        await db.execute(select(User).where(User.username == email))
    ).scalar_one_or_none()
    if existing is not None and existing.auth_provider == "google":
        # Defensive re-link only — see module docstring case 2. Cannot
        # match a local user: guarded by `auth_provider == "google"`.
        existing.google_sub = claims.sub
        return existing

    # No existing user, OR an existing LOCAL user whose username happens
    # to equal this email — do not touch/link it (account-takeover
    # prevention). JIT-provision a separate google user.
    name = claims.raw.get("name") if claims.raw else None
    display_name = name if isinstance(name, str) and name.strip() else email
    username = await _unique_username(db, _username_base(email))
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
    return new_user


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
    return RedirectResponse(url=url, status_code=302)


@router.get("/callback")
async def google_callback(
    code: str,
    state: str,
    provider: Annotated[OIDCProvider, Depends(_get_provider)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RedirectResponse:
    if not provider.enabled():
        raise HTTPException(status_code=404)

    stored = (
        await db.execute(select(OAuthState).where(OAuthState.state == state))
    ).scalar_one_or_none()
    if stored is None:
        raise HTTPException(status_code=400, detail="invalid_state")

    nonce, code_verifier = stored.nonce, stored.code_verifier
    expired = stored.created_at < datetime.now(UTC) - _STATE_TTL
    # Single-use regardless of outcome (CSRF/replay hardening): consume now,
    # before even checking expiry, so a retried request with this state can
    # never succeed twice.
    await db.delete(stored)
    await db.commit()
    if expired:
        raise HTTPException(status_code=400, detail="invalid_state")

    try:
        claims = await provider.exchange_code(code=code, code_verifier=code_verifier, nonce=nonce)
    except OIDCError:
        # No PII beyond "an OIDC exchange failed" — never log/audit the code
        # or any claim contents on this path.
        return RedirectResponse(url="/?auth_error=oidc", status_code=302)

    if not claims.email_verified:
        # Defense-in-depth only: `GoogleOIDCProvider.exchange_code` (Task 2)
        # already enforces `email_verified is True` before ever returning
        # claims, so this should be unreachable against the real provider —
        # kept so a differently-behaved `OIDCProvider` can never bypass it.
        db.add(AuditLog(action="oauth_login_denied", details={"reason": "email_not_verified"}))
        await db.commit()
        return RedirectResponse(url="/?auth_error=denied", status_code=302)

    email = normalize_email(claims.email)
    entry = await find_active(db, email)
    if entry is None:
        db.add(AuditLog(actor=email, action="oauth_login_denied", details={"email": email}))
        await db.commit()
        return RedirectResponse(url="/?auth_error=denied", status_code=302)

    user = await _find_or_provision_user(db, claims=claims, entry=entry)
    await db.flush()  # assigns user.id for a freshly-created user

    # Issue the SAME session mechanism `app.services.auth.login()` uses —
    # never `login()` itself (see module + `login()`'s own docstrings for
    # why a google user must never reach that function).
    token = auth_svc.issue_session(db, user)
    db.add(AuditLog(
        actor=user.username, action="oauth_login",
        details={"email": email, "user_id": user.id},
    ))
    await db.commit()

    redirect = RedirectResponse(url="/", status_code=302)
    redirect.set_cookie(SESSION_COOKIE, token, **_cookie_kwargs())
    return redirect
