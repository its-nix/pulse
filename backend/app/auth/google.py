"""Google OIDC provider (Plan 11 Task 2, spec Track B).

`GoogleOIDCProvider` implements `app.auth.provider.OIDCProvider` against
Google's OIDC discovery document and JWKS. Library choice: `joserfc` (the
JOSE/JWT engine `authlib` itself now ships and recommends over its own
deprecated `authlib.jose` — see https://jose.authlib.org) for ID-token
signature verification and JWKS parsing; plain `httpx.AsyncClient` (this
codebase's existing pattern, see `app.llm.opencode.OpenCodeProvider`) for
the discovery/token/JWKS HTTP calls, so respx mocks this the same way
`test_narration.py` mocks OpenCode.

Endpoint sourcing (binding design note): `authorization_url` is a
SYNCHRONOUS method per the `OIDCProvider` Protocol (Task 3 calls it to
build a redirect response with no `await` available), so it cannot itself
perform network I/O to look up `authorization_endpoint` from the discovery
doc. Google's authorization endpoint is a stable, publicly documented
constant (https://developers.google.com/identity/protocols/oauth2/web-server
- "https://accounts.google.com/o/oauth2/v2/auth"), so it is hardcoded
below as `_AUTHORIZATION_ENDPOINT`. The security-critical endpoints —
`token_endpoint` and `jwks_uri`, both used only from the async
`exchange_code` path — ARE looked up dynamically from the cached
discovery document, exactly as the brief specifies, so a Google-side
rotation of either is still honored.

ID-token validation checklist (exchange_code, non-negotiable, spec Track
B / Plan 11 Global Constraints):
  1. POST the token endpoint with the authorization code + PKCE
     `code_verifier` + client credentials + `redirect_uri`.
  2. Verify the returned `id_token`'s signature against Google's JWKS
     (RS256 only — no `alg=none`/HMAC-confusion path), refetching the
     JWKS once on a `kid` miss (key rotation) before giving up.
  3. `iss` must be exactly `https://accounts.google.com` or
     `accounts.google.com` (Google emits either historically).
  4. `aud` must equal the configured client id.
  5. `exp` must not have passed.
  6. `nonce` must match the value generated for this login attempt.
  7. `email_verified` must be `True` (not merely truthy/a string).
  8. `nbf` (if present) must not be in the future, and `iat` (if present)
     must not be unreasonably in the future — both allow a small bounded
     clock-skew (`_CLOCK_SKEW_S`) applied consistently to both checks.
     Google never actually sets a future `nbf`/`iat`, so this is
     spec-completeness hardening (OIDC/JWT allow it in principle), not a
     fix for an observed bypass. `exp` (step 5) intentionally keeps its
     existing zero-skew comparison — that check is already approved and
     is not touched by this hardening pass.
Any failure at any step raises `OIDCError` — see `provider.py`'s module
docstring for why this is a hard security invariant, not a style choice.

Additional defense-in-depth (not part of the ID-token claim checklist
above, but hardened alongside it): the discovery-sourced `token_endpoint`
and `jwks_uri` are required to be `https://` before use (in case
discovery is ever repointed), and every `response.json()` call (token
endpoint, discovery document, JWKS) is wrapped so a malformed 200 body
raises `OIDCError` instead of an uncaught `json.JSONDecodeError` —
fail-closed with the module's own exception type.
"""

from __future__ import annotations

import logging
import time
from typing import Any
from urllib.parse import urlencode

import httpx
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet

from app.auth.provider import IDClaims, OIDCError
from app.core.config import settings

logger = logging.getLogger(__name__)

_DISCOVERY_URL = "https://accounts.google.com/.well-known/openid-configuration"
_AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
_VALID_ISSUERS = frozenset({"https://accounts.google.com", "accounts.google.com"})
_SCOPES = "openid email profile"
_ALGORITHMS = ["RS256"]
_HTTP_TIMEOUT_S = 10.0
_CLOCK_SKEW_S = 60.0
"""Bounded leniency for the `nbf`/`iat` future-timestamp checks only (see
module docstring step 8). `exp` (step 5) deliberately keeps its existing
zero-skew comparison — that logic is already approved and unchanged."""


