"""Energy API tests (Plan 8 Task 3, PRD §8): `/api/energy/overview`,
`/api/branches/{id}/energy`, `/api/energy/comparison`."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select, text

from app.energy import model
from app.energy.model import IL_TZ, day_bounds_utc
from app.models.fleet import Branch, Equipment, MonitoringPoint
from app.models.reading import Reading
from app.models.user import Role
from app.simulator.backfill import _refresh_caggs
from app.simulator.build import persist_fleet
from tests.helpers import login_as


def _floor_hour(ts: datetime) -> datetime:
    return ts.replace(minute=0, second=0, microsecond=0)


async def _branch_row(db, *, region: str | None = None, offset: int = 0) -> Branch:
    stmt = select(Branch).order_by(Branch.id)
    if region is not None:
        stmt = stmt.where(Branch.region == region)
    rows = (await db.execute(stmt)).scalars().all()
    return rows[offset]


async def _energy_point_ids(db, branch_id: int) -> dict[str, int]:
    rows = (
        await db.execute(
            select(MonitoringPoint.id, MonitoringPoint.parameter)
            .select_from(MonitoringPoint)
            .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
            .where(
                Equipment.branch_id == branch_id,
                MonitoringPoint.parameter.in_(["energy_kw", "lighting_kw"]),
            )
        )
    ).all()
    return {parameter: point_id for point_id, parameter in rows}


async def _seed_constant_day(
    db,
    branch_id: int,
    window_start: datetime,
    window_end: datetime,
    *,
    energy_kw: float,
    lighting_kw: float,
) -> None:
    points = await _energy_point_ids(db, branch_id)
    ts = window_start
    while ts < window_end:
        db.add(Reading(ts=ts, point_id=points["energy_kw"], value=energy_kw, quality=0))
        db.add(Reading(ts=ts, point_id=points["lighting_kw"], value=lighting_kw, quality=0))
        ts += timedelta(hours=1)
    await db.commit()


async def _energy_point_nominals(db, branch_id: int) -> dict[str, tuple[int, float]]:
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


async def _seed_near_margin_off_hours(db, branch_id: int, day: date, *, factor: float) -> None:
    """Off-hours readings totalling `off_hours_baseline * factor` for this
    branch's own deterministic off-hours baseline (NOT a flat nominal
    multiple -- the weekly/daily shape terms shift the true baseline well
    away from nominal on weekends, so scaling relative to the real baseline
    is the only weekday-independent way to land reliably inside/outside
    `WASTE_MARGIN_PCT`). `factor=1.1` -> 10% excess, comfortably under the
    20% margin: a small, nonzero, non-waste off-hours excess, the same
    shape as the per-bucket noise the I1 bug's "noise floor" comes from."""
    points = await _energy_point_nominals(db, branch_id)
    nominals = await model.branch_nominals_bulk(db, [branch_id])
    nominal_e, nominal_l = nominals[branch_id]
    window_start, window_end = day_bounds_utc(day)
    baseline_total = model.baseline_kwh(
        nominal_e, nominal_l, window_start, window_end, off_hours_only=True
    )
    off_hours_ts = model._hourly_ts_range(window_start, window_end, off_hours_only=True)
    if not off_hours_ts:
        return
    per_hour_target = (baseline_total / len(off_hours_ts)) * factor
    total_nominal = nominal_e + nominal_l
    energy_share = nominal_e / total_nominal if total_nominal else 0.5
    for ts in off_hours_ts:
        db.add(
            Reading(
                ts=ts, point_id=points["energy_kw"][0],
                value=per_hour_target * energy_share, quality=0,
            )
        )
        db.add(
            Reading(
                ts=ts, point_id=points["lighting_kw"][0],
                value=per_hour_target * (1 - energy_share), quality=0,
            )
        )
    await db.commit()
    await _refresh_caggs(db)


# --- overview -----------------------------------------------------------


