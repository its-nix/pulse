"""Energy API (PRD §8, Plan 8 Task 3): national KPI row, a single branch's
daily consumption profile, and the size-normalized branch comparison.

Scope guard mirrors `app.api.branch_detail`/`app.api.workplan`: a single
query with a region predicate, identical 404 for a missing branch id and an
out-of-scope one (`_scoped_branch` below is the same pattern reimplemented
per-module, as every other scoped-branch endpoint in this codebase does —
see `app.api.workplan._scoped_branch`).

All three endpoints compose `app.energy.model`'s bulk helpers so a 200-branch
national view costs a handful of queries total, never one query per branch
(brief: "not per-branch N+1").
"""

from __future__ import annotations

import statistics
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.api.rbac import region_filter
from app.core.db import get_db
from app.energy.model import (
    ENERGY_TARIFF_ILS_PER_KWH,
    IL_TZ,
    OUTLIER_STD_MULTIPLIER,
    baseline_kwh,
    baseline_kwh_bulk,
    branch_nominals_bulk,
    consumption_kwh_by_branch,
    day_bounds_utc,
    earliest_reading_bucket,
    hourly_profile_kw,
    is_waste_from_excess,
    monitoring_point_counts,
    off_hours_excess,
    off_hours_excess_by_branch,
)
from app.models.fleet import Branch
from app.models.user import User

router = APIRouter(prefix="/api")


def _floor_hour(ts: datetime) -> datetime:
    return ts.replace(minute=0, second=0, microsecond=0)


async def _scoped_branch(db: AsyncSession, branch_id: int, user: User) -> Branch:
    """Fetch the branch scoped to the caller's region; 404 if missing or out
    of scope (identical shape to every other scoped-branch endpoint)."""
    stmt = select(Branch).where(Branch.id == branch_id)
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(scope)
    branch = (await db.execute(stmt)).scalar_one_or_none()
    if branch is None:
        raise HTTPException(status_code=404, detail="not_found")
    return branch


async def _scoped_branch_ids(db: AsyncSession, user: User) -> list[int]:
    stmt = select(Branch.id)
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(scope)
    return list((await db.execute(stmt)).scalars().all())


class WasteBranchOut(BaseModel):
    """One branch flagged for off-hours waste on the most recently completed
    Israel calendar day — the resolved identity behind `waste_branch_count`,
    so the KPI is drillable into WHICH branches are wasting, not just how
    many. `excess_kwh` is that day's off-hours excess (the same quantity that
    feeds `correction_potential_ils_year`)."""

    branch_id: int
    branch_name: str
    region: str
    excess_kwh: float


class EnergyOverviewOut(BaseModel):
    today_kwh: float
    vs_yesterday_pct: float
    ytd_savings_ils: int
    pct_vs_baseline: float
    waste_branch_count: int
    # The resolved branches behind `waste_branch_count` (kept alongside it for
    # back-compat), ordered by descending off-hours excess so the worst
    # offenders lead the on-screen list.
    waste_branches: list[WasteBranchOut]
    correction_potential_ils_year: int


class HourlyKwOut(BaseModel):
    hour: int
    kw: float


class BranchEnergyOut(BaseModel):
    day: date
    profile: list[HourlyKwOut]
    # Expected healthy-state draw per Israel-local hour, computed straight
    # from the branch's own seeded nominals + the catalog's deterministic
    # daily/weekly shape (NOT from readings) — see `app.energy.model`'s
    # baseline docstring. Overlaid on the chart so actual-vs-expected (and
    # thus the off-hours excess) is visible against a real reference curve.
    baseline: list[HourlyKwOut]
    # Despite the "_kw" suffix (kept to match the brief's literal field
    # name), this is a kWh quantity (an accumulated excess over the day's
    # off-hours window, not an instantaneous rate) — see
    # `app.energy.model.off_hours_excess`.
    off_hours_excess_kw: float
    explanation: str | None


class ComparisonBranchOut(BaseModel):
    branch_id: int
    branch_name: str
    region: str
    size: str
    kwh_per_point: float
    is_outlier: bool


