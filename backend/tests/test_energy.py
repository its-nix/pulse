"""Energy model tests (Plan 8 Task 3, PRD §8): `app.energy.model`'s pure
kWh/baseline math and the off-hours-waste DB-backed helpers."""

from datetime import UTC, date, datetime, time, timedelta

import pytest
from sqlalchemy import select

from app.energy import model
from app.engine.rules import _is_off_hours
from app.models.fleet import Equipment, MonitoringPoint
from app.models.reading import Reading
from app.simulator.backfill import _refresh_caggs
from app.simulator.build import persist_fleet
from app.simulator.catalog import PARAMS
from app.simulator.signal import _daily_shape, _weekend_factor

# --- consumption_kwh (pure) --------------------------------------------------


def test_consumption_kwh_sums_hourly_avg_kw():
    """Each `readings_hourly` bucket is 1h wide, so Σ(avg_kw x 1h) == Σ avg_kw."""
    assert model.consumption_kwh([10.0, 12.5, 0.0]) == 22.5


def test_consumption_kwh_empty_is_zero():
    assert model.consumption_kwh([]) == 0.0


# --- baseline_kwh / baseline_kwh_bulk (pure) --------------------------------


def _manual_baseline(nominal_e: float, nominal_l: float, start: datetime, end: datetime) -> float:
    e_spec, l_spec = PARAMS["energy_kw"], PARAMS["lighting_kw"]
    total = 0.0
    ts = start
    while ts < end:
        total += (
            nominal_e
            + e_spec.daily_amp * _daily_shape(ts)
            + e_spec.weekly_amp * _weekend_factor(ts)
        )
        total += (
            nominal_l
            + l_spec.daily_amp * _daily_shape(ts)
            + l_spec.weekly_amp * _weekend_factor(ts)
        )
        ts += timedelta(hours=1)
    return total


def test_baseline_kwh_matches_manual_hourly_integration():
    start = datetime(2026, 6, 15, 0, 0, tzinfo=UTC)  # a Monday
    end = start + timedelta(hours=30)
    expected = _manual_baseline(40.0, 8.0, start, end)
    assert model.baseline_kwh(40.0, 8.0, start, end) == pytest.approx(expected)


def test_baseline_kwh_business_hours_exceeds_off_hours():
    """`energy_kw`/`lighting_kw` both carry a positive `daily_amp` (business-
    hours bump), so a business-hours window's baseline per-hour average
    should exceed an off-hours window's."""
    business_start = datetime(2026, 6, 15, 10, 0, tzinfo=UTC)  # ~noon Israel
    business_end = business_start + timedelta(hours=1)
    off_start = datetime(2026, 6, 15, 1, 0, tzinfo=UTC)  # ~03:00 Israel
    off_end = off_start + timedelta(hours=1)
    business = model.baseline_kwh(40.0, 8.0, business_start, business_end)
    off = model.baseline_kwh(40.0, 8.0, off_start, off_end)
    assert business > off


def test_baseline_kwh_bulk_matches_single_branch_baseline_kwh():
    nominals = {1: (40.0, 8.0), 2: (36.0, 7.5), 3: (46.0, 9.2)}
    start = datetime(2026, 6, 15, tzinfo=UTC)
    end = start + timedelta(hours=48)
    bulk = model.baseline_kwh_bulk(nominals, start, end)
    for branch_id, (nominal_e, nominal_l) in nominals.items():
        expected = model.baseline_kwh(nominal_e, nominal_l, start, end)
        assert bulk[branch_id] == pytest.approx(expected)


def test_baseline_kwh_bulk_off_hours_only_matches_single_branch():
    nominals = {1: (40.0, 8.0)}
    start = datetime(2026, 6, 15, tzinfo=UTC)
    end = start + timedelta(hours=48)
    bulk = model.baseline_kwh_bulk(nominals, start, end, off_hours_only=True)
    single = model.baseline_kwh(40.0, 8.0, start, end, off_hours_only=True)
    assert bulk[1] == pytest.approx(single)
    # off-hours-only baseline over 48h must be strictly less than the
    # unrestricted baseline (off-hours is a strict subset of hours).
    assert single < model.baseline_kwh(40.0, 8.0, start, end)


def test_is_waste_from_excess_respects_waste_margin_pct():
    baseline = 100.0
    just_under = baseline * (model.WASTE_MARGIN_PCT / 100)
    assert model.is_waste_from_excess(just_under, baseline) is False
    assert model.is_waste_from_excess(just_under + 0.01, baseline) is True


# --- documented constants ----------------------------------------------------


