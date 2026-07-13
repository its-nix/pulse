"""OIDC provider seam tests (Plan 11 Task 2): GoogleOIDCProvider, respx-mocked.

ID tokens are signed with a REAL RSA key via `joserfc` (not mocked away) so
signature verification is genuinely exercised — same principle as OpenCode's
respx tests (`test_narration.py`) but for the security-critical validation
path instead of a chat-completions response shape.
"""

from __future__ import annotations

import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx
from joserfc import jwt
from joserfc.jwk import KeySet, RSAKey

from app.auth.google import GoogleOIDCProvider, get_oidc_provider
from app.auth.provider import OIDCError
from app.core.config import settings

_DISCOVERY_URL = "https://accounts.google.com/.well-known/openid-configuration"
_TOKEN_URL = "https://oauth2.example/token"
_JWKS_URL = "https://oauth2.example/jwks"

_CLIENT_ID = "test-client-id.apps.googleusercontent.com"
_REDIRECT_URI = "https://vps.example.ts.net/api/auth/google/callback"


@pytest.fixture()
def oidc_settings(monkeypatch):
    monkeypatch.setattr(settings, "google_oauth_client_id", _CLIENT_ID)
    monkeypatch.setattr(settings, "google_oauth_client_secret", "test-secret")
    monkeypatch.setattr(settings, "google_oauth_redirect_uri", _REDIRECT_URI)


@pytest.fixture()
def signing_key():
    return RSAKey.generate_key(2048, parameters={"kid": "good-kid"}, private=True)


@pytest.fixture()
def other_key():
    """A different key (different material), reused with the SAME kid as
    `signing_key` for the bad-signature test — a `kid` match alone must
    never be treated as a valid signature."""
    return RSAKey.generate_key(2048, parameters={"kid": "good-kid"}, private=True)


def _discovery_response() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "issuer": "https://accounts.google.com",
            "authorization_endpoint": "https://accounts.google.com/o/oauth2/v2/auth",
            "token_endpoint": _TOKEN_URL,
            "jwks_uri": _JWKS_URL,
        },
    )


def _jwks_response(*keys: RSAKey) -> httpx.Response:
    return httpx.Response(200, json=KeySet(list(keys)).as_dict())


def _make_id_token(key: RSAKey, **overrides) -> str:
    now = int(time.time())
    claims = {
        "iss": "https://accounts.google.com",
        "aud": _CLIENT_ID,
        "sub": "google-sub-123",
        "email": "user@example.com",
        "email_verified": True,
        "nonce": "expected-nonce",
        "iat": now,
        "exp": now + 300,
    }
    claims.update(overrides)
    header = {"alg": "RS256", "kid": key.kid}
    return jwt.encode(header, claims, key)


def _mock_token_endpoint(id_token: str, status_code: int = 200) -> None:
    if status_code == 200:
        respx.post(_TOKEN_URL).mock(
            return_value=httpx.Response(
                200, json={"access_token": "at-123", "id_token": id_token, "token_type": "Bearer"}
            )
        )
    else:
        respx.post(_TOKEN_URL).mock(
            return_value=httpx.Response(status_code, json={"error": "boom"})
        )


# --- enabled() / factory -----------------------------------------------------


def test_enabled_false_when_client_id_empty(monkeypatch):
    monkeypatch.setattr(settings, "google_oauth_client_id", "")
    provider = GoogleOIDCProvider()
    assert provider.enabled() is False


def test_enabled_true_when_client_id_set(oidc_settings):
    provider = GoogleOIDCProvider()
    assert provider.enabled() is True


def test_get_oidc_provider_returns_disabled_sentinel_when_no_client_id(monkeypatch):
    monkeypatch.setattr(settings, "google_oauth_client_id", "")
    provider = get_oidc_provider()
    assert provider.enabled() is False
    with pytest.raises(OIDCError):
        provider.authorization_url(state="s", nonce="n", code_challenge="c")


def test_get_oidc_provider_returns_google_provider_when_configured(oidc_settings):
    provider = get_oidc_provider()
    assert provider.enabled() is True
    assert isinstance(provider, GoogleOIDCProvider)