@pytest.mark.asyncio
async def test_overview_anonymous_401(client):
    assert (await client.get("/api/energy/overview")).status_code == 401


@pytest.mark.asyncio
async def test_overview_empty_readings_returns_zeros_not_500(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.NATIONAL_MANAGER)

    resp = await client.get("/api/energy/overview")
    assert resp.status_code == 200
    body = resp.json()
    assert body["today_kwh"] == 0.0
    assert body["vs_yesterday_pct"] == 0.0
    assert body["waste_branch_count"] == 0
    assert body["waste_branches"] == []
    assert body["ytd_savings_ils"] >= 0
    assert body["correction_potential_ils_year"] >= 0


@pytest.mark.asyncio
async def test_overview_vs_yesterday_pct_ratio(client, db):
    """Seed the SAME constant kw at every hour of "today" and "yesterday"
    for one branch (elapsed-hour-count-independent: both windows always
    cover the same number of hours, so their ratio is timing-safe even
    though the exact elapsed-hour count depends on wall-clock `now`)."""
    await persist_fleet(db, seed=1)
    branch = await _branch_row(db)

    now = datetime.now(UTC)
    now_il = now.astimezone(IL_TZ)
    today_start_utc = datetime.combine(
        now_il.date(), datetime.min.time(), tzinfo=IL_TZ
    ).astimezone(UTC)
    today_end_utc = _floor_hour(now)
    if today_end_utc <= today_start_utc:
        pytest.skip("edge case: no fully-elapsed hour yet in the Israel calendar day")

    yesterday_start_utc = today_start_utc - timedelta(days=1)

    # today: 20kw energy + 10kw lighting = 30kw/h; yesterday: half that.
    await _seed_constant_day(
        db,
        branch.id,
        today_start_utc,
        today_start_utc + timedelta(hours=24),
        energy_kw=20.0,
        lighting_kw=10.0,
    )
    await _seed_constant_day(
        db,
        branch.id,
        yesterday_start_utc,
        yesterday_start_utc + timedelta(hours=24),
        energy_kw=10.0,
        lighting_kw=5.0,
    )
    await _refresh_caggs(db)

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get("/api/energy/overview")
    assert resp.status_code == 200
    body = resp.json()
    assert body["today_kwh"] > 0
    assert body["vs_yesterday_pct"] == pytest.approx(100.0, abs=0.5)


@pytest.mark.asyncio
async def test_overview_ytd_savings_clamped_to_readings_window(client, db):
    """YTD savings must NOT credit a full deterministic baseline against
    months of missing readings. When actual data only exists for a short
    recent window (the backfill/retention horizon) and every branch reads
    ABOVE its baseline there, savings is 0 — not an eight-figure artifact of
    the empty Jan-1..window period. This is the fix for the "there's a zero /
    a nonsense number in energy" report: baseline and actual are compared over
    the SAME window (from the first real bucket), not mismatched ones."""
    await persist_fleet(db, seed=1)
    branch_ids = (await db.execute(select(Branch.id).order_by(Branch.id))).scalars().all()

    # Seed a high, above-baseline draw at every hour of the last 3 days for
    # EVERY branch (DB-side, fast), so the earliest bucket is only 3 days back.
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(days=3)
    await db.execute(
        text(
            f"""
            INSERT INTO readings (ts, point_id, value, quality)
            SELECT gs, mp.id, 100000, 0
            FROM monitoring_points mp
            JOIN equipment eq ON eq.id = mp.equipment_id
            CROSS JOIN generate_series(
                TIMESTAMPTZ '{start.isoformat()}',
                TIMESTAMPTZ '{now.isoformat()}',
                interval '1 hour') gs
            WHERE mp.parameter IN ('energy_kw','lighting_kw')
            ON CONFLICT DO NOTHING
            """
        )
    )
    await db.commit()
    await _refresh_caggs(db)

    await login_as(client, db, Role.NATIONAL_MANAGER)
    body = (await client.get("/api/energy/overview")).json()
    assert len(branch_ids) == 200
    # Every branch overspent within the only window that has data -> zero
    # savings. Before the window-clamp fix, the ~empty Jan-1..-3d span would
    # have been credited its full baseline, producing a large bogus figure.
    assert body["ytd_savings_ils"] == 0
    assert body["pct_vs_baseline"] == 0.0


