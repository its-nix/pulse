"""OIDC auth-provider seam (Plan 11 Task 2, spec Track B).

Mirrors `app.llm.provider`'s shape exactly: a `Protocol` interface a
consumer (Task 3's `app/api/oauth.py`) depends on, plus a config-gated
concrete implementation (`app.auth.google.GoogleOIDCProvider`) and a
disabled sentinel for when no client id is configured — same
optional-feature pattern as `OpenCodeProvider`/`TemplateNarrator`,
VAPID, and OpenCode elsewhere in this codebase.

Security invariant (non-negotiable, Plan 11 Global Constraints): a
consumer of `OIDCProvider.exchange_code` must NEVER treat "no exception
raised" as anything less than a fully validated identity — ID-token
signature verified against the provider's JWKS, `iss`/`aud`/`exp`
checked, `nonce` matched to the value generated for this login attempt,
and `email_verified` required true. There is no code path that returns
an `IDClaims` without every one of those checks having passed; any
failure — including a transport-level failure reaching the provider —
raises `OIDCError` instead. See `app.auth.google.GoogleOIDCProvider
.exchange_code` for the exact implementation of this checklist.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class OIDCError(Exception):
    """Raised by `OIDCProvider.exchange_code` on ANY validation failure.

    Covers every failure mode alike — bad ID-token signature, wrong
    issuer/audience, expired token, nonce mismatch, `email_verified` not
    true, and transport-level failures talking to the provider (HTTP
    error, malformed discovery/JWKS/token response). Callers must treat
    this as "reject the login attempt", never inspect it for a partial
    trust decision.
    """


@dataclass(frozen=True)
class IDClaims:
    """Validated identity claims from a signed OIDC ID token.

    Only ever constructed by a provider's `exchange_code` AFTER signature,
    `iss`/`aud`/`exp`, and `nonce` checks have passed and `email_verified`
    has been confirmed true — see `OIDCProvider.exchange_code`'s contract.
    `raw` carries the full decoded claim set verbatim (e.g. `name`,
    `picture`) for any future consumer need without widening this
    dataclass's required fields.
    """

    sub: str
    email: str
    email_verified: bool
    raw: dict[str, Any] = field(default_factory=dict)


class OIDCProvider(Protocol):
    """Auth-provider seam. Task 3 depends on this Protocol only, never on
    a concrete provider class directly — same seam discipline as
    `app.llm.provider.LLMProvider`.
    """

    def enabled(self) -> bool:
        """True when the provider is configured (non-empty client id), else False.

        A disabled provider's `authorization_url`/`exchange_code` must
        never be reached in practice — Task 3 checks this first and
        hides/404s the OAuth endpoints when it's False (same
        config-gated pattern as VAPID/OpenCode) — but both still raise
        `OIDCError` defensively if called anyway.
        """
        ...

    def authorization_url(self, *, state: str, nonce: str, code_challenge: str) -> str:
        """Build the redirect URL to start one login attempt.

        `state` (CSRF) and `nonce` (replay), and the PKCE S256
        `code_challenge` for a `code_verifier` the caller holds
        server-side, are all generated per-attempt by the caller (Task
        3) and must be included verbatim in the returned URL. Callers
        pass the matching `nonce`/`code_verifier` back into
        `exchange_code` once the provider redirects back with a `code`.
        """
        ...

    async def exchange_code(self, *, code: str, code_verifier: str, nonce: str) -> IDClaims:
        """Exchange an authorization code for VALIDATED identity claims.

        Raises `OIDCError` on ANY failure (transport, signature, claim
        validation) — never returns claims that haven't passed every
        check in this seam's security contract (see module docstring).
        """
        ...