# --- authorization_url --------------------------------------------------------


def test_authorization_url_carries_state_nonce_pkce_and_scopes(oidc_settings):
    provider = GoogleOIDCProvider()

    url = provider.authorization_url(
        state="state-xyz", nonce="nonce-xyz", code_challenge="chal-xyz"
    )

    parsed = urlparse(url)
    assert parsed.scheme == "https"
    assert parsed.netloc == "accounts.google.com"
    assert parsed.path == "/o/oauth2/v2/auth"
    qs = parse_qs(parsed.query)
    assert qs["client_id"] == [_CLIENT_ID]
    assert qs["redirect_uri"] == [_REDIRECT_URI]
    assert qs["response_type"] == ["code"]
    assert qs["scope"] == ["openid email profile"]
    assert qs["access_type"] == ["online"]
    assert qs["state"] == ["state-xyz"]
    assert qs["nonce"] == ["nonce-xyz"]
    assert qs["code_challenge"] == ["chal-xyz"]
    assert qs["code_challenge_method"] == ["S256"]


def test_authorization_url_raises_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "google_oauth_client_id", "")
    provider = GoogleOIDCProvider()
    with pytest.raises(OIDCError):
        provider.authorization_url(state="s", nonce="n", code_challenge="c")


# --- exchange_code: happy path -------------------------------------------------


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_valid_token_returns_id_claims(oidc_settings, signing_key):
    respx.get(_DISCOVERY_URL).mock(return_value=_discovery_response())
    respx.get(_JWKS_URL).mock(return_value=_jwks_response(signing_key))
    id_token = _make_id_token(signing_key)
    _mock_token_endpoint(id_token)

    provider = GoogleOIDCProvider()
    claims = await provider.exchange_code(
        code="auth-code-123", code_verifier="verifier-123", nonce="expected-nonce"
    )

    assert claims.sub == "google-sub-123"
    assert claims.email == "user@example.com"
    assert claims.email_verified is True
    assert claims.raw["aud"] == _CLIENT_ID


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_caches_discovery_across_calls(oidc_settings, signing_key):
    """Two exchanges on the SAME instance should only fetch discovery once."""
    discovery_route = respx.get(_DISCOVERY_URL).mock(return_value=_discovery_response())
    respx.get(_JWKS_URL).mock(return_value=_jwks_response(signing_key))

    provider = GoogleOIDCProvider()
    for _ in range(2):
        id_token = _make_id_token(signing_key)
        _mock_token_endpoint(id_token)
        await provider.exchange_code(code="c", code_verifier="v", nonce="expected-nonce")

    assert discovery_route.call_count == 1


