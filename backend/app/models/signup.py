"""Email-verification codes + signup sessions (Plan 12 Task 1, spec:
self-service allowlisted registration).

Two tables carry the two-phase self-service flow (Global Constraints):
allowlist membership is *authorization*, the emailed code is *ownership
proof* of the email address, and only after both plus a confirmed working
TOTP code does Task 3 ever create a `User`.

`EmailVerificationCode` mirrors `app.models.oauth_state.OAuthState`'s
single-use/TTL discipline but needs more state than that table (a code is
re-enterable up to `MAX_CODE_ATTEMPTS` times, not consumed on first read),
so it is a full row with `attempts`/`consumed_at` rather than a delete-on-
use primary-keyed row. The code itself is NEVER stored in plaintext —
`hash_code` sha256-hashes it (case/space-normalized so `"abc123XY"` and
`" ABC123xy "` hash identically, tolerating a user's copy-paste/typing
variance) exactly like `app.core.security.hash_token` hashes session
tokens.

`SignupSession` is the bridge between a successful `/verify` and the final
`/complete` (Task 2/3): it carries the `pending_totp_secret` generated at
verify time so `/complete` can validate the user's confirmation TOTP code
against it before ever creating the account. `token_hash` mirrors
`app.models.user.AuthSession.token_hash` exactly — the raw token is
returned to the client once (at `/verify`) and only its sha256 is ever
persisted.

`CODE_ALPHABET` deliberately excludes `0/O/1/I/L` (visually ambiguous in
many fonts) since the code is read off an email and typed back by hand.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime
from typing import Final

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

CODE_TTL_MINUTES: Final[int] = 10
MAX_CODE_ATTEMPTS: Final[int] = 5
SIGNUP_SESSION_TTL_MINUTES: Final[int] = 15
# A verified reset flow's `reset_token` is short-lived — long enough to type
# a new password, no longer (mirrors `SIGNUP_SESSION_TTL_MINUTES`).
PASSWORD_RESET_SESSION_TTL_MINUTES: Final[int] = 15

# `EmailVerificationCode.purpose` values. The SAME table serves both the
# self-service signup flow and the password-reset flow, but a code minted for
# one MUST be invisible to the other — every query in either flow filters on
# its own purpose, so a `signup` code can never be redeemed to reset a
# password and a `reset` code can never complete a signup. New rows default to
# `PURPOSE_SIGNUP` (column server_default), so the pre-existing signup path is
# unchanged by the addition of the column.
PURPOSE_SIGNUP: Final[str] = "signup"
PURPOSE_RESET: Final[str] = "reset"
# Cap on wrong `totp_code` guesses at `/complete` (spec invariant #4). Without
# this a stolen/leaked `signup_token` could brute-force the confirmation TOTP
# for the full 15-min session TTL; `/complete` increments `totp_attempts` on
# each wrong code and consumes the session once this cap is hit (mirrors
# `MAX_CODE_ATTEMPTS`'s role for `/verify`).
MAX_SIGNUP_TOTP_ATTEMPTS: Final[int] = 5
CODE_ALPHABET: Final[str] = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CODE_LENGTH: Final[int] = 8


def generate_code() -> str:
    """An 8-char high-entropy code drawn from `CODE_ALPHABET` via
    `secrets.choice` (cryptographically strong, one char at a time —
    matches `app.core.security.new_session_token`'s use of the `secrets`
    module rather than `random`)."""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(_CODE_LENGTH))


def hash_code(code: str) -> str:
    """sha256 hex digest of the case/space-normalized code — the ONLY form
    ever persisted (mirrors `app.core.security.hash_token`). Normalizing
    before hashing means a user's code entry is compared tolerant of
    stray whitespace or lowercase typing without weakening the code's
    entropy (the alphabet itself is already uppercase-only)."""
    normalized = code.strip().upper()
    return hashlib.sha256(normalized.encode()).hexdigest()


class EmailVerificationCode(Base):
    __tablename__ = "email_verification_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(256), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    # Which flow this code belongs to (`PURPOSE_SIGNUP` | `PURPOSE_RESET`).
    # server_default keeps every pre-existing row (and every signup INSERT
    # that omits it) a `'signup'` code; the reset flow sets `'reset'`
    # explicitly. Both flows filter on it so the two can never cross.
    purpose: Mapped[str] = mapped_column(
        String(16), default=PURPOSE_SIGNUP, server_default=PURPOSE_SIGNUP
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    def is_active(self, now: datetime) -> bool:
        """Verifiable right now: not yet consumed, not expired, and still
        under the attempt cap. Task 2's `/verify` is expected to increment
        `attempts` BEFORE checking this (so a brute-force run is bounded
        even on the attempt that trips the cap)."""
        return (
            self.consumed_at is None
            and now < self.expires_at
            and self.attempts < MAX_CODE_ATTEMPTS
        )


class SignupSession(Base):
    __tablename__ = "signup_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(256), index=True)
    pending_totp_secret: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Wrong-`totp_code` guesses at `/complete`, bounded by
    # `MAX_SIGNUP_TOTP_ATTEMPTS` (spec invariant #4). A correct code never
    # touches this counter; `/complete` increments+persists it under the
    # session's `SELECT ... FOR UPDATE` lock and consumes the session on cap.
    totp_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    def is_active(self, now: datetime) -> bool:
        return self.consumed_at is None and now < self.expires_at


class PasswordResetSession(Base):
    """The bridge between a successful password-reset `/verify` and the final
    `/complete`, mirroring `SignupSession`. Unlike `SignupSession` it binds to
    a `user_id` resolved AT VERIFY TIME (the email->user mapping is done once,
    under the code's row lock), so `/complete` sets the new password on exactly
    that user without re-resolving the email — a re-map after verify (e.g. the
    account being linked to Google meanwhile) can't redirect the reset.

    `token_hash` mirrors `SignupSession.token_hash` / `AuthSession.token_hash`
    exactly: the raw `reset_token` is returned to the client once (at `/verify`)
    and only its sha256 is ever persisted.
    """

    __tablename__ = "password_reset_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    def is_active(self, now: datetime) -> bool:
        return self.consumed_at is None and now < self.expires_at
