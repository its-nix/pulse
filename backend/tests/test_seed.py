import pytest
from sqlalchemy import func, select

from app.models.user import Role, User
from app.seed import seed


@pytest.mark.asyncio
async def test_seed_creates_all_roles(db):
    pairs = await seed(db)
    assert len(pairs) == 5
    assert all(uri.startswith("otpauth://totp/") for _, uri in pairs)

    count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    assert count == 5
    roles = {u.role for u in (await db.execute(select(User))).scalars()}
    assert roles == {Role.NATIONAL_MANAGER, Role.REGIONAL_MANAGER,
                     Role.TECHNICIAN, Role.EXECUTIVE}


@pytest.mark.asyncio
async def test_seed_is_idempotent(db):
    await seed(db)
    await seed(db)
    count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    assert count == 5


@pytest.mark.asyncio
async def test_seed_partial_state_returns_all_five(db):
    pairs = await seed(db)
    assert len(pairs) == 5
    # delete two users, reseed — must recreate them and still return all 5
    from sqlalchemy import delete
    await db.execute(delete(User).where(User.username.in_(["arik", "rami.tech"])))
    await db.commit()
    pairs = await seed(db)
    assert len(pairs) == 5
    count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    assert count == 5