# --- exchange_code: rejection matrix -------------------------------------------


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_rejects_bad_signature(oidc_settings, signing_key, other_key):
    respx.get(_DISCOVERY_URL).mock(return_value=_discovery_response())
    # JWKS only ever publishes `signing_key`'s public half.
    respx.get(_JWKS_URL).mock(return_value=_jwks_response(signing_key))
    # Token signed with a DIFFERENT key (same kid) -> signature must fail
    # even though the kid "matches".
    bad_token = _make_id_token(other_key)
    _mock_token_endpoint(bad_token)

    provider = GoogleOIDCProvider()
    with pytest.raises(OIDCError):
        await provider.exchange_code(code="c", code_verifier="v", nonce="expected-nonce")


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_refetches_jwks_once_on_kid_miss(oidc_settings, signing_key):
    """First JWKS fetch returns a keyset that doesn't contain the signing
    key at all (simulating a rotation the cache hasn't seen yet); the
    second (refetched) JWKS does — exchange_code must succeed via the
    refetch rather than giving up after the first miss.
    """
    respx.get(_DISCOVERY_URL).mock(return_value=_discovery_response())
    stale_key = RSAKey.generate_key(2048, parameters={"kid": "stale-kid"}, private=True)
    jwks_route = respx.get(_JWKS_URL).mock(
        side_effect=[_jwks_response(stale_key), _jwks_response(signing_key)]
    )
    id_token = _make_id_token(signing_key)
    _mock_token_endpoint(id_token)

    provider = GoogleOIDCProvider()
    claims = await provider.exchange_code(code="c", code_verifier="v", nonce="expected-nonce")

    assert claims.sub == "google-sub-123"
    assert jwks_route.call_count == 2


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_rejects_wrong_audience(oidc_settings, signing_key):
    respx.get(_DISCOVERY_URL).mock(return_value=_discovery_response())
    respx.get(_JWKS_URL).mock(return_value=_jwks_response(signing_key))
    id_token = _make_id_token(signing_key, aud="some-other-client-id")
    _mock_token_endpoint(id_token)

    provider = GoogleOIDCProvider()
    with pytest.raises(OIDCError):
        await provider.exchange_code(code="c", code_verifier="v", nonce="expected-nonce")


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_rejects_expired_token(oidc_settings, signing_key):
    respx.get(_DISCOVERY_URL).mock(return_value=_discovery_response())
    respx.get(_JWKS_URL).mock(return_value=_jwks_response(signing_key))
    now = int(time.time())
    id_token = _make_id_token(signing_key, iat=now - 600, exp=now - 300)
    _mock_token_endpoint(id_token)

    provider = GoogleOIDCProvider()
    with pytest.raises(OIDCError):
        await provider.exchange_code(code="c", code_verifier="v", nonce="expected-nonce")


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_rejects_nonce_mismatch(oidc_settings, signing_key):
    respx.get(_DISCOVERY_URL).mock(return_value=_discovery_response())
    respx.get(_JWKS_URL).mock(return_value=_jwks_response(signing_key))
    id_token = _make_id_token(signing_key, nonce="token-has-this-nonce")
    _mock_token_endpoint(id_token)

    provider = GoogleOIDCProvider()
    with pytest.raises(OIDCError):
        await provider.exchange_code(code="c", code_verifier="v", nonce="expected-nonce")


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_rejects_email_not_verified(oidc_settings, signing_key):
    respx.get(_DISCOVERY_URL).mock(return_value=_discovery_response())
    respx.get(_JWKS_URL).mock(return_value=_jwks_response(signing_key))
    id_token = _make_id_token(signing_key, email_verified=False)
    _mock_token_endpoint(id_token)

    provider = GoogleOIDCProvider()
    with pytest.raises(OIDCError):
        await provider.exchange_code(code="c", code_verifier="v", nonce="expected-nonce")


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_rejects_token_endpoint_http_error(oidc_settings):
    respx.get(_DISCOVERY_URL).mock(return_value=_discovery_response())
    respx.post(_TOKEN_URL).mock(return_value=httpx.Response(400, json={"error": "invalid_grant"}))

    provider = GoogleOIDCProvider()
    with pytest.raises(OIDCError):
        await provider.exchange_code(code="bad-code", code_verifier="v", nonce="expected-nonce")


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_rejects_token_endpoint_transport_error(oidc_settings):
    respx.get(_DISCOVERY_URL).mock(return_value=_discovery_response())
    respx.post(_TOKEN_URL).mock(side_effect=httpx.TimeoutException("boom"))

    provider = GoogleOIDCProvider()
    with pytest.raises(OIDCError):
        await provider.exchange_code(code="c", code_verifier="v", nonce="expected-nonce")


@pytest.mark.asyncio
async def test_exchange_code_raises_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "google_oauth_client_id", "")
    provider = GoogleOIDCProvider()
    with pytest.raises(OIDCError):
        await provider.exchange_code(code="c", code_verifier="v", nonce="n")


