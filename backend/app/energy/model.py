"""Energy consumption + savings model (Plan 8 Task 3, PRD §8): parallels
`app.scoring.savings`'s §4.3 discipline of documented, demo-scale constants
plus small pure/async functions, every figure traceable back to either a
constant defined here or a real `readings_hourly` query.

**Consumption.** `readings_hourly` buckets are always exactly 1 hour wide
(``time_bucket('1 hour', ts)``, migration `6fa6ab422cf5`), so integrating an
instantaneous kW average into kWh is simply ``Σ(avg_kw × 1h)`` per bucket —
see `consumption_kwh`. Every branch carries exactly one `energy_kw`
monitoring point (the main meter, "מונה ראשי") and one `lighting_kw` point
("סביבה" equipment) — see
`app.simulator.topology._equipment_for_size` — so a branch's total
consumption is always these two points' hourly buckets summed together.

**Baseline (documented, NOT derived from readings).** `baseline_kwh`/
`baseline_kwh_bulk` compute the *expected* healthy-state kWh straight from
the deterministic signal model (`app.simulator.signal`) and the branch's
own persisted, already size-scaled `MonitoringPoint.nominal` for
`energy_kw`/`lighting_kw` (size-factor + per-point spread already applied
at fleet-build time — see `app.simulator.topology._point`). It never reads
the `readings` table, so "baseline − actual" is a meaningful savings/waste
signal instead of a series compared against itself. The daily/weekly shape
is computed by literally reusing `app.simulator.signal._daily_shape` /
`_weekend_factor` — the SAME functions that generated the seeded minute
readings — rather than re-deriving the business-hours/weekend curve, so the
baseline curve is provably the model's own expected value, not an
approximation of it. The per-bucket noise term is omitted: its expectation
is 0 (`signal._unit_noise` is a symmetric triangular distribution), so
omitting it doesn't bias the expected value, only removes bucket-to-bucket
jitter that a "baseline" shouldn't have anyway. Per `signal.py`'s own
documented choice, this shape uses a fixed +2h Israel offset (DST ignored)
— inherited here unchanged, not re-litigated by this module.

**Off-hours window (documented, MUST match the rule engine exactly).**
Off-hours classification reuses `app.engine.rules`'s own `_OFF_HOURS_START`
/`_OFF_HOURS_END` (06:30–22:00 Israel) and `_is_off_hours` verbatim — not a
re-declared constant — so "outside 06:30–22:00" here is bit-for-bit the
same window the rule engine's off-hours-HVAC rule already alerts on (spec
requirement, Task 3 brief). `_is_off_hours` is DST-aware (`Asia/Jerusalem`
`ZoneInfo`), unlike the fixed-offset baseline shape above — a pre-existing,
documented asymmetry in the simulator (see `signal.py`'s own comment), not
introduced by this module.

**Tariff.** `ENERGY_TARIFF_ILS_PER_KWH` — a defensible mid-range Israeli
commercial ("צריכה כללית", low/medium voltage) electricity tariff. Israel
Electricity Authority-regulated commercial rates have sat in roughly the
0.50–0.60 ILS/kWh band in recent years before demand/capacity charges; 0.55
is a round, demo-scale midpoint — not a live tariff lookup, same spirit as
`app.scoring.savings.SAVINGS_ILS`.

**Waste margin.** `WASTE_MARGIN_PCT` — a branch's off-hours consumption is
flagged "waste" once it exceeds its own deterministic off-hours *baseline*
by more than this fraction. 20% is chosen comfortably outside the
simulator's own per-bucket noise band (`energy_kw` noise_std=3 on a
nominal ≈40 kW ⇒ ~7.5%; `lighting_kw` noise_std=0.5 on a nominal ≈8 kW ⇒
~6.25%) — see `app.simulator.catalog.PARAMS` — averaged over many buckets
noise washes out further still, so 20% is a comfortable, non-noisy margin
that still catches a materially elevated off-hours draw (e.g. an HVAC unit
left running — the `hvac_waste` demo scenario's signature).

**Size normalization (branch comparison).** `kwh_per_point` = a branch's
total kWh over the comparison window divided by its total
`MonitoringPoint` count (mirrors `app.api.branch_detail`'s `meta.points`).
Point count scales directly with branch size
(`app.simulator.topology._EQUIPMENT_COUNTS`: 22/33/46 points for
small/medium/large respectively), so this normalizes consumption to a
floor-area-ish proxy without inventing a separate, hand-kept size-weight
table (the documented choice between the brief's two options).

**Outlier margin.** `OUTLIER_STD_MULTIPLIER` — a branch is flagged an
outlier when its `kwh_per_point` exceeds the comparison set's
mean + `OUTLIER_STD_MULTIPLIER` × population stdev. 1.5 is a standard
"notably above the pack" cut usable at this fleet's scale (by Chebyshev's
inequality at least ~56% of any distribution lies within 1.5 sigma of the
mean, so this stays a minority flag without assuming a normal
distribution).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.engine.rules import IL_TZ
from app.engine.rules import _is_off_hours as is_off_hours
from app.models.fleet import Equipment, MonitoringPoint
from app.simulator.catalog import PARAMS
from app.simulator.signal import _daily_shape, _weekend_factor

# --- Documented constants ---------------------------------------------------

ENERGY_TARIFF_ILS_PER_KWH = 0.55
WASTE_MARGIN_PCT = 20.0
OUTLIER_STD_MULTIPLIER = 1.5

# OFF_HOURS_START/OFF_HOURS_END/is_off_hours ARE `app.engine.rules`'s own
# `_OFF_HOURS_START`/`_OFF_HOURS_END`/`_is_off_hours`, re-exported under
# public names — not a parallel declaration (module docstring: "MUST match
# the rule engine exactly").

_ENERGY_SPEC = PARAMS["energy_kw"]
_LIGHTING_SPEC = PARAMS["lighting_kw"]

_HOURLY_ENERGY_SQL = text(
    """
    SELECT eq.branch_id, rh.bucket, rh.avg_value
    FROM readings_hourly rh
    JOIN monitoring_points mp ON mp.id = rh.point_id
    JOIN equipment eq ON eq.id = mp.equipment_id
    WHERE eq.branch_id = ANY(:branch_ids)
      AND mp.parameter IN ('energy_kw', 'lighting_kw')
      AND rh.bucket >= :window_start
      AND rh.bucket < :window_end
    ORDER BY eq.branch_id, rh.bucket
    """
)

# Per-branch total kWh over a window, SUMMED SQL-side. `readings_hourly`
# buckets are always exactly 1h wide, so a branch's total kWh is simply
# Σ(avg_value) over its energy_kw+lighting_kw buckets — the same arithmetic
# `consumption_kwh` does in Python, but pushed into `GROUP BY` so the DB
# returns ONE row per branch instead of every hourly bucket. On a whole-fleet
# YTD window this collapses a ~900k-row result-set (200 branches × 2 points ×
# ~90 days × 24h) down to ~200 rows — the dominant cost of `/energy/overview`
# (see the Task perf note). `_HOURLY_ENERGY_SQL` above is kept for the callers
# that genuinely need per-bucket rows (the single-branch hourly profile and
# the off-hours time-of-day filter, which classify each bucket individually).
_HOURLY_ENERGY_SUM_SQL = text(
    """
    SELECT eq.branch_id, SUM(rh.avg_value) AS total_kwh
    FROM readings_hourly rh
    JOIN monitoring_points mp ON mp.id = rh.point_id
    JOIN equipment eq ON eq.id = mp.equipment_id
    WHERE eq.branch_id = ANY(:branch_ids)
      AND mp.parameter IN ('energy_kw', 'lighting_kw')
      AND rh.bucket >= :window_start
      AND rh.bucket < :window_end
    GROUP BY eq.branch_id
    """
)

# Earliest materialized hourly bucket at/after `:not_before` for the scoped
# set — used to clamp the YTD savings window to where actual readings actually
# begin (the hourly backfill horizon / raw-retention edge), so "baseline −
# actual" compares two series over the SAME period instead of crediting a
# full-YTD baseline against months of missing readings.
_EARLIEST_BUCKET_SQL = text(
    """
    SELECT MIN(rh.bucket)
    FROM readings_hourly rh
    JOIN monitoring_points mp ON mp.id = rh.point_id
    JOIN equipment eq ON eq.id = mp.equipment_id
    WHERE eq.branch_id = ANY(:branch_ids)
      AND mp.parameter IN ('energy_kw', 'lighting_kw')
      AND rh.bucket >= :not_before
    """
)

_BRANCH_NOMINALS_SQL = text(
    """
    SELECT eq.branch_id, mp.parameter, mp.nominal
    FROM monitoring_points mp
    JOIN equipment eq ON eq.id = mp.equipment_id
    WHERE eq.branch_id = ANY(:branch_ids)
      AND mp.parameter IN ('energy_kw', 'lighting_kw')
    """
)


# --- Pure math ---------------------------------------------------------------


def consumption_kwh(avg_kw_values: Iterable[float]) -> float:
    """Σ(avg_kw × 1h) — `readings_hourly` buckets are always 1h wide, so the
    "avg_kw × bucket_hours" integration collapses to a plain sum over
    already-hourly averages. Accepts any iterable of per-bucket avg-kw
    values (e.g. a mix of `energy_kw` and `lighting_kw` buckets — summing
    both is exactly the branch's total combined draw for that hour)."""
    return float(sum(avg_kw_values))


def _floor_hour(ts: datetime) -> datetime:
    return ts.replace(minute=0, second=0, microsecond=0)


def _hourly_ts_range(
    window_start: datetime, window_end: datetime, *, off_hours_only: bool = False
) -> list[datetime]:
    """Hour-aligned UTC timestamps in [window_start, window_end), optionally
    restricted to those whose Israel-local time falls in the rule engine's
    off-hours window."""
    ts = _floor_hour(window_start)
    end = _floor_hour(window_end)
    out: list[datetime] = []
    while ts < end:
        if not off_hours_only or is_off_hours(ts.astimezone(IL_TZ).time()):
            out.append(ts)
        ts += timedelta(hours=1)
    return out


def _expected_kw_at(nominal_energy_kw: float, nominal_lighting_kw: float, ts: datetime) -> float:
    """Expected combined `energy_kw`+`lighting_kw` draw at instant `ts`, from
    the branch's own seeded nominals and the catalog's deterministic
    daily/weekly shape (see module docstring)."""
    energy = (
        nominal_energy_kw
        + _ENERGY_SPEC.daily_amp * _daily_shape(ts)
        + _ENERGY_SPEC.weekly_amp * _weekend_factor(ts)
    )
    lighting = (
        nominal_lighting_kw
        + _LIGHTING_SPEC.daily_amp * _daily_shape(ts)
        + _LIGHTING_SPEC.weekly_amp * _weekend_factor(ts)
    )
    return energy + lighting


def _shape_sums(
    window_start: datetime, window_end: datetime, *, off_hours_only: bool = False
) -> tuple[float, float, int]:
    """Σ daily_shape(ts), Σ weekend_factor(ts), and the hour count over
    [window_start, window_end) — computed ONCE per window, independent of
    any branch, so `baseline_kwh_bulk` can combine it with each branch's own
    nominal via a single multiply-add instead of re-walking every hour for
    every branch (Efficiency, brief: no per-branch N+1 over 200 branches)."""
    daily_sum = 0.0
    weekly_sum = 0.0
    hours = 0
    for ts in _hourly_ts_range(window_start, window_end, off_hours_only=off_hours_only):
        daily_sum += _daily_shape(ts)
        weekly_sum += _weekend_factor(ts)
        hours += 1
    return daily_sum, weekly_sum, hours


def baseline_kwh_bulk(
    nominals: dict[int, tuple[float, float]],
    window_start: datetime,
    window_end: datetime,
    *,
    off_hours_only: bool = False,
) -> dict[int, float]:
    """`baseline_kwh` for many branches over the SAME window in one pass.

    The daily/weekly shape sums (`_shape_sums`) depend only on the window,
    not on any branch, so they're computed once here and then combined with
    each branch's own `(nominal_energy_kw, nominal_lighting_kw)` via a
    cheap linear combination — O(hours) once + O(branches), instead of
    O(hours × branches).
    """
    daily_sum, weekly_sum, hours = _shape_sums(
        window_start, window_end, off_hours_only=off_hours_only
    )
    combined_daily_amp = _ENERGY_SPEC.daily_amp + _LIGHTING_SPEC.daily_amp
    combined_weekly_amp = _ENERGY_SPEC.weekly_amp + _LIGHTING_SPEC.weekly_amp
    return {
        branch_id: (nominal_e + nominal_l) * hours
        + combined_daily_amp * daily_sum
        + combined_weekly_amp * weekly_sum
        for branch_id, (nominal_e, nominal_l) in nominals.items()
    }


def baseline_kwh(
    nominal_energy_kw: float,
    nominal_lighting_kw: float,
    window_start: datetime,
    window_end: datetime,
    *,
    off_hours_only: bool = False,
) -> float:
    """Expected healthy-state kWh over [window_start, window_end) for one
    branch's own nominals — see module docstring. Deterministic from the
    signal model, NOT from readings."""
    return baseline_kwh_bulk(
        {0: (nominal_energy_kw, nominal_lighting_kw)},
        window_start,
        window_end,
        off_hours_only=off_hours_only,
    )[0]


def is_waste_from_excess(off_hours_excess_kwh: float, off_hours_baseline_kwh: float) -> bool:
    """A branch's recent off-hours excess counts as "waste" once it exceeds
    `WASTE_MARGIN_PCT` of that same day's off-hours baseline."""
    threshold = off_hours_baseline_kwh * (WASTE_MARGIN_PCT / 100)
    return off_hours_excess_kwh > threshold


# --- DB-backed helpers (bulk, scope-friendly) -------------------------------


def day_bounds_utc(day: date) -> tuple[datetime, datetime]:
    """[day_start, day_end) for `day` as an Israel calendar day, expressed as
    UTC instants — mirrors `app.engine.rules._evaluate_hvac_offhours`'s own
    day-bounds derivation."""
    day_start_il = datetime.combine(day, time.min, tzinfo=IL_TZ)
    day_end_il = day_start_il + timedelta(days=1)
    return day_start_il.astimezone(UTC), day_end_il.astimezone(UTC)


async def branch_nominals_bulk(
    db: AsyncSession, branch_ids: Sequence[int]
) -> dict[int, tuple[float, float]]:
    """`(nominal_energy_kw, nominal_lighting_kw)` per branch, one query for
    the whole scoped set (never called per-branch in a loop)."""
    if not branch_ids:
        return {}
    rows = (await db.execute(_BRANCH_NOMINALS_SQL, {"branch_ids": list(branch_ids)})).all()
    by_branch: dict[int, dict[str, float]] = {}
    for branch_id, parameter, nominal in rows:
        by_branch.setdefault(branch_id, {})[parameter] = nominal
    return {
        branch_id: (params.get("energy_kw", 0.0), params.get("lighting_kw", 0.0))
        for branch_id, params in by_branch.items()
    }


async def consumption_kwh_by_branch(
    db: AsyncSession, branch_ids: Sequence[int], window_start: datetime, window_end: datetime
) -> dict[int, float]:
    """Actual measured kWh per branch over [window_start, window_end), one
    grouped query for the whole scoped set. The per-branch Σ(avg_value) is
    done SQL-side (`_HOURLY_ENERGY_SUM_SQL`) so the DB returns one row per
    branch, not one per hourly bucket — the difference between ~200 rows and
    ~900k on a whole-fleet YTD window. Branches with no rows in the window are
    simply absent from the result (callers default-missing to 0.0)."""
    if not branch_ids:
        return {}
    rows = (
        await db.execute(
            _HOURLY_ENERGY_SUM_SQL,
            {
                "branch_ids": list(branch_ids),
                "window_start": window_start,
                "window_end": window_end,
            },
        )
    ).all()
    return {branch_id: float(total or 0.0) for branch_id, total in rows}


async def earliest_reading_bucket(
    db: AsyncSession, branch_ids: Sequence[int], not_before: datetime
) -> datetime | None:
    """The earliest materialized hourly bucket at/after `not_before` across
    the scoped set, or None if there are no readings in that range. Lets the
    YTD savings window start where actual data actually begins instead of at a
    fixed Jan-1 that predates the readings horizon."""
    if not branch_ids:
        return None
    return (
        await db.execute(
            _EARLIEST_BUCKET_SQL,
            {"branch_ids": list(branch_ids), "not_before": not_before},
        )
    ).scalar_one_or_none()


async def hourly_profile_kw(
    db: AsyncSession, branch_id: int, day: date
) -> dict[int, float]:
    """Combined `energy_kw`+`lighting_kw` average kW per Israel-local hour
    (0-23) of `day`, for the daily consumption profile chart. Hours with no
    materialized bucket are simply absent (the API layer fills those with
    0.0 kW, per the "empty readings -> zeros not 500" contract)."""
    window_start, window_end = day_bounds_utc(day)
    rows = (
        await db.execute(
            _HOURLY_ENERGY_SQL,
            {"branch_ids": [branch_id], "window_start": window_start, "window_end": window_end},
        )
    ).all()
    by_hour: dict[int, list[float]] = {}
    for _branch_id, bucket, avg_value in rows:
        hour = bucket.astimezone(IL_TZ).hour
        by_hour.setdefault(hour, []).append(avg_value)
    # `consumption_kwh` here computes a kWh-over-1h quantity, which is
    # numerically identical to the combined instantaneous avg kW for that
    # same single hour bucket (kWh / 1h = kW) — reused rather than
    # re-summing, not a unit mismatch.
    return {hour: consumption_kwh(values) for hour, values in by_hour.items()}


async def off_hours_actual_kwh_by_branch(
    db: AsyncSession, branch_ids: Sequence[int], day: date
) -> dict[int, float]:
    """Actual measured off-hours-only kWh per branch for `day`'s Israel
    calendar day, one query for the whole scoped set."""
    if not branch_ids:
        return {}
    window_start, window_end = day_bounds_utc(day)
    rows = (
        await db.execute(
            _HOURLY_ENERGY_SQL,
            {
                "branch_ids": list(branch_ids),
                "window_start": window_start,
                "window_end": window_end,
            },
        )
    ).all()
    by_branch: dict[int, list[float]] = {}
    for branch_id, bucket, avg_value in rows:
        if is_off_hours(bucket.astimezone(IL_TZ).time()):
            by_branch.setdefault(branch_id, []).append(avg_value)
    return {branch_id: consumption_kwh(values) for branch_id, values in by_branch.items()}


async def off_hours_excess_by_branch(
    db: AsyncSession,
    branch_ids: Sequence[int],
    day: date,
    *,
    nominals: dict[int, tuple[float, float]] | None = None,
) -> dict[int, float]:
    """`max(0, off_hours_actual - off_hours_baseline)` per branch for `day`,
    one round-trip for nominals + one for actual readings regardless of how
    many branches are in scope. Callers that have already fetched the fleet's
    nominals (e.g. `/energy/overview`, which also needs them for YTD) pass them
    in via `nominals=` to skip the otherwise-redundant whole-fleet round trip."""
    if not branch_ids:
        return {}
    if nominals is None:
        nominals = await branch_nominals_bulk(db, branch_ids)
    window_start, window_end = day_bounds_utc(day)
    baselines = baseline_kwh_bulk(nominals, window_start, window_end, off_hours_only=True)
    actuals = await off_hours_actual_kwh_by_branch(db, branch_ids, day)
    return {
        branch_id: max(0.0, actuals.get(branch_id, 0.0) - baselines.get(branch_id, 0.0))
        for branch_id in branch_ids
    }


async def off_hours_excess(db: AsyncSession, branch_id: int, day: date) -> float:
    """kWh consumed outside 06:30–22:00 Israel above that day's off-hours
    baseline, for a single branch (thin wrapper over the bulk path)."""
    result = await off_hours_excess_by_branch(db, [branch_id], day)
    return result.get(branch_id, 0.0)


async def waste_branch_ids(
    db: AsyncSession, branch_ids: Sequence[int], *, now: datetime
) -> set[int]:
    """Branches whose most recently COMPLETED Israel calendar day (yesterday
    relative to `now`, so a still-in-progress "today" never understates
    off-hours excess before its own evening off-hours window has even
    happened) shows off-hours waste. One bulk pass for the whole scoped set.
    """
    if not branch_ids:
        return set()
    day = (now.astimezone(IL_TZ) - timedelta(days=1)).date()
    nominals = await branch_nominals_bulk(db, branch_ids)
    window_start, window_end = day_bounds_utc(day)
    baselines = baseline_kwh_bulk(nominals, window_start, window_end, off_hours_only=True)
    excess = await off_hours_excess_by_branch(db, branch_ids, day)
    return {
        branch_id
        for branch_id in branch_ids
        if is_waste_from_excess(excess.get(branch_id, 0.0), baselines.get(branch_id, 0.0))
    }


async def is_waste(db: AsyncSession, branch_id: int, *, now: datetime) -> bool:
    """Whether this branch shows off-hours waste on its most recently
    completed Israel calendar day (thin wrapper over `waste_branch_ids`)."""
    return branch_id in await waste_branch_ids(db, [branch_id], now=now)


async def monitoring_point_counts(db: AsyncSession, branch_ids: Sequence[int]) -> dict[int, int]:
    """Total `MonitoringPoint` count per branch (mirrors
    `app.api.branch_detail`'s `meta.points`), one grouped query."""
    if not branch_ids:
        return {}
    stmt = (
        select(Equipment.branch_id, func.count(MonitoringPoint.id))
        .select_from(MonitoringPoint)
        .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
        .where(Equipment.branch_id.in_(branch_ids))
        .group_by(Equipment.branch_id)
    )
    return {branch_id: count for branch_id, count in (await db.execute(stmt)).all()}
