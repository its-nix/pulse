import pytest
from sqlalchemy import func, select

from app.engine.seed_thresholds import DEFAULT_THRESHOLDS, seed_if_empty
from app.models.threshold import ThresholdConfig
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


# --- F3: startup threshold-seed safety net (Plan 5 final review) --------------


@pytest.mark.asyncio
async def test_seed_if_empty_seeds_defaults_when_table_empty(db):
    count = (await db.execute(select(func.count()).select_from(ThresholdConfig))).scalar_one()
    assert count == 0

    inserted = await seed_if_empty(db)
    assert inserted == len(DEFAULT_THRESHOLDS) == 13

    count = (await db.execute(select(func.count()).select_from(ThresholdConfig))).scalar_one()
    assert count == 13


@pytest.mark.asyncio
async def test_seed_if_empty_is_noop_when_any_row_exists(db):
    # a manager has already tuned the default vibration_rms threshold
    db.add(
        ThresholdConfig(
            parameter="vibration_rms", equipment_id=None,
            warning=5.5, critical=9.0, updated_by="lior",
        )
    )
    await db.commit()

    inserted = await seed_if_empty(db)
    assert inserted == 0

    count = (await db.execute(select(func.count()).select_from(ThresholdConfig))).scalar_one()
    assert count == 1
    stmt = select(ThresholdConfig).where(ThresholdConfig.parameter == "vibration_rms")
    row = (await db.execute(stmt)).scalar_one()
    assert row.warning == 5.5
    assert row.critical == 9.0
    assert row.updated_by == "lior"