# --- exchange_code: nbf/iat completeness hardening -----------------------------


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_rejects_future_nbf(oidc_settings, signing_key):
    respx.get(_DISCOVERY_URL).mock(return_value=_discovery_response())
    respx.get(_JWKS_URL).mock(return_value=_jwks_response(signing_key))
    now = int(time.time())
    # Well beyond the bounded clock-skew allowance.
    id_token = _make_id_token(signing_key, nbf=now + 3600)
    _mock_token_endpoint(id_token)

    provider = GoogleOIDCProvider()
    with pytest.raises(OIDCError):
        await provider.exchange_code(code="c", code_verifier="v", nonce="expected-nonce")


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_rejects_future_iat(oidc_settings, signing_key):
    respx.get(_DISCOVERY_URL).mock(return_value=_discovery_response())
    respx.get(_JWKS_URL).mock(return_value=_jwks_response(signing_key))
    now = int(time.time())
    id_token = _make_id_token(signing_key, iat=now + 3600)
    _mock_token_endpoint(id_token)

    provider = GoogleOIDCProvider()
    with pytest.raises(OIDCError):
        await provider.exchange_code(code="c", code_verifier="v", nonce="expected-nonce")


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_accepts_valid_nbf(oidc_settings, signing_key):
    """A valid (past/present) `nbf` must not be rejected — this is a
    completeness check, not a stricter gate on the normal happy path."""
    respx.get(_DISCOVERY_URL).mock(return_value=_discovery_response())
    respx.get(_JWKS_URL).mock(return_value=_jwks_response(signing_key))
    now = int(time.time())
    id_token = _make_id_token(signing_key, nbf=now)
    _mock_token_endpoint(id_token)

    provider = GoogleOIDCProvider()
    claims = await provider.exchange_code(code="c", code_verifier="v", nonce="expected-nonce")

    assert claims.sub == "google-sub-123"


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_accepts_absent_nbf(oidc_settings, signing_key):
    """`nbf` is an OPTIONAL claim — its absence (the default in
    `_make_id_token`, same as Google's real tokens) must not be rejected."""
    respx.get(_DISCOVERY_URL).mock(return_value=_discovery_response())
    respx.get(_JWKS_URL).mock(return_value=_jwks_response(signing_key))
    id_token = _make_id_token(signing_key)
    _mock_token_endpoint(id_token)

    provider = GoogleOIDCProvider()
    claims = await provider.exchange_code(code="c", code_verifier="v", nonce="expected-nonce")

    assert "nbf" not in claims.raw
    assert claims.sub == "google-sub-123"


# --- exchange_code: discovery scheme + malformed-JSON fail-closed --------------


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_rejects_non_https_token_endpoint(oidc_settings, signing_key):
    respx.get(_DISCOVERY_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "issuer": "https://accounts.google.com",
                "authorization_endpoint": "https://accounts.google.com/o/oauth2/v2/auth",
                "token_endpoint": "http://oauth2.example/token",
                "jwks_uri": _JWKS_URL,
            },
        )
    )

    provider = GoogleOIDCProvider()
    with pytest.raises(OIDCError):
        await provider.exchange_code(code="c", code_verifier="v", nonce="expected-nonce")


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_rejects_non_https_jwks_uri(oidc_settings, signing_key):
    respx.get(_DISCOVERY_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "issuer": "https://accounts.google.com",
                "authorization_endpoint": "https://accounts.google.com/o/oauth2/v2/auth",
                "token_endpoint": _TOKEN_URL,
                "jwks_uri": "http://oauth2.example/jwks",
            },
        )
    )
    id_token = _make_id_token(signing_key)
    _mock_token_endpoint(id_token)

    provider = GoogleOIDCProvider()
    with pytest.raises(OIDCError):
        await provider.exchange_code(code="c", code_verifier="v", nonce="expected-nonce")


@pytest.mark.asyncio
@respx.mock
async def test_exchange_code_rejects_non_json_token_response(oidc_settings, signing_key):
    respx.get(_DISCOVERY_URL).mock(return_value=_discovery_response())
    respx.get(_JWKS_URL).mock(return_value=_jwks_response(signing_key))
    respx.post(_TOKEN_URL).mock(
        return_value=httpx.Response(
            200, content=b"not json", headers={"content-type": "text/plain"}
        )
    )

    provider = GoogleOIDCProvider()
    with pytest.raises(OIDCError):
        await provider.exchange_code(code="c", code_verifier="v", nonce="expected-nonce")