def _require_https(url: Any, *, field: str) -> str:
    """Defense-in-depth: discovery-sourced endpoint URLs must be `https://`
    before we ever hand them to `httpx` (which would carry `client_secret`
    to `token_endpoint`). `_DISCOVERY_URL` itself is a hardcoded HTTPS
    constant, but `token_endpoint`/`jwks_uri` come verbatim from the parsed
    discovery JSON, so this guards against a repointed/compromised
    discovery response."""
    if not isinstance(url, str) or not url.startswith("https://"):
        raise OIDCError(f"discovery {field} is not a valid https:// URL: {url!r}")
    return url


class GoogleOIDCProvider:
    """`OIDCProvider` for Google. Disabled (see `enabled()`) when
    `settings.google_oauth_client_id` is empty — same optional-feature
    pattern as VAPID/OpenCode (empty config -> feature silently off, demo
    never requires it).

    Caches the discovery document and JWKS on the instance (not
    module-level — see Task 2 report for the tradeoff) so repeated
    `exchange_code` calls on the SAME instance don't refetch either on
    every login; a JWKS `kid` miss triggers exactly one refetch before
    `exchange_code` gives up and raises `OIDCError`.
    """

    def __init__(self) -> None:
        self._client_id = settings.google_oauth_client_id
        self._client_secret = settings.google_oauth_client_secret
        self._redirect_uri = settings.google_oauth_redirect_uri
        self._discovery: dict[str, Any] | None = None
        self._jwks: KeySet | None = None

    def enabled(self) -> bool:
        return bool(self._client_id)

    def authorization_url(self, *, state: str, nonce: str, code_challenge: str) -> str:
        if not self.enabled():
            raise OIDCError("Google OIDC provider is not configured (empty client id)")
        params = {
            "client_id": self._client_id,
            "redirect_uri": self._redirect_uri,
            "response_type": "code",
            "scope": _SCOPES,
            "access_type": "online",
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        return f"{_AUTHORIZATION_ENDPOINT}?{urlencode(params)}"

    async def exchange_code(self, *, code: str, code_verifier: str, nonce: str) -> IDClaims:
        if not self.enabled():
            raise OIDCError("Google OIDC provider is not configured (empty client id)")

        try:
            async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT_S) as client:
                discovery = await self._discovery_doc(client)
                token_endpoint = _require_https(discovery["token_endpoint"], field="token_endpoint")
                data = {
                    "code": code,
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                    "redirect_uri": self._redirect_uri,
                    "grant_type": "authorization_code",
                    "code_verifier": code_verifier,
                }
                response = await client.post(token_endpoint, data=data)
                response.raise_for_status()
                try:
                    token_response = response.json()
                except ValueError as exc:
                    raise OIDCError(
                        f"Google token endpoint response is not valid JSON: {exc}"
                    ) from exc
                id_token = token_response.get("id_token")
                if not isinstance(id_token, str) or not id_token:
                    raise OIDCError("token endpoint response missing id_token")

                claims = await self._verify_id_token(client, id_token)
        except httpx.HTTPError as exc:
            raise OIDCError(f"Google token endpoint request failed: {exc}") from exc
        except KeyError as exc:
            raise OIDCError(f"Google discovery document missing key: {exc}") from exc

        self._validate_claims(claims, nonce=nonce)

        sub = claims.get("sub")
        email = claims.get("email")
        if not isinstance(sub, str) or not sub:
            raise OIDCError("id_token missing sub claim")
        if not isinstance(email, str) or not email:
            raise OIDCError("id_token missing email claim")

        return IDClaims(
            sub=sub,
            email=email,
            email_verified=claims.get("email_verified") is True,
            raw=claims,
        )

    async def _discovery_doc(self, client: httpx.AsyncClient) -> dict[str, Any]:
        if self._discovery is None:
            response = await client.get(_DISCOVERY_URL)
            response.raise_for_status()
            try:
                self._discovery = response.json()
            except ValueError as exc:
                raise OIDCError(f"Google discovery document is not valid JSON: {exc}") from exc
        return self._discovery

    async def _jwks_keyset(
        self, client: httpx.AsyncClient, *, force_refresh: bool = False
    ) -> KeySet:
        if self._jwks is None or force_refresh:
            discovery = await self._discovery_doc(client)
            jwks_uri = _require_https(discovery["jwks_uri"], field="jwks_uri")
            response = await client.get(jwks_uri)
            response.raise_for_status()
            try:
                jwks_json = response.json()
            except ValueError as exc:
                raise OIDCError(f"JWKS response is not valid JSON: {exc}") from exc
            self._jwks = KeySet.import_key_set(jwks_json)
        return self._jwks

    async def _verify_id_token(self, client: httpx.AsyncClient, id_token: str) -> dict[str, Any]:
        """Verify signature against the cached JWKS; on ANY failure (bad
        signature, unknown `kid`, ...) refetch the JWKS exactly once
        (handles Google's routine key rotation) and retry before giving
        up. Raises `OIDCError` if the retry also fails.
        """
        try:
            keyset = await self._jwks_keyset(client)
            token = jwt.decode(id_token, keyset, algorithms=_ALGORITHMS)
        except JoseError:
            try:
                keyset = await self._jwks_keyset(client, force_refresh=True)
                token = jwt.decode(id_token, keyset, algorithms=_ALGORITHMS)
            except (JoseError, httpx.HTTPError) as exc:
                raise OIDCError(f"id_token signature verification failed: {exc}") from exc
        except httpx.HTTPError as exc:
            raise OIDCError(f"JWKS fetch failed: {exc}") from exc
        return dict(token.claims)

    def _validate_claims(self, claims: dict[str, Any], *, nonce: str) -> None:
        """Steps 3-8 of the module docstring's validation checklist."""
        iss = claims.get("iss")
        if iss not in _VALID_ISSUERS:
            raise OIDCError(f"unexpected id_token issuer: {iss!r}")

        aud = claims.get("aud")
        if aud != self._client_id:
            raise OIDCError("id_token audience does not match configured client id")

        exp = claims.get("exp")
        if not isinstance(exp, int | float) or exp < time.time():
            raise OIDCError("id_token has expired")

        if claims.get("nonce") != nonce:
            raise OIDCError("id_token nonce does not match this login attempt")

        if claims.get("email_verified") is not True:
            raise OIDCError("Google account email is not verified")

        # Step 8 (completeness hardening, see module docstring): both
        # claims are OPTIONAL per OIDC/JWT — absent is fine, only a
        # future value (beyond a small bounded skew) is rejected. Google
        # never actually sets a future nbf/iat; this guards the spec gap
        # rather than an observed bypass.
        now = time.time()
        nbf = claims.get("nbf")
        if nbf is not None:
            if not isinstance(nbf, int | float) or nbf > now + _CLOCK_SKEW_S:
                raise OIDCError("id_token nbf (not-before) is in the future")

        iat = claims.get("iat")
        if iat is not None:
            if not isinstance(iat, int | float) or iat > now + _CLOCK_SKEW_S:
                raise OIDCError("id_token iat (issued-at) is unreasonably in the future")