@router.get("/energy/overview", response_model=EnergyOverviewOut)
async def get_energy_overview(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> EnergyOverviewOut:
    branch_ids = await _scoped_branch_ids(db, user)
    if not branch_ids:
        return EnergyOverviewOut(
            today_kwh=0.0,
            vs_yesterday_pct=0.0,
            ytd_savings_ils=0,
            pct_vs_baseline=0.0,
            waste_branch_count=0,
            waste_branches=[],
            correction_potential_ils_year=0,
        )

    now = datetime.now(UTC)
    now_il = now.astimezone(IL_TZ)
    today_start_il = datetime.combine(now_il.date(), time.min, tzinfo=IL_TZ)
    today_start_utc = today_start_il.astimezone(UTC)
    # "Today so far" only counts fully-elapsed hours (the current partial
    # hour's bucket may still be accumulating) -- `today_end` floors to the
    # last completed hour boundary.
    today_end_utc = _floor_hour(now)

    # nominals fetched once here and threaded through EVERY consumer this
    # request has (YTD baseline below + the off-hours baseline + the
    # `off_hours_excess_by_branch` call, via its `nominals=` param), so the
    # whole-fleet nominals round trip happens exactly once per request.
    nominals = await branch_nominals_bulk(db, branch_ids)

    if today_end_utc <= today_start_utc:
        today_kwh = 0.0
        vs_yesterday_pct = 0.0
    else:
        elapsed_hours = int((today_end_utc - today_start_utc).total_seconds() // 3600)
        yesterday_start_utc = today_start_utc - timedelta(days=1)
        yesterday_comparable_end_utc = yesterday_start_utc + timedelta(hours=elapsed_hours)

        today_totals = await consumption_kwh_by_branch(
            db, branch_ids, today_start_utc, today_end_utc
        )
        today_kwh = sum(today_totals.values())

        # Compared against the SAME elapsed hours yesterday (not yesterday's
        # full day) -- an apples-to-apples partial-day comparison; comparing
        # a partial "today" against a full "yesterday" would always read as
        # "today is lower" for most of the day.
        yesterday_totals = await consumption_kwh_by_branch(
            db, branch_ids, yesterday_start_utc, yesterday_comparable_end_utc
        )
        yesterday_kwh = sum(yesterday_totals.values())
        vs_yesterday_pct = (
            round((today_kwh - yesterday_kwh) / yesterday_kwh * 100, 1)
            if yesterday_kwh > 0
            else 0.0
        )

    # YTD savings: Σ max(0, baseline - actual) over the scoped fleet, floored
    # at 0 per branch (a branch that overspent never subtracts from another's
    # savings).
    #
    # The window starts at the later of (a) Jan 1 Israel and (b) the earliest
    # hour we actually HAVE readings for. Actual readings only exist for the
    # backfill/retention horizon (hourly ≈ the last 90 days), so a fixed Jan-1
    # start would credit the branch's full deterministic baseline against
    # MONTHS of missing readings — the bug that made this KPI read a nonsense
    # ~62% "vs baseline" / an eight-figure ₪ figure. Clamping to the first
    # real bucket compares baseline vs actual over the SAME period, so the
    # number reflects genuine below-baseline consumption. With no readings at
    # all the window is empty and savings is honestly ₪0.
    jan1_il = datetime(now_il.year, 1, 1, tzinfo=IL_TZ)
    jan1_utc = jan1_il.astimezone(UTC)
    ytd_end_utc = max(today_end_utc, jan1_utc)
    savings_start_utc = await earliest_reading_bucket(db, branch_ids, jan1_utc)
    if savings_start_utc is None or savings_start_utc >= ytd_end_utc:
        ytd_savings_ils = 0
        pct_vs_baseline = 0.0
    else:
        ytd_actual = await consumption_kwh_by_branch(
            db, branch_ids, savings_start_utc, ytd_end_utc
        )
        ytd_baseline = baseline_kwh_bulk(nominals, savings_start_utc, ytd_end_utc)
        savings_kwh = sum(
            max(0.0, ytd_baseline.get(bid, 0.0) - ytd_actual.get(bid, 0.0)) for bid in branch_ids
        )
        baseline_total = sum(ytd_baseline.values())
        ytd_savings_ils = round(savings_kwh * ENERGY_TARIFF_ILS_PER_KWH)
        pct_vs_baseline = (
            round(savings_kwh / baseline_total * 100, 1) if baseline_total > 0 else 0.0
        )

    # Waste + correction potential: the most recently COMPLETED Israel
    # calendar day (yesterday relative to `now`) -- see
    # `app.energy.model.waste_branch_ids`'s docstring for why "today" (still
    # in progress) would understate this.
    recent_day = (now_il - timedelta(days=1)).date()
    recent_excess = await off_hours_excess_by_branch(
        db, branch_ids, recent_day, nominals=nominals
    )
    recent_window_start, recent_window_end = day_bounds_utc(recent_day)
    recent_off_hours_baseline = baseline_kwh_bulk(
        nominals, recent_window_start, recent_window_end, off_hours_only=True
    )
    # I1 fix (Plan 9): restrict the ₪ sum to WASTE-FLAGGED branches only —
    # summing `recent_excess` over the whole scoped fleet has a strictly
    # positive expectation from per-bucket noise alone (baseline omits the
    # zero-mean noise term; actuals include it, and `max(0, ·)` clips only
    # the negative tail), which used to show a nonzero ₪ figure even when
    # `waste_branch_count == 0` — an on-screen self-contradiction. Using the
    # SAME `is_waste_from_excess` predicate for both counts means a healthy
    # fleet (0 waste branches) now shows ₪0 potential, consistent with the
    # count beside it.
    waste_ids = [
        bid
        for bid in branch_ids
        if is_waste_from_excess(
            recent_excess.get(bid, 0.0), recent_off_hours_baseline.get(bid, 0.0)
        )
    ]
    waste_branch_count = len(waste_ids)
    correction_potential_ils_year = round(
        sum(recent_excess.get(bid, 0.0) for bid in waste_ids)
        * 365
        * ENERGY_TARIFF_ILS_PER_KWH
    )

    # Resolve the flagged ids to names/regions so the count is drillable. One
    # extra query for just the waste set (usually a handful of branches, and
    # empty on a healthy fleet — skipped entirely then), never per-branch.
    waste_branches: list[WasteBranchOut] = []
    if waste_ids:
        name_region = {
            b.id: (b.name, b.region.value)
            for b in (
                await db.execute(select(Branch).where(Branch.id.in_(waste_ids)))
            ).scalars().all()
        }
        # Worst offenders first (same excess figure driving the ₪ potential).
        for bid in sorted(waste_ids, key=lambda b: recent_excess.get(b, 0.0), reverse=True):
            name, region = name_region.get(bid, ("", ""))
            waste_branches.append(
                WasteBranchOut(
                    branch_id=bid,
                    branch_name=name,
                    region=region,
                    excess_kwh=round(recent_excess.get(bid, 0.0), 2),
                )
            )

    return EnergyOverviewOut(
        today_kwh=round(today_kwh, 2),
        vs_yesterday_pct=vs_yesterday_pct,
        ytd_savings_ils=ytd_savings_ils,
        pct_vs_baseline=pct_vs_baseline,
        waste_branch_count=waste_branch_count,
        waste_branches=waste_branches,
        correction_potential_ils_year=correction_potential_ils_year,
    )


@router.get("/branches/{branch_id}/energy", response_model=BranchEnergyOut)
async def get_branch_energy(
    branch_id: int,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    day: Annotated[date | None, Query()] = None,
) -> BranchEnergyOut:
    await _scoped_branch(db, branch_id, user)

    target_day = day or datetime.now(UTC).astimezone(IL_TZ).date()

    by_hour = await hourly_profile_kw(db, branch_id, target_day)
    profile = [HourlyKwOut(hour=h, kw=round(by_hour.get(h, 0.0), 2)) for h in range(24)]

    # Expected healthy-state curve for the same day, from the branch's own
    # seeded nominals + the deterministic signal shape. `baseline_kwh` over a
    # 1h-wide window is numerically the expected avg kW for that hour (kWh/1h
    # = kW), the same unit `hourly_profile_kw` returns — so the two series are
    # directly overlayable. Missing nominals degrade to a flat 0 baseline
    # (still 24 points) rather than dropping the overlay.
    nominals = await branch_nominals_bulk(db, [branch_id])
    nominal_e, nominal_l = nominals.get(branch_id, (0.0, 0.0))
    window_start, window_end = day_bounds_utc(target_day)
    baseline_by_hour: dict[int, float] = {}
    hour_start = window_start
    while hour_start < window_end:
        il_hour = hour_start.astimezone(IL_TZ).hour
        baseline_by_hour[il_hour] = baseline_kwh(
            nominal_e, nominal_l, hour_start, hour_start + timedelta(hours=1)
        )
        hour_start += timedelta(hours=1)
    baseline = [HourlyKwOut(hour=h, kw=round(baseline_by_hour.get(h, 0.0), 2)) for h in range(24)]

    excess = await off_hours_excess(db, branch_id, target_day)
    explanation = (
        f"צריכה עודפת של {excess:.1f} kWh מחוץ לשעות הפעילות" if excess > 0 else None
    )

    return BranchEnergyOut(
        day=target_day,
        profile=profile,
        baseline=baseline,
        off_hours_excess_kw=round(excess, 2),
        explanation=explanation,
    )


@router.get("/energy/comparison", response_model=list[ComparisonBranchOut])
async def get_energy_comparison(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[ComparisonBranchOut]:
    stmt = select(Branch)
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(scope)
    branches = (await db.execute(stmt)).scalars().all()
    branch_ids = [b.id for b in branches]
    if not branch_ids:
        return []

    now_il = datetime.now(UTC).astimezone(IL_TZ)
    # Most recently COMPLETED Israel calendar day -- a full day avoids
    # comparing branches at different points through a still-in-progress
    # "today" (same rationale as overview's waste/correction window).
    day = (now_il - timedelta(days=1)).date()
    window_start, window_end = day_bounds_utc(day)

    totals = await consumption_kwh_by_branch(db, branch_ids, window_start, window_end)
    points = await monitoring_point_counts(db, branch_ids)

    normalized: dict[int, float] = {}
    for branch_id in branch_ids:
        pts = points.get(branch_id, 0)
        normalized[branch_id] = round(totals.get(branch_id, 0.0) / pts, 4) if pts else 0.0

    values = list(normalized.values())
    if len(values) >= 2:
        mean = statistics.mean(values)
        stdev = statistics.pstdev(values)
    else:
        mean = values[0] if values else 0.0
        stdev = 0.0
    outlier_threshold = mean + OUTLIER_STD_MULTIPLIER * stdev

    result = [
        ComparisonBranchOut(
            branch_id=b.id,
            branch_name=b.name,
            region=b.region.value,
            size=b.size.value,
            kwh_per_point=normalized[b.id],
            is_outlier=normalized[b.id] > outlier_threshold,
        )
        for b in branches
    ]
    result.sort(key=lambda r: r.kwh_per_point, reverse=True)
    return result