@pytest.mark.asyncio
async def test_overview_regional_scope_excludes_other_regions(client, db):
    await persist_fleet(db, seed=1)
    branch = await _branch_row(db, region="מרכז")

    now = datetime.now(UTC)
    now_il = now.astimezone(IL_TZ)
    today_start_utc = datetime.combine(
        now_il.date(), datetime.min.time(), tzinfo=IL_TZ
    ).astimezone(UTC)
    today_end_utc = _floor_hour(now)
    if today_end_utc <= today_start_utc:
        pytest.skip("edge case: no fully-elapsed hour yet in the Israel calendar day")

    await _seed_constant_day(
        db,
        branch.id,
        today_start_utc,
        today_start_utc + timedelta(hours=24),
        energy_kw=50.0,
        lighting_kw=10.0,
    )
    await _refresh_caggs(db)

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    national_body = (await client.get("/api/energy/overview")).json()
    assert national_body["today_kwh"] > 0

    await login_as(
        client, db, Role.REGIONAL_MANAGER, region="שפלה ודרום", username="regional"
    )
    regional_body = (await client.get("/api/energy/overview")).json()
    assert regional_body["today_kwh"] == 0.0


@pytest.mark.asyncio
async def test_overview_zero_waste_branches_gives_zero_correction_potential(client, db):
    """I1 fix: `correction_potential_ils_year` must restrict its ₪ sum to
    WASTE-FLAGGED branches only, the same `is_waste_from_excess` predicate
    `waste_branch_count` uses. Several branches read slightly (10%) above
    their own off-hours baseline -- a nonzero `off_hours_excess` -- but
    comfortably under the 20% `WASTE_MARGIN_PCT`, so none are flagged waste.
    Before the fix, this noise-floor-style excess summed across the whole
    fleet showed a nonzero ₪ figure beside "0 waste branches" -- an
    on-screen self-contradiction; after the fix it must read exactly ₪0.
    """
    await persist_fleet(db, seed=1)
    branch_ids = (
        await db.execute(select(Branch.id).order_by(Branch.id).limit(5))
    ).scalars().all()

    now_il = datetime.now(UTC).astimezone(IL_TZ)
    day = (now_il - timedelta(days=1)).date()
    for branch_id in branch_ids:
        await _seed_near_margin_off_hours(db, branch_id, day, factor=1.1)

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get("/api/energy/overview")
    assert resp.status_code == 200
    body = resp.json()
    assert body["waste_branch_count"] == 0
    assert body["waste_branches"] == []
    assert body["correction_potential_ils_year"] == 0


@pytest.mark.asyncio
async def test_overview_waste_branches_resolve_names_and_match_count(client, db):
    """`waste_branches` is the drillable identity behind `waste_branch_count`:
    one entry per flagged branch, names resolved, region-consistent, ordered
    worst-excess-first, and `len(waste_branches) == waste_branch_count`."""
    await persist_fleet(db, seed=1)
    branch = await _branch_row(db, region="מרכז")

    now_il = datetime.now(UTC).astimezone(IL_TZ)
    day = (now_il - timedelta(days=1)).date()
    # 3x the off-hours baseline -> 200% excess, well over the 20% waste margin.
    await _seed_near_margin_off_hours(db, branch.id, day, factor=3.0)

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get("/api/energy/overview")
    assert resp.status_code == 200
    body = resp.json()

    assert body["waste_branch_count"] >= 1
    assert len(body["waste_branches"]) == body["waste_branch_count"]

    flagged = {w["branch_id"]: w for w in body["waste_branches"]}
    assert branch.id in flagged
    assert flagged[branch.id]["branch_name"] == branch.name
    assert flagged[branch.id]["region"] == "מרכז"
    assert flagged[branch.id]["excess_kwh"] > 0

    # Ordered by descending off-hours excess (worst offenders lead the list).
    excesses = [w["excess_kwh"] for w in body["waste_branches"]]
    assert excesses == sorted(excesses, reverse=True)