class _DisabledOIDCProvider:
    """Sentinel returned by `get_oidc_provider()` when no client id is
    configured. Task 3 is expected to check `.enabled()` and never reach
    `authorization_url`/`exchange_code` on this sentinel, but both raise
    `OIDCError` defensively rather than silently doing nothing.
    """

    def enabled(self) -> bool:
        return False

    def authorization_url(self, *, state: str, nonce: str, code_challenge: str) -> str:
        raise OIDCError("Google OIDC provider is not configured (empty client id)")

    async def exchange_code(self, *, code: str, code_verifier: str, nonce: str) -> IDClaims:
        raise OIDCError("Google OIDC provider is not configured (empty client id)")


def get_oidc_provider() -> GoogleOIDCProvider | _DisabledOIDCProvider:
    """Factory for Task 3: a fresh `GoogleOIDCProvider` reading current
    settings when configured, else the disabled sentinel — mirrors
    `app.llm.narrate`'s per-call `OpenCodeProvider() if settings.opencode_api_key
    else TemplateNarrator()` selection exactly. Each call re-reads
    `settings`, so toggling config takes effect immediately (no stale
    singleton), at the cost of the discovery/JWKS cache resetting per
    call — see Task 2 report for why that tradeoff was chosen and what a
    long-lived-instance alternative would look like.
    """
    provider = GoogleOIDCProvider()
    return provider if provider.enabled() else _DisabledOIDCProvider()
