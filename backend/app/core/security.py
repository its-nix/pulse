"""Password hashing (argon2id), TOTP 2FA, and session token primitives."""

import hashlib
import secrets
from datetime import UTC, datetime

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()  # argon2id defaults (RFC 9106 low-memory profile)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def new_totp_secret() -> str:
    return pyotp.random_base32()


def verify_totp(secret: str, code: str) -> bool:
    try:
        return pyotp.TOTP(secret).verify(code, valid_window=1)
    except Exception:
        return False


def totp_step_for(secret: str, code: str, *, now: datetime | None = None) -> int | None:
    """Match `code` against `secret`'s ±1-step window (clock-skew tolerance,
    same window as `verify_totp`) and return the matched *step* — the TOTP
    timecode (`Unix time // interval`) the code was generated for — or
    `None` if no step in the window produces `code`.

    This does NOT itself enforce replay prevention: it just identifies which
    step, if any, matched. `app.services.auth.login` (Plan 9 Task 2c) is the
    one place that combines this with a per-user last-consumed-step guard to
    reject a code whose step has already been used, even though the code
    itself is still cryptographically valid within the window.
    """
    if now is None:
        now = datetime.now(UTC)
    totp = pyotp.TOTP(secret)
    try:
        base_step = totp.timecode(now)
    except Exception:
        return None
    for offset in (0, -1, 1):
        step = base_step + offset
        try:
            candidate = totp.generate_otp(step)
        except Exception:
            continue
        if pyotp.utils.strings_equal(str(code), candidate):
            return step
    return None


def totp_provisioning_uri(secret: str, username: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=username, issuer_name="PdM")


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
