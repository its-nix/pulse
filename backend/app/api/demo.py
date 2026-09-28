"""Demo panel API: trigger/abort storylines, gateway outages, on-demand
digests, forced quiet-hours release, and the logical demo reset (spec §4.7,
Plan 7 Task 4 brief + Global Constraints).

National-manager-only end to end (`require_roles(Role.NATIONAL_MANAGER)` on
every route, mirroring `app.api.thresholds`'s single-global-surface
convention) — every OTHER role gets a uniform 403 (via `app.api.rbac`), and
an unauthenticated caller gets 401 from `get_current_user` before any role
check runs at all.

Audit convention: `app.demo.service.trigger`/`abort`/`abort_outage` already
write their own `AuditLog` rows (see that module's docstring) —
`trigger`'s carries the real caller's username (it resolves `created_by`),
but `abort`/`abort_outage` deliberately write `actor=None` (Task 1's
documented "no single acting user" rationale, since they're also called
from the tick's own auto-recovery hook with no HTTP request in play). Per
that module's own guidance ("If Task 4 wants a specific manager's name
attached to an abort click, it should write its own supplementary AuditLog
row at the API layer... the same double-audit pattern
app.api.workplan.create_service_call already uses"), every route below that
calls `abort`/`abort_outage`, plus every route this module owns outright
(digest-now, force-release, reset) writes its own `AuditLog` row with the
authenticated user's username so the banking-posture audit trail always
carries a real actor for a manager's demo-panel click, even where the
underlying service call itself stays actor-agnostic.

`_now()` is a thin wrapper around `datetime.now(UTC)` — routes call it
instead of the bare stdlib call so tests can `monkeypatch.setattr(demo_api,
"_now", ...)` to freeze "now" for a single request (e.g. force-releasing
quiet hours from outside the quiet-hours window) without needing a
freezegun dependency this codebase doesn't otherwise use (see
`tests/conftest.py`'s documented "no freeze_time fixture" convention —
every other test controls time by passing an explicit `now=` kwarg to a
plain function; this module is the first to expose real wall-clock reads
through every route, since a presenter's click has no `now=` parameter to
thread through, so the monkeypatch seam is the least-bad option here).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import Delete, delete, func, select, text
from sqlalchemy.engine import Connection, CursorResult
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.api.deps import CurrentUser
from app.api.rbac import require_roles
from app.core.config import settings
from app.core.db import get_db
from app.demo import service
from app.demo.storylines import RECOVERY_HALF_LIFE_S, STORYLINES, Storyline
from app.engine import seed_thresholds
from app.models.alert import Alert
from app.models.audit import AuditLog
from app.models.finding import Finding
from app.models.fleet import Branch, Equipment, MonitoringPoint, PointSource
from app.models.notification import MuteRule, NotificationDelivery, OutboxMessage
from app.models.reading import Reading
from app.models.scenario import ScenarioRun, ScenarioStatus
from app.models.threshold import ThresholdConfig
from app.models.user import Role
from app.models.workorder import WorkOrder
from app.notify.engine import (
    in_quiet_hours,
    release_quiet_hours,
    render_daily_digest,
    render_weekly_digest,
)

router = APIRouter(prefix="/api/demo")

_NATIONAL_ONLY = require_roles(Role.NATIONAL_MANAGER)

# No-runs-at-all fallback window for `POST /api/demo/reset` when `since` is
# neither provided nor derivable from any run (active/recovering, or ended
# recently) — see `perform_reset`'s step 2 for the exact precedence.
_RESET_FALLBACK_WINDOW = timedelta(hours=24)

# Hard floor on how far back `since` (whether caller-provided or derived) is
# ever allowed to reach — see the "since floor" note in `perform_reset`'s
# docstring (Task 4 review Critical 1): a stale/typo'd/copy-pasted `since`
# (e.g. an old demo's timestamp, or epoch) must not be able to delete a full
# year of real backfilled history for equipment that merely once hosted a
# scenario run. 7 days comfortably covers any plausible single demo session
# while structurally bounding the blast radius regardless of caller input.
_RESET_SINCE_FLOOR = timedelta(days=7)


class ResetPhaseError(RuntimeError):
    """Raised by `perform_reset` when one of its numbered phases (see its
    docstring) throws — carries the phase name so both callers (the API
    route and the CLI) can tell the operator exactly how far the reset got
    and that re-running it is the correct recovery action (see the
    docstring's "partial failure & retry" section for which phases are
    strictly idempotent vs. merely safe-to-repeat).
    """

    def __init__(self, phase: str, original: Exception) -> None:
        self.phase = phase
        self.original = original
        super().__init__(f"reset failed during phase {phase!r}: {original}")

_WEEKDAY_HE_EN: dict[str, str] = {
    "mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday",
    "fri": "Friday", "sat": "Saturday", "sun": "Sunday",
}


def _now() -> datetime:
    return datetime.now(UTC)


# --- response/request models --------------------------------------------------


class RunOut(BaseModel):
    id: int
    storyline: str
    name_he: str
    branch_id: int
    branch_name: str
    equipment_id: int | None
    equipment_label: str | None
    warp_factor: float
    status: str
    started_at: datetime
    progress_pct: float | None


class BranchOut(BaseModel):
    id: int
    name: str


class StateOut(BaseModel):
    runs: list[RunOut]
    quiet_hours_active: bool
    outage_branches: list[BranchOut]
    digest_schedules: dict[str, str]


class StorylineCatalogOut(BaseModel):
    key: str
    name_he: str
    system: str | None
    is_outage: bool


class ScenarioCreateIn(BaseModel):
    storyline: str
    branch_id: int
    equipment_id: int | None = None
    warp_factor: float = 2016.0


class OutageCreateIn(BaseModel):
    branch_id: int


class DigestOut(BaseModel):
    sent: int


class ReleaseOut(BaseModel):
    released: int


class ResetIn(BaseModel):
    since: datetime | None = None


class ResetOut(BaseModel):
    since: datetime
    since_clamped: bool
    runs_completed: int
    branches_affected: list[int]
    readings_deleted: int
    findings_deleted: int
    alerts_deleted: int
    work_orders_deleted: int
    deliveries_deleted: int
    outbox_deleted: int
    mute_rules_deleted: int
    threshold_overrides_deleted: int
    threshold_defaults_reset: int


# --- helpers -------------------------------------------------------------------


def _digest_schedules() -> dict[str, str]:
    daily = f"{settings.daily_digest_hour:02d}:{settings.daily_digest_minute:02d}"
    weekly_day = _WEEKDAY_HE_EN.get(
        settings.weekly_digest_day_of_week, settings.weekly_digest_day_of_week.capitalize()
    )
    weekly = f"{weekly_day} {settings.weekly_digest_hour:02d}:{settings.weekly_digest_minute:02d}"
    return {"daily": daily, "weekly": weekly}


def _progress_pct(run: ScenarioRun, storyline: Storyline, now: datetime) -> float | None:
    """`simulated elapsed / duration` while ACTIVE; a decay-fraction proxy
    while RECOVERING (how much of the delta present at `recovery_at` has
    decayed away, via the same half-life `app.demo.storylines.recovery_delta`
    uses — 0 right as recovery starts, asymptotically -> 1); `None` for an
    outage (`simulated_duration_s == 0` sentinel, no curve/progress bar) or
    any other terminal/unrecognized state.
    """
    if storyline.is_outage:
        return None
    if run.status == ScenarioStatus.ACTIVE:
        if storyline.simulated_duration_s <= 0:
            return None
        elapsed_s = (now - run.started_at).total_seconds() * run.warp_factor
        return max(0.0, min(1.0, elapsed_s / storyline.simulated_duration_s))
    if run.status == ScenarioStatus.RECOVERING and run.recovery_at is not None:
        elapsed_s = (now - run.recovery_at).total_seconds() * run.warp_factor
        return max(0.0, min(1.0, 1.0 - 0.5 ** (max(0.0, elapsed_s) / RECOVERY_HALF_LIFE_S)))
    return None


def _build_run_out(
    run: ScenarioRun, *, branch_name: str, equipment_label: str | None, now: datetime
) -> RunOut:
    storyline = STORYLINES[run.storyline]
    return RunOut(
        id=run.id,
        storyline=run.storyline,
        name_he=storyline.name_he,
        branch_id=run.branch_id,
        branch_name=branch_name,
        equipment_id=run.equipment_id,
        equipment_label=equipment_label,
        warp_factor=run.warp_factor,
        status=run.status.value,
        started_at=run.started_at,
        progress_pct=_progress_pct(run, storyline, now),
    )


async def _run_out(db: AsyncSession, run: ScenarioRun, *, now: datetime) -> RunOut:
    """Single-run `RunOut` builder for routes that only ever build exactly one
    (trigger/abort/outage/restore) — a `db.get` pair here is not an N+1 since
    there's only ever one row in play. `GET /api/demo/state`'s (potentially
    multi-row) list uses `_run_outs_batch` instead, which resolves every
    run's branch/equipment names via two batched queries total regardless of
    how many runs are in the list (see that function's docstring)."""
    branch = await db.get(Branch, run.branch_id)
    equipment = await db.get(Equipment, run.equipment_id) if run.equipment_id is not None else None
    return _build_run_out(
        run,
        branch_name=branch.name if branch is not None else "",
        equipment_label=equipment.label if equipment is not None else None,
        now=now,
    )


async def _run_outs_batch(
    db: AsyncSession, runs: list[ScenarioRun], *, now: datetime
) -> list[RunOut]:
    """Same output as calling `_run_out` once per run, but resolves every
    run's branch name / equipment label via two batched `IN (...)` queries
    (keyed on the distinct ids actually present across `runs`) instead of
    `_run_out`'s per-run `db.get(Branch, ...)` + `db.get(Equipment, ...)`
    pair — avoids the N+1 `GET /api/demo/state` previously had (Task 4
    review Important I4). A live demo's run list is normally small, but
    there's no contractual bound on it, so this scales flat regardless."""
    branch_ids = {r.branch_id for r in runs}
    equipment_ids = {r.equipment_id for r in runs if r.equipment_id is not None}

    branch_names: dict[int, str] = {}
    if branch_ids:
        branch_rows = await db.execute(
            select(Branch.id, Branch.name).where(Branch.id.in_(branch_ids))
        )
        branch_names = {bid: name for bid, name in branch_rows.all()}

    equipment_labels: dict[int, str] = {}
    if equipment_ids:
        equipment_rows = await db.execute(
            select(Equipment.id, Equipment.label).where(Equipment.id.in_(equipment_ids))
        )
        equipment_labels = {eid: label for eid, label in equipment_rows.all()}

    return [
        _build_run_out(
            r,
            branch_name=branch_names.get(r.branch_id, ""),
            equipment_label=(
                equipment_labels.get(r.equipment_id) if r.equipment_id is not None else None
            ),
            now=now,
        )
        for r in runs
    ]


# --- GET /api/demo/state --------------------------------------------------------


@router.get("/state", response_model=StateOut, dependencies=[_NATIONAL_ONLY])
async def get_state(db: Annotated[AsyncSession, Depends(get_db)]) -> StateOut:
    now = _now()
    runs = await service.active_runs(db)
    run_outs = await _run_outs_batch(db, runs, now=now)

    outage_stmt = select(Branch).where(Branch.gateway_online.is_(False)).order_by(Branch.name)
    outage_branches = [
        BranchOut(id=b.id, name=b.name) for b in (await db.execute(outage_stmt)).scalars().all()
    ]

    return StateOut(
        runs=run_outs,
        quiet_hours_active=in_quiet_hours(now),
        outage_branches=outage_branches,
        digest_schedules=_digest_schedules(),
    )


# --- GET /api/demo/storylines ---------------------------------------------------


@router.get(
    "/storylines", response_model=list[StorylineCatalogOut], dependencies=[_NATIONAL_ONLY]
)
async def get_storylines() -> list[StorylineCatalogOut]:
    """The scenario storyline catalog (`app.demo.storylines.STORYLINES`) — single source of
    truth for the trigger form's storyline select. Replaces the frontend's hand-kept
    `demo/storylines.ts` duplicate the Plan 7 final review flagged as a drift risk (mandate 4:
    "before any storyline edit lands"). Returns all 7 storylines, including `gateway_outage`
    (`system=null`, `is_outage=true`) — the frontend filters that one out client-side for the
    trigger form (it has its own dedicated outage section, see `OutagePanel.tsx`), the same
    exclusion `storylines.ts` used to apply via `Exclude<DemoStorylineKey, "gateway_outage">`.
    """
    return [
        StorylineCatalogOut(
            key=s.key,
            name_he=s.name_he,
            system=s.system.value if s.system is not None else None,
            is_outage=s.is_outage,
        )
        for s in STORYLINES.values()
    ]


# --- POST /api/demo/scenarios (+ /{id}/abort) -----------------------------------


@router.post("/scenarios", response_model=RunOut, dependencies=[_NATIONAL_ONLY])
async def trigger_scenario(
    body: ScenarioCreateIn,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RunOut:
    try:
        run = await service.trigger(
            db,
            storyline_key=body.storyline,
            branch_id=body.branch_id,
            equipment_id=body.equipment_id,
            warp_factor=body.warp_factor,
            created_by=user.id,
            now=_now(),
        )
    except service.ScenarioValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except service.ScenarioConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return await _run_out(db, run, now=_now())


@router.post("/scenarios/{run_id}/abort", response_model=RunOut, dependencies=[_NATIONAL_ONLY])
async def abort_scenario(
    run_id: int,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RunOut:
    run = await db.get(ScenarioRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="not_found")
    if run.status != ScenarioStatus.ACTIVE:
        raise HTTPException(status_code=409, detail="run_not_active")

    now = _now()
    if run.equipment_id is None:
        run = await service.abort_outage(db, run, now=now)
    else:
        run = await service.abort(db, run, now=now)

    db.add(
        AuditLog(
            actor=user.username, action="demo_scenario_aborted", entity="demo",
            details={"scenario_run_id": run.id, "storyline": run.storyline},
        )
    )
    await db.commit()
    return await _run_out(db, run, now=now)


# --- POST /api/demo/outage (+ /{branch_id}/restore) -----------------------------


@router.post("/outage", response_model=RunOut, dependencies=[_NATIONAL_ONLY])
async def trigger_outage(
    body: OutageCreateIn,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RunOut:
    now = _now()
    try:
        run = await service.trigger(
            db, storyline_key="gateway_outage", branch_id=body.branch_id,
            equipment_id=None, warp_factor=1.0, created_by=user.id, now=now,
        )
    except service.ScenarioValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except service.ScenarioConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None

    # `service.trigger` deliberately never touches `Branch.gateway_online`
    # (Task 1's documented scope boundary — that flag is Task 2's, normally
    # flipped pre-tick by `ensure_outage_offline` reading `load_active_runs`).
    # A live demo click needs the branch to go dark immediately, not after
    # waiting up to `settings.tick_seconds` for the next scheduled tick, so
    # this route calls the same idempotent flag-writer directly.
    await service.ensure_outage_offline(db, {run.branch_id}, now=now)

    return await _run_out(db, run, now=now)


@router.post(
    "/outage/{branch_id}/restore", response_model=RunOut, dependencies=[_NATIONAL_ONLY]
)
async def restore_outage(
    branch_id: int,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RunOut:
    stmt = select(ScenarioRun).where(
        ScenarioRun.branch_id == branch_id,
        ScenarioRun.equipment_id.is_(None),
        ScenarioRun.status == ScenarioStatus.ACTIVE,
    )
    run = (await db.execute(stmt)).scalars().first()
    if run is None:
        raise HTTPException(status_code=404, detail="no_active_outage")

    now = _now()
    run = await service.abort_outage(db, run, now=now)
    db.add(
        AuditLog(
            actor=user.username, action="demo_outage_restored", entity="demo",
            details={"scenario_run_id": run.id, "branch_id": branch_id},
        )
    )
    await db.commit()
    return await _run_out(db, run, now=now)


# --- POST /api/demo/digest/{daily,weekly} ---------------------------------------


@router.post("/digest/daily", response_model=DigestOut, dependencies=[_NATIONAL_ONLY])
async def run_daily_digest_now(
    user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]
) -> DigestOut:
    sent = await render_daily_digest(db, now=_now())
    db.add(
        AuditLog(
            actor=user.username, action="demo_digest_daily_run", entity="demo",
            details={"sent": sent},
        )
    )
    await db.commit()
    return DigestOut(sent=sent)


@router.post("/digest/weekly", response_model=DigestOut, dependencies=[_NATIONAL_ONLY])
async def run_weekly_digest_now(
    user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]
) -> DigestOut:
    sent = await render_weekly_digest(db, now=_now())
    db.add(
        AuditLog(
            actor=user.username, action="demo_digest_weekly_run", entity="demo",
            details={"sent": sent},
        )
    )
    await db.commit()
    return DigestOut(sent=sent)


# --- POST /api/demo/release-quiet-hours ------------------------------------------


@router.post("/release-quiet-hours", response_model=ReleaseOut, dependencies=[_NATIONAL_ONLY])
async def force_release_quiet_hours(
    user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]
) -> ReleaseOut:
    released = await release_quiet_hours(db, now=_now(), force=True)
    db.add(
        AuditLog(
            actor=user.username, action="demo_quiet_hours_released", entity="demo",
            details={"released": released},
        )
    )
    await db.commit()
    return ReleaseOut(released=released)


# --- POST /api/demo/reset --------------------------------------------------------


def _padded_refresh_window(start: datetime, end: datetime) -> tuple[datetime, datetime]:
    """TimescaleDB rejects `CALL refresh_continuous_aggregate(..., start, end)`
    with "refresh window too small" unless the window covers at least two
    buckets of the aggregate's own bucket width — `readings_daily` buckets by
    1 day, so a same-day or barely-over-a-day `[since, now]` window (a very
    plausible demo-reset window) can trip that guard even though it's exactly
    the range that needs refreshing. Pad out to whole UTC-midnight-aligned
    days, one extra day on each side, so both `readings_hourly` (1h buckets)
    and `readings_daily` (1d buckets) always clear the two-bucket minimum
    regardless of how narrow the actual deleted window was.
    """
    padded_start = (start - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    padded_end = (end + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return padded_start, padded_end


async def _refresh_readings_caggs(db: AsyncSession, *, start: datetime, end: datetime) -> None:
    """Refresh `readings_hourly`/`readings_daily` over the deleted window
    (padded, see `_padded_refresh_window`) — not the full history, unlike
    `app.simulator.backfill._refresh_caggs`: a targeted refresh is cheap and
    immediate, and the CAggs' own rolling refresh policies would eventually
    converge anyway, but a demo reset needs the chart to look clean the
    instant the button returns.

    `CALL refresh_continuous_aggregate(...)` cannot run inside a transaction
    (same constraint `app.simulator.backfill` documents), so this opens a
    dedicated autocommit connection derived from `db`'s own bind rather than
    reusing `db`'s (transactional) connection.
    """
    padded_start, padded_end = _padded_refresh_window(start, end)
    bind = db.get_bind()
    sync_engine = bind.engine if isinstance(bind, Connection) else bind
    async_engine = AsyncEngine(sync_engine)
    async with async_engine.execution_options(isolation_level="AUTOCOMMIT").connect() as conn:
        for view in ("readings_hourly", "readings_daily"):
            await conn.execute(
                text(
                    f"CALL refresh_continuous_aggregate('{view}', "
                    "CAST(:start AS timestamptz), CAST(:end AS timestamptz))"
                ),
                {"start": padded_start, "end": padded_end},
            )


async def _exec_delete(db: AsyncSession, stmt: Delete) -> int:
    """`db.execute(delete(...))` -> rowcount, typed via the same
    `cast(CursorResult, ...)` pattern `app.simulator.tick` already uses (a
    bare `Result[Any]` has no statically-known `.rowcount`)."""
    result = cast(CursorResult, await db.execute(stmt))
    return result.rowcount or 0


async def perform_reset(
    db: AsyncSession, *, since: datetime | None, actor: str | None, now: datetime
) -> dict[str, Any]:
    """The logical demo reset (Plan 7 Task 4 CONTROLLER DECISION, brief-numbered
    steps below). Shared by `POST /api/demo/reset` and `python -m app.demo.cli
    reset` — the only difference between callers is `actor` (a manager's
    username from the API, `None` for the CLI, mirroring `app.demo.service`'s
    own actor=None convention for non-HTTP-triggered writes).

    Deletion scope (exact, read before changing):
      (1) every ACTIVE/RECOVERING `ScenarioRun` is driven to a terminal state
          NOW (not decayed naturally) — ACTIVE equipment runs go through
          `abort()` then immediately `complete_recovery()` (untags warp);
          ACTIVE outage runs go through `abort_outage()` (restores
          `gateway_online`); a RECOVERING run (equipment or, defensively,
          outage) is finished via `complete_recovery()` directly. This is a
          forced stop, not a wait for the curve to actually decay.
      (2) `since` = the request's explicit value, else the earliest
          `started_at` among the runs touched in (1), else — when nothing was
          active/recovering at all — the earliest `started_at` among any
          `ScenarioRun` (regardless of status) that ENDED in the last 24h
          (catches "the scenario already auto-recovered/completed on its own
          before the presenter hit reset"), else (no runs exist at all, ever)
          `now - 24h`. This last fallback is a deliberately conservative
          "clean up anything from about today" default, documented here since
          the brief only pins the *number* (24h), not the derivation when
          both prior signals are empty. Whatever value comes out of this
          derivation (INCLUDING a caller-supplied explicit `since`) is then
          floored at `now - _RESET_SINCE_FLOOR` (7 days) — see "since floor"
          below; `since_clamped` in the return value/audit row records
          whether that floor actually bit.
      (3) affected branches/equipment = the union of every branch/equipment
          touched in (1) AND every `ScenarioRun` (any status) whose
          `started_at` falls in `[since, now]` — this second half matters
          when an explicit `since` reaches further back than what (1) alone
          would have found.
      (4) readings for affected EQUIPMENT's points only (not branch-wide —
          readings are equipment-scoped via `MonitoringPoint`, and a branch
          can host healthy equipment untouched by any scenario; deleting the
          whole branch's readings would nuke that healthy series for no
          reason) in `[since, now]`, then a targeted CAgg refresh over that
          same window on an autocommit connection.
      (5) Findings/Alerts/WorkOrders/NotificationDeliveries/OutboxMessages/
          MuteRules are deleted BRANCH-WIDE (not scenario-equipment-scoped)
          for `created_at`/`opened_at` >= `since`, per the brief's explicit
          controller decision — alerts/work orders carry `branch_id`
          directly; findings join `monitoring_point -> equipment -> branch`;
          deliveries/outbox join through their alert's `branch_id`; mute
          rules join through their equipment's `branch_id`. Branch-wide is
          intentionally broader than "only scenario-derived rows" — any
          demo-session clutter in an affected branch during the window is
          swept, which is the simplest defensible "pristine before the next
          meeting" semantic per the brief.
      (6) EVERY `ThresholdConfig` row (defaults AND overrides, for every
          branch, not just the affected ones) is deleted and
          `seed_thresholds.seed_defaults` re-run — a deliberate GLOBAL
          restore (P6 mandate f), not scoped to affected equipment; the brief
          calls this out explicitly as "the demo-safe semantic." Delete and
          reseed commit together, ONCE, as a single transaction (`seed_defaults(
          db, commit=False)` — see that function's docstring) — there is no
          window where `threshold_configs` is observably empty to another
          session, so a crash here can never leave the fleet's rule evaluator
          silently comparing readings against zero thresholds.
      (7) one `AuditLog(action="demo_reset")` row carrying every count below.
          Audit rows themselves (this one included, and everything the demo
          session itself wrote) are never deleted — `AuditLog` has no delete
          code path anywhere in this codebase (append-only, spec §7.5).

    Since floor (Task 4 review Critical 1): a caller-provided `since` (API
    body or `--since`) is clamped to `max(since, now - _RESET_SINCE_FLOOR)`
    — a stale/typo'd/old-demo `since` (e.g. epoch) can therefore never reach
    further back than 7 days, no matter what the caller passes. This lives
    HERE (not in `reset_demo`'s route-level validation) specifically so the
    CLI's `_cmd_reset` — which calls this function directly and has no
    validation of its own — gets the same protection for free, per the
    review's explicit instruction not to duplicate the guard per-caller.

    Since bounds — future/naive rejection (Task 4 re-review HIGH + LOW2): a
    caller-provided `since` is validated BEFORE phase (1) does any work — a
    future `since` (`> now`) or a naive (no-tzinfo) `since` raises
    `ValueError` immediately, before a single run is terminated or a single
    threshold is reset. This closes a gap the floor alone left open: the
    floor only ever clamps `since` *backward*, so a future `since` used to
    sail through untouched — every deletion WHERE-clause is `>= since`, so
    `since > now` made every deletion window empty while phase (1) still
    genuinely terminated runs and phase (6) still genuinely reset thresholds,
    reporting a false "Reset complete" (a near-future `since`) or, for a
    far-future `since`, blew up deep inside phase (4)'s CAgg refresh with a
    raw Postgres error instead of a clean rejection. A naive `since` used to
    reach the `since_floor` comparison below and raise an unhandled
    `TypeError` (can't compare offset-naive/aware datetimes). Both now fail
    fast, for the same reason the floor lives here rather than per-caller:
    `reset_demo` (API) and `_cmd_reset` (CLI) share this one validation path,
    so both get identical protection — the API maps `ValueError` to a 422,
    the CLI prints `error: ...` to stderr and exits 1. (The API route no
    longer duplicates a `since > now` check of its own — see `reset_demo`.)

    Partial-failure behavior & retry (Task 4 review Important I1): this is a
    chain of separately-committed phases, not one transaction — phase (1)'s
    per-run loop commits once per `service.abort`/`complete_recovery`/
    `abort_outage` call, phase (4)'s readings delete commits before the CAgg
    refresh runs (which itself needs autocommit and cannot be part of any
    SQLAlchemy transaction), phase (5)'s six deletes share one commit, phase
    (6)'s delete+reseed now share one commit (see above), and phase (7)'s
    audit row is its own commit. If an exception is raised partway through,
    every phase that already committed STAYS committed — this function does
    not swallow or roll anything back — and it re-raises as
    `ResetPhaseError(phase, original_exception)` naming the last phase that
    had started, so a caller can tell the operator exactly how far the reset
    got. Re-running `perform_reset` (same `since` or omitted) is the correct
    recovery action — it is always re-runnable and safe, though not always a
    literal no-op:
      - phase (1) is safe to re-run, but NOT always a no-op the second time:
        a mid-phase-1 failure can leave a run RECOVERING rather than
        terminal — e.g. `service.abort()` commits `status=RECOVERING` on its
        own, and if the very next call, `service.complete_recovery()`, then
        raises, phase 1 aborts with that run stuck RECOVERING. A retry's
        `active_runs()` call matches ACTIVE **or** RECOVERING, so it picks
        that run back up and calls `complete_recovery()` again — real work
        (finishing the transition that was left half-done), not a no-op, but
        still idempotent in the sense that matters: no duplicate side
        effects, no crash, and the run always converges to terminal.
      - phase (6) is strictly idempotent — delete-all + insert-missing always
        converges to exactly `DEFAULT_THRESHOLDS`, however many times it runs.
      - phases (3)-(5) are safe-to-repeat but NOT strictly idempotent against
        a second call with a *different* `now` (which every retry has, since
        `now` is real wall-clock time): a retry recomputes its own window and
        may sweep a slightly wider (monotonically growing) set of rows than
        the failed attempt would have — it never leaves stale reset-eligible
        data behind, but two retries are not guaranteed to report identical
        counts.
      - phase (7) intentionally is NOT idempotent — every successful attempt
        appends its own `AuditLog` row (append-only, by design), so a crash
        before phase (7) means no audit row records that attempt; the
        eventual successful retry's row is the first evidence a reset ran.
    """
    # Since bounds (Task 4 re-review HIGH + LOW2) -- validated BEFORE phase
    # (1) touches anything: a future or naive `since` must never let phase
    # (1) terminate runs / phase (6) reset thresholds and then either report
    # a false "Reset complete" (near-future, every deletion window ends up
    # empty) or crash deep inside a later phase (far-future CAgg refresh;
    # naive datetime comparison against the floor below). See the docstring's
    # "Since bounds" section above.
    if since is not None:
        if since.tzinfo is None:
            raise ValueError(
                "since must be timezone-aware (include a UTC offset, e.g. "
                "'2026-07-10T12:00:00+00:00' or '...Z')"
            )
        if since > now:
            raise ValueError("since must not be in the future")

    phase = "1_terminate_active_runs"
    try:
        # --- (1) drive every active/recovering run to a terminal state now -
        touched_runs = await service.active_runs(db)
        touched_branch_ids: set[int] = set()
        touched_equipment_ids: set[int] = set()
        touched_started_ats: list[datetime] = []

        for run in touched_runs:
            touched_branch_ids.add(run.branch_id)
            if run.equipment_id is not None:
                touched_equipment_ids.add(run.equipment_id)
            touched_started_ats.append(run.started_at)

            if run.status == ScenarioStatus.ACTIVE:
                if run.equipment_id is None:
                    await service.abort_outage(db, run, now=now)
                else:
                    await service.abort(db, run, now=now)
                    await service.complete_recovery(db, run, now=now)
            elif run.status == ScenarioStatus.RECOVERING:
                if run.equipment_id is None:
                    branch = await db.get(Branch, run.branch_id)
                    if branch is not None:
                        branch.gateway_online = True
                        await db.commit()
                await service.complete_recovery(db, run, now=now)

        # --- (2) determine `since`, then floor it ---------------------------
        phase = "2_determine_since"
        if since is None:
            if touched_started_ats:
                since = min(touched_started_ats)
            else:
                recent_stmt = select(func.min(ScenarioRun.started_at)).where(
                    ScenarioRun.ended_at.is_not(None),
                    ScenarioRun.ended_at >= now - _RESET_FALLBACK_WINDOW,
                )
                recent_min = (await db.execute(recent_stmt)).scalar_one_or_none()
                since = recent_min if recent_min is not None else now - _RESET_FALLBACK_WINDOW

        since_floor = now - _RESET_SINCE_FLOOR
        since_clamped = since < since_floor
        if since_clamped:
            since = since_floor

        # --- (3) affected branches/equipment --------------------------------
        phase = "3_affected_scope"
        window_stmt = select(ScenarioRun.branch_id, ScenarioRun.equipment_id).where(
            ScenarioRun.started_at >= since, ScenarioRun.started_at <= now
        )
        for branch_id, equipment_id in (await db.execute(window_stmt)).all():
            touched_branch_ids.add(branch_id)
            if equipment_id is not None:
                touched_equipment_ids.add(equipment_id)

        # --- (4) scenario-window readings for affected equipment + CAgg -----
        phase = "4_readings_delete_and_cagg_refresh"
        readings_deleted = 0
        if touched_equipment_ids:
            point_ids = [
                row[0]
                for row in (
                    await db.execute(
                        select(MonitoringPoint.id).where(
                            MonitoringPoint.equipment_id.in_(touched_equipment_ids),
                            # Ingestion spec §5: the ONE code path that deletes
                            # readings must never destroy replay/device evidence.
                            MonitoringPoint.source == PointSource.SIM.value,
                        )
                    )
                ).all()
            ]
            if point_ids:
                readings_deleted = await _exec_delete(
                    db,
                    delete(Reading).where(
                        Reading.point_id.in_(point_ids), Reading.ts >= since, Reading.ts <= now
                    ),
                )
                await db.commit()
                await _refresh_readings_caggs(db, start=since, end=now)

        # --- (5) derived artifacts, branch-wide, time-windowed --------------
        phase = "5_branch_wide_artifact_delete"
        deliveries_deleted = outbox_deleted = work_orders_deleted = 0
        alerts_deleted = findings_deleted = mute_rules_deleted = 0

        if touched_branch_ids:
            branch_ids = list(touched_branch_ids)
            branch_alert_ids = select(Alert.id).where(Alert.branch_id.in_(branch_ids))

            deliveries_deleted = await _exec_delete(
                db,
                delete(NotificationDelivery).where(
                    NotificationDelivery.alert_id.in_(branch_alert_ids),
                    NotificationDelivery.created_at >= since,
                ),
            )

            outbox_deleted = await _exec_delete(
                db,
                delete(OutboxMessage).where(
                    OutboxMessage.alert_id.in_(branch_alert_ids),
                    OutboxMessage.created_at >= since,
                ),
            )

            work_orders_deleted = await _exec_delete(
                db,
                delete(WorkOrder).where(
                    WorkOrder.branch_id.in_(branch_ids), WorkOrder.created_at >= since
                ),
            )

            alerts_deleted = await _exec_delete(
                db,
                delete(Alert).where(Alert.branch_id.in_(branch_ids), Alert.opened_at >= since),
            )

            branch_point_ids = (
                select(MonitoringPoint.id)
                .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
                .where(Equipment.branch_id.in_(branch_ids))
            )
            findings_deleted = await _exec_delete(
                db,
                delete(Finding).where(
                    Finding.monitoring_point_id.in_(branch_point_ids),
                    Finding.opened_at >= since,
                ),
            )

            branch_equipment_ids = select(Equipment.id).where(Equipment.branch_id.in_(branch_ids))
            mute_rules_deleted = await _exec_delete(
                db,
                delete(MuteRule).where(
                    MuteRule.equipment_id.in_(branch_equipment_ids),
                    MuteRule.created_at >= since,
                ),
            )

            await db.commit()

        # --- (6) global §9.2 threshold restore (P6 mandate f), ATOMIC -------
        phase = "6_threshold_restore"
        threshold_overrides_deleted = await _exec_delete(db, delete(ThresholdConfig))
        threshold_defaults_reset = await seed_thresholds.seed_defaults(db, commit=False)
        await db.commit()

        counts: dict[str, Any] = {
            "since": since,
            "since_clamped": since_clamped,
            "runs_completed": len(touched_runs),
            "branches_affected": sorted(touched_branch_ids),
            "readings_deleted": readings_deleted,
            "findings_deleted": findings_deleted,
            "alerts_deleted": alerts_deleted,
            "work_orders_deleted": work_orders_deleted,
            "deliveries_deleted": deliveries_deleted,
            "outbox_deleted": outbox_deleted,
            "mute_rules_deleted": mute_rules_deleted,
            "threshold_overrides_deleted": threshold_overrides_deleted,
            "threshold_defaults_reset": threshold_defaults_reset,
        }

        # --- (7) audit (this row, and every prior demo-session row, is KEPT)
        phase = "7_audit_row"
        db.add(
            AuditLog(
                actor=actor, action="demo_reset", entity="demo",
                details={
                    k: (v.isoformat() if isinstance(v, datetime) else v)
                    for k, v in counts.items()
                },
            )
        )
        await db.commit()
    except Exception as exc:
        raise ResetPhaseError(phase, exc) from exc

    return counts


@router.post("/reset", response_model=ResetOut, dependencies=[_NATIONAL_ONLY])
async def reset_demo(
    body: ResetIn,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ResetOut:
    """The logical demo reset — DESTRUCTIVE. Deletes all Findings/Alerts/Work
    Orders/NotificationDeliveries/OutboxMessages/MuteRules created/opened
    since `since` (default: derived from the current/recent scenario
    session — see `perform_reset`'s docstring) for every branch that scenario
    activity touched, plus that window's simulated Readings for the affected
    equipment. ALSO restores EVERY `ThresholdConfig` row, fleet-wide, to the
    §9.2 defaults — including branches this reset otherwise never touches,
    permanently discarding any manager's client-tuned override anywhere in
    the system. `since` is floored at 7 days before `now` regardless of what
    is supplied (`since_clamped` in the response says whether that floor was
    applied). Intended for demo/staging resets between sessions — do not
    call against a deployment carrying real client data.

    `since` validation (a future or naive/no-tzinfo value) happens entirely
    inside `perform_reset` — see that function's "Since bounds" docstring
    section — and returns 422 here; this route does not duplicate that check
    itself, so it and `python -m app.demo.cli reset` share identical
    protection with no second, divergent validation path.

    On a mid-reset failure this returns 500 with the failed phase named in
    the detail; re-running this same request is the correct recovery step
    (see `perform_reset`'s "Partial-failure behavior & retry" docstring
    section for exactly what a retry repeats vs. skips).
    """
    now = _now()
    try:
        counts = await perform_reset(db, since=body.since, actor=user.username, now=now)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ResetPhaseError as exc:
        raise HTTPException(
            status_code=500,
            detail=(
                f"demo reset failed during phase '{exc.phase}': {exc.original}. "
                "Re-running POST /api/demo/reset (same body) is safe -- see "
                "perform_reset's docstring for which phases repeat idempotently "
                "vs. merely safely on retry."
            ),
        ) from exc
    return ResetOut(**counts)
