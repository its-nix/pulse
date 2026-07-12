from datetime import UTC, datetime, timedelta

import pyotp

from app.core.security import (
    hash_password,
    hash_token,
    new_session_token,
    new_totp_secret,
    totp_provisioning_uri,
    totp_step_for,
    verify_password,
    verify_totp,
)


def test_password_hash_roundtrip():
    h = hash_password("s3cret!")
    assert h != "s3cret!"
    assert h.startswith("$argon2id$")
    assert verify_password(h, "s3cret!") is True
    assert verify_password(h, "wrong") is False


def test_totp_roundtrip():
    secret = new_totp_secret()
    code = pyotp.TOTP(secret).now()
    assert verify_totp(secret, code) is True
    assert verify_totp(secret, "000000") is False or code == "000000"


def test_provisioning_uri():
    uri = totp_provisioning_uri("JBSWY3DPEHPK3PXP", "admin")
    assert uri.startswith("otpauth://totp/")
    assert "admin" in uri


def test_session_token():
    t1, t2 = new_session_token(), new_session_token()
    assert t1 != t2
    assert len(t1) >= 43
    assert hash_token(t1) != t1
    assert hash_token(t1) == hash_token(t1)


def test_verify_password_malformed_hash_returns_false():
    assert verify_password("not-an-argon2-hash", "whatever") is False
    assert verify_password("", "whatever") is False
    assert verify_password("$argon2id$truncated", "whatever") is False


def test_verify_totp_malformed_secret_returns_false():
    assert verify_totp("not base32 !!!", "123456") is False
    assert verify_totp("", "123456") is False


def test_totp_step_for_matches_current_step():
    secret = new_totp_secret()
    now = datetime.now(UTC)
    code = pyotp.TOTP(secret).at(now)
    step = totp_step_for(secret, code, now=now)
    assert step == pyotp.TOTP(secret).timecode(now)


def test_totp_step_for_honors_clock_skew_window():
    secret = new_totp_secret()
    now = datetime.now(UTC)
    totp = pyotp.TOTP(secret)
    base_step = totp.timecode(now)

    prev_code = totp.at(now - timedelta(seconds=totp.interval))
    next_code = totp.at(now + timedelta(seconds=totp.interval))
    assert totp_step_for(secret, prev_code, now=now) == base_step - 1
    assert totp_step_for(secret, next_code, now=now) == base_step + 1


def test_totp_step_for_rejects_out_of_window_code():
    secret = new_totp_secret()
    now = datetime.now(UTC)
    totp = pyotp.TOTP(secret)
    far_future_code = totp.at(now + timedelta(seconds=totp.interval * 5))
    assert totp_step_for(secret, far_future_code, now=now) is None


def test_totp_step_for_malformed_secret_returns_none():
    assert totp_step_for("not base32 !!!", "123456") is None
    assert totp_step_for("", "123456") is None