def test_documented_constants_present():
    assert model.ENERGY_TARIFF_ILS_PER_KWH == 0.55
    assert model.WASTE_MARGIN_PCT == 20.0
    assert model.OUTLIER_STD_MULTIPLIER == 1.5


# --- off_hours_excess / is_waste (DB-backed) --------------------------------


async def _first_two_branch_ids(db) -> tuple[int, int]:
    from app.models.fleet import Branch

    rows = (await db.execute(select(Branch.id).order_by(Branch.id).limit(2))).scalars().all()
    return rows[0], rows[1]


async def _energy_point_ids(db, branch_id: int) -> dict[str, tuple[int, float]]:
    rows = (
        await db.execute(
            select(MonitoringPoint.id, MonitoringPoint.parameter, MonitoringPoint.nominal)
            .select_from(MonitoringPoint)
            .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
            .where(
                Equipment.branch_id == branch_id,
                MonitoringPoint.parameter.in_(["energy_kw", "lighting_kw"]),
            )
        )
    ).all()
    return {r.parameter: (r.id, r.nominal) for r in rows}


async def _seed_off_hours_readings(db, branch_id: int, day: date, *, elevated: bool) -> None:
    """Insert one Reading per energy point at every off-hours bucket of
    `day`. `elevated=True` mimics an `hvac_waste`-style branch (well above
    nominal); `elevated=False` mimics a healthy branch (at nominal, so
    actual tracks its own deterministic baseline closely)."""
    points = await _energy_point_ids(db, branch_id)
    window_start, window_end = model.day_bounds_utc(day)
    ts = window_start
    while ts < window_end:
        if _is_off_hours(ts.astimezone(model.IL_TZ).time()):
            for _parameter, (point_id, nominal) in points.items():
                value = nominal * 4 if elevated else nominal
                db.add(Reading(ts=ts, point_id=point_id, value=value, quality=0))
        ts += timedelta(hours=1)
    await db.commit()
    await _refresh_caggs(db)


@pytest.mark.asyncio
async def test_off_hours_excess_flags_elevated_branch(db):
    await persist_fleet(db, seed=1)
    heavy_id, _normal_id = await _first_two_branch_ids(db)
    day = date(2026, 6, 15)

    await _seed_off_hours_readings(db, heavy_id, day, elevated=True)

    excess = await model.off_hours_excess(db, heavy_id, day)
    assert excess > 0

    now = datetime.combine(day + timedelta(days=1), time(12, 0), tzinfo=model.IL_TZ)
    assert await model.is_waste(db, heavy_id, now=now) is True


@pytest.mark.asyncio
async def test_off_hours_excess_does_not_flag_normal_branch(db):
    await persist_fleet(db, seed=1)
    _heavy_id, normal_id = await _first_two_branch_ids(db)
    day = date(2026, 6, 15)

    await _seed_off_hours_readings(db, normal_id, day, elevated=False)

    excess = await model.off_hours_excess(db, normal_id, day)
    # At-nominal actual readings track the deterministic off-hours baseline
    # closely (business-hours bump is ~0 off-hours) -- excess stays well
    # under the waste margin.
    baseline = model.baseline_kwh(
        *(await model.branch_nominals_bulk(db, [normal_id]))[normal_id],
        *model.day_bounds_utc(day),
        off_hours_only=True,
    )
    assert excess <= baseline * (model.WASTE_MARGIN_PCT / 100)

    now = datetime.combine(day + timedelta(days=1), time(12, 0), tzinfo=model.IL_TZ)
    assert await model.is_waste(db, normal_id, now=now) is False


@pytest.mark.asyncio
async def test_off_hours_excess_zero_when_no_readings(db):
    await persist_fleet(db, seed=1)
    branch_id, _ = await _first_two_branch_ids(db)
    day = date(2026, 6, 15)

    excess = await model.off_hours_excess(db, branch_id, day)
    assert excess == 0.0

    now = datetime.combine(day + timedelta(days=1), time(12, 0), tzinfo=model.IL_TZ)
    assert await model.is_waste(db, branch_id, now=now) is False


@pytest.mark.asyncio
async def test_waste_branch_ids_bulk_matches_per_branch_is_waste(db):
    await persist_fleet(db, seed=1)
    heavy_id, normal_id = await _first_two_branch_ids(db)
    day = date(2026, 6, 15)
    await _seed_off_hours_readings(db, heavy_id, day, elevated=True)
    await _seed_off_hours_readings(db, normal_id, day, elevated=False)

    now = datetime.combine(day + timedelta(days=1), time(12, 0), tzinfo=model.IL_TZ)
    flagged = await model.waste_branch_ids(db, [heavy_id, normal_id], now=now)
    assert flagged == {heavy_id}