@pytest.mark.asyncio
async def test_overview_waste_branches_region_scoped(client, db):
    """A regional manager's `waste_branches` never leaks a branch outside
    their region — the flagged set stays inside the scoped fleet."""
    await persist_fleet(db, seed=1)
    center_branch = await _branch_row(db, region="מרכז")

    now_il = datetime.now(UTC).astimezone(IL_TZ)
    day = (now_il - timedelta(days=1)).date()
    await _seed_near_margin_off_hours(db, center_branch.id, day, factor=3.0)

    # A different region's manager must NOT see the מרכז branch's waste.
    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון", username="dana")
    resp = await client.get("/api/energy/overview")
    assert resp.status_code == 200
    body = resp.json()
    assert all(w["region"] == "צפון" for w in body["waste_branches"])
    assert center_branch.id not in {w["branch_id"] for w in body["waste_branches"]}


# --- branch profile -------------------------------------------------------


@pytest.mark.asyncio
async def test_branch_profile_shape_and_off_hours_explanation(client, db):
    await persist_fleet(db, seed=1)
    branch = await _branch_row(db)
    points = await _energy_point_ids(db, branch.id)

    day = date(2026, 6, 10)
    window_start, window_end = day_bounds_utc(day)
    ts = window_start
    while ts < window_end:
        # Elevated off-hours-only draw, well above nominal, at every hour of
        # the day for simplicity (business-hours buckets don't affect
        # off_hours_excess_kw, only the profile's own kw values).
        db.add(Reading(ts=ts, point_id=points["energy_kw"], value=200.0, quality=0))
        db.add(Reading(ts=ts, point_id=points["lighting_kw"], value=50.0, quality=0))
        ts += timedelta(hours=1)
    await db.commit()
    await _refresh_caggs(db)

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get(f"/api/branches/{branch.id}/energy?day=2026-06-10")
    assert resp.status_code == 200
    body = resp.json()

    assert body["day"] == "2026-06-10"
    assert len(body["profile"]) == 24
    assert [p["hour"] for p in body["profile"]] == list(range(24))
    for p in body["profile"]:
        assert p["kw"] == pytest.approx(250.0, abs=0.1)

    # Baseline overlay: 24 expected-kW points, deterministic from the branch's
    # own nominals (positive, NOT the flat 250 actual), hours 0..23.
    assert len(body["baseline"]) == 24
    assert [p["hour"] for p in body["baseline"]] == list(range(24))
    assert all(p["kw"] > 0 for p in body["baseline"])
    assert any(p["kw"] != 250.0 for p in body["baseline"])

    assert body["off_hours_excess_kw"] > 0
    assert body["explanation"] is not None
    assert "צריכה עודפת" in body["explanation"]
    assert "kWh" in body["explanation"]
    assert "מחוץ לשעות הפעילות" in body["explanation"]


@pytest.mark.asyncio
async def test_branch_profile_no_explanation_without_excess(client, db):
    await persist_fleet(db, seed=1)
    branch = await _branch_row(db, offset=1)

    await login_as(client, db, Role.NATIONAL_MANAGER)
    # No readings at all seeded for this day -> actual off-hours consumption
    # is 0, which never exceeds a (non-negative) baseline -> excess is 0.
    resp = await client.get(f"/api/branches/{branch.id}/energy?day=2026-06-11")
    assert resp.status_code == 200
    body = resp.json()

    assert len(body["profile"]) == 24
    assert all(p["kw"] == 0.0 for p in body["profile"])
    assert body["off_hours_excess_kw"] == 0.0
    assert body["explanation"] is None


