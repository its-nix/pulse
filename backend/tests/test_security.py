import pyotp

from app.core.security import (
    hash_password,
    hash_token,
    new_session_token,
    new_totp_secret,
    totp_provisioning_uri,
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
