"""EmailVerificationCode / SignupSession model tests (Plan 12 Task 1)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.signup import (
    CODE_ALPHABET,
    MAX_CODE_ATTEMPTS,
    EmailVerificationCode,
    SignupSession,
    generate_code,
    hash_code,
)

_AMBIGUOUS = set("0O1IL")


def test_generate_code_length_and_alphabet():
    code = generate_code()
    assert len(code) == 8
    assert set(code) <= set(CODE_ALPHABET)


def test_generate_code_alphabet_has_no_ambiguous_chars():
    assert set(CODE_ALPHABET).isdisjoint(_AMBIGUOUS)


def test_generate_code_is_random():
    codes = {generate_code() for _ in range(50)}
    assert len(codes) == 50


def test_hash_code_is_stable():
    assert hash_code("ABCD1234") == hash_code("ABCD1234")


def test_hash_code_normalizes_case_and_whitespace():
    assert hash_code("abcd1234") == hash_code("ABCD1234")
    assert hash_code("  ABCD1234  ") == hash_code("ABCD1234")


def test_hash_code_different_codes_differ():
    assert hash_code("AAAAAAAA") != hash_code("BBBBBBBB")


def test_email_verification_code_fresh_is_active():
    now = datetime.now(UTC)
    code = EmailVerificationCode(
        email="a@x.com", code_hash=hash_code("ABCD1234"),
        expires_at=now + timedelta(minutes=10), attempts=0,
    )
    assert code.is_active(now) is True


def test_email_verification_code_consumed_is_not_active():
    now = datetime.now(UTC)
    code = EmailVerificationCode(
        email="a@x.com", code_hash=hash_code("ABCD1234"),
        expires_at=now + timedelta(minutes=10), consumed_at=now, attempts=0,
    )
    assert code.is_active(now) is False


def test_email_verification_code_expired_is_not_active():
    now = datetime.now(UTC)
    code = EmailVerificationCode(
        email="a@x.com", code_hash=hash_code("ABCD1234"),
        expires_at=now - timedelta(seconds=1), attempts=0,
    )
    assert code.is_active(now) is False


def test_email_verification_code_max_attempts_is_not_active():
    now = datetime.now(UTC)
    code = EmailVerificationCode(
        email="a@x.com", code_hash=hash_code("ABCD1234"),
        expires_at=now + timedelta(minutes=10), attempts=MAX_CODE_ATTEMPTS,
    )
    assert code.is_active(now) is False


def test_email_verification_code_attempts_under_max_is_active():
    now = datetime.now(UTC)
    code = EmailVerificationCode(
        email="a@x.com", code_hash=hash_code("ABCD1234"),
        expires_at=now + timedelta(minutes=10), attempts=MAX_CODE_ATTEMPTS - 1,
    )
    assert code.is_active(now) is True


def test_signup_session_fresh_is_active():
    now = datetime.now(UTC)
    session = SignupSession(
        token_hash="th1", email="a@x.com", pending_totp_secret="SECRET",
        expires_at=now + timedelta(minutes=15),
    )
    assert session.is_active(now) is True


def test_signup_session_consumed_is_not_active():
    now = datetime.now(UTC)
    session = SignupSession(
        token_hash="th1", email="a@x.com", pending_totp_secret="SECRET",
        expires_at=now + timedelta(minutes=15), consumed_at=now,
    )
    assert session.is_active(now) is False


def test_signup_session_expired_is_not_active():
    now = datetime.now(UTC)
    session = SignupSession(
        token_hash="th1", email="a@x.com", pending_totp_secret="SECRET",
        expires_at=now - timedelta(seconds=1),
    )
    assert session.is_active(now) is False


@pytest.mark.asyncio
async def test_email_verification_code_roundtrip(db):
    now = datetime.now(UTC)
    db.add(EmailVerificationCode(
        email="a@x.com", code_hash=hash_code("ABCD1234"),
        expires_at=now + timedelta(minutes=10),
    ))
    await db.commit()

    got = (await db.execute(
        select(EmailVerificationCode).where(EmailVerificationCode.email == "a@x.com")
    )).scalar_one()
    assert got.code_hash == hash_code("ABCD1234")
    assert got.attempts == 0
    assert got.consumed_at is None
    assert got.created_at is not None


@pytest.mark.asyncio
async def test_signup_session_roundtrip(db):
    now = datetime.now(UTC)
    db.add(SignupSession(
        token_hash="unique-token-hash-1", email="a@x.com",
        pending_totp_secret="JBSWY3DPEHPK3PXP", expires_at=now + timedelta(minutes=15),
    ))
    await db.commit()

    got = (await db.execute(
        select(SignupSession).where(SignupSession.email == "a@x.com")
    )).scalar_one()
    assert got.token_hash == "unique-token-hash-1"
    assert got.pending_totp_secret == "JBSWY3DPEHPK3PXP"
    assert got.consumed_at is None
    assert got.created_at is not None


@pytest.mark.asyncio
async def test_signup_session_unique_token_hash_enforced(db):
    now = datetime.now(UTC)
    db.add(SignupSession(
        token_hash="dup-token-hash", email="a@x.com", pending_totp_secret="SECRET1",
        expires_at=now + timedelta(minutes=15),
    ))
    await db.commit()

    db.add(SignupSession(
        token_hash="dup-token-hash", email="b@x.com", pending_totp_secret="SECRET2",
        expires_at=now + timedelta(minutes=15),
    ))
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()