@pytest.mark.asyncio
async def test_branch_profile_identical_404_out_of_scope_and_nonexistent(client, db):
    await persist_fleet(db, seed=1)
    other = await _branch_row(db, region="מרכז")

    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון", username="dana")

    assert (await client.get(f"/api/branches/{other.id}/energy")).status_code == 404
    assert (await client.get("/api/branches/999999/energy")).status_code == 404


@pytest.mark.asyncio
async def test_branch_profile_anonymous_401(client):
    assert (await client.get("/api/branches/1/energy")).status_code == 401


@pytest.mark.asyncio
async def test_branch_profile_day_omitted_defaults_to_today_israel(client, db):
    await persist_fleet(db, seed=1)
    branch = await _branch_row(db)

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get(f"/api/branches/{branch.id}/energy")
    assert resp.status_code == 200

    today_il = datetime.now(UTC).astimezone(IL_TZ).date()
    assert resp.json()["day"] == today_il.isoformat()


@pytest.mark.asyncio
async def test_branch_profile_garbage_day_422(client, db):
    await persist_fleet(db, seed=1)
    branch = await _branch_row(db)

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get(f"/api/branches/{branch.id}/energy?day=not-a-date")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_branch_profile_explicit_valid_day_is_echoed(client, db):
    await persist_fleet(db, seed=1)
    branch = await _branch_row(db)

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get(f"/api/branches/{branch.id}/energy?day=2026-05-01")
    assert resp.status_code == 200
    assert resp.json()["day"] == "2026-05-01"


# --- comparison -----------------------------------------------------------


@pytest.mark.asyncio
async def test_comparison_empty_readings_zero_not_500(client, db):
    await persist_fleet(db, seed=1)
    await login_as(client, db, Role.NATIONAL_MANAGER)

    resp = await client.get("/api/energy/comparison")
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) > 0
    assert all(r["kwh_per_point"] == 0.0 for r in rows)
    assert all(r["is_outlier"] is False for r in rows)


@pytest.mark.asyncio
async def test_comparison_flags_high_branch_as_outlier(client, db):
    await persist_fleet(db, seed=1)
    high_branch = await _branch_row(db)

    now_il = datetime.now(UTC).astimezone(IL_TZ)
    day = (now_il - timedelta(days=1)).date()
    window_start, window_end = day_bounds_utc(day)
    await _seed_constant_day(
        db, high_branch.id, window_start, window_end, energy_kw=500.0, lighting_kw=200.0
    )
    await _refresh_caggs(db)

    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get("/api/energy/comparison")
    assert resp.status_code == 200
    rows = resp.json()

    by_id = {r["branch_id"]: r for r in rows}
    assert by_id[high_branch.id]["is_outlier"] is True
    assert rows[0]["branch_id"] == high_branch.id  # sorted desc by kwh_per_point

    other = [r for r in rows if r["branch_id"] != high_branch.id]
    assert all(r["is_outlier"] is False for r in other)


@pytest.mark.asyncio
async def test_comparison_anonymous_401(client):
    assert (await client.get("/api/energy/comparison")).status_code == 401


@pytest.mark.asyncio
async def test_comparison_scoped_to_region(client, db):
    await persist_fleet(db, seed=1)
    north_branch_ids = {
        b.id
        for b in (
            await db.execute(select(Branch).where(Branch.region == "צפון"))
        ).scalars().all()
    }

    await login_as(client, db, Role.REGIONAL_MANAGER, region="צפון", username="dana")
    resp = await client.get("/api/energy/comparison")
    assert resp.status_code == 200
    rows = resp.json()
    assert {r["branch_id"] for r in rows} == north_branch_ids
    assert all(r["region"] == "צפון" for r in rows)
