"""ApprovedEmail model roundtrip + case-insensitive lookup (Plan 11 Task 1)."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.security import hash_password, new_totp_secret
from app.models.approved_email import ApprovedEmail, find_active, normalize_email
from app.models.fleet import Region
from app.models.user import Role, User


async def make_admin(db) -> User:
    user = User(
        username="arik",
        password_hash=hash_password("x"),
        totp_secret=new_totp_secret(),
        role=Role.NATIONAL_MANAGER,
        display_name="אריק",
    )
    db.add(user)
    await db.flush()
    return user


@pytest.mark.asyncio
async def test_approved_email_roundtrip(db):
    admin = await make_admin(db)
    entry = ApprovedEmail(
        email="a@x.com",
        role=Role.REGIONAL_MANAGER,
        region=Region.NORTH.value,
        added_by=admin.id,
    )
    db.add(entry)
    await db.commit()

    stmt = select(ApprovedEmail).where(ApprovedEmail.email == "a@x.com")
    got = (await db.execute(stmt)).scalar_one()
    assert got.role == Role.REGIONAL_MANAGER
    assert got.region == Region.NORTH.value
    assert got.added_by == admin.id
    assert got.added_at is not None
    assert got.revoked_at is None
    assert got.active is True


@pytest.mark.asyncio
async def test_approved_email_national_entry_has_no_region(db):
    admin = await make_admin(db)
    entry = ApprovedEmail(
        email="b@x.com", role=Role.NATIONAL_MANAGER, region=None, added_by=admin.id
    )
    db.add(entry)
    await db.commit()

    stmt = select(ApprovedEmail).where(ApprovedEmail.email == "b@x.com")
    got = (await db.execute(stmt)).scalar_one()
    assert got.region is None


@pytest.mark.asyncio
async def test_approved_email_revoked_is_not_active(db):
    admin = await make_admin(db)
    entry = ApprovedEmail(
        email="c@x.com", role=Role.TECHNICIAN, region=Region.CENTER.value, added_by=admin.id,
        revoked_at=datetime.now(UTC),
    )
    db.add(entry)
    await db.commit()

    stmt = select(ApprovedEmail).where(ApprovedEmail.email == "c@x.com")
    got = (await db.execute(stmt)).scalar_one()
    assert got.active is False


@pytest.mark.asyncio
async def test_approved_email_unique_violation(db):
    admin = await make_admin(db)
    db.add(ApprovedEmail(email="dup@x.com", role=Role.TECHNICIAN, region=Region.CENTER.value,
                          added_by=admin.id))
    await db.commit()

    db.add(ApprovedEmail(email="dup@x.com", role=Role.TECHNICIAN, region=Region.CENTER.value,
                          added_by=admin.id))
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()


@pytest.mark.asyncio
async def test_normalize_email_lowercases_and_strips():
    assert normalize_email("  A@X.com ") == "a@x.com"


@pytest.mark.asyncio
async def test_case_insensitive_lookup_via_find_active(db):
    admin = await make_admin(db)
    db.add(ApprovedEmail(
        email=normalize_email("A@x.com"), role=Role.TECHNICIAN, region=Region.SOUTH.value,
        added_by=admin.id,
    ))
    await db.commit()

    got = await find_active(db, "a@x.com")
    assert got is not None
    assert got.email == "a@x.com"

    got_upper = await find_active(db, "A@X.COM")
    assert got_upper is not None
    assert got_upper.email == "a@x.com"


@pytest.mark.asyncio
async def test_find_active_excludes_revoked(db):
    admin = await make_admin(db)
    db.add(ApprovedEmail(
        email="revoked@x.com", role=Role.TECHNICIAN, region=Region.SOUTH.value,
        added_by=admin.id, revoked_at=datetime.now(UTC),
    ))
    await db.commit()

    assert await find_active(db, "revoked@x.com") is None


@pytest.mark.asyncio
async def test_find_active_returns_none_when_missing(db):
    assert await find_active(db, "nobody@x.com") is None


@pytest.mark.asyncio
async def test_approved_email_added_by_nullable_for_seeded_entries(db):
    # Seed-provisioned entries (OAUTH_SEED_EMAILS) have no acting admin.
    entry = ApprovedEmail(email="seed@x.com", role=Role.EXECUTIVE, region=None, added_by=None)
    db.add(entry)
    await db.commit()

    stmt = select(ApprovedEmail).where(ApprovedEmail.email == "seed@x.com")
    got = (await db.execute(stmt)).scalar_one()
    assert got.added_by is None
