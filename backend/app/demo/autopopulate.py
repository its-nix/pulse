"""Startup demo auto-populate: spread realistic demo scenarios across the fleet
so the dashboards show live content by default (the fleet is healthy at rest,
which renders every feed empty).

**Why this exists.** A freshly-built fleet has no findings/alerts/insights —
correct, but a blank first impression for a demo. `autopopulate_demo` triggers
a curated set of the real storylines (`app.demo.service.trigger`) across
DISTINCT branches, generates the readings those scenarios imply through the
same signal+overlay math the live tick uses (`app.simulator.signal.value_at`
composed with `app.simulator.overlay.scenario_value`), then runs the exact
engine passes the scheduler jobs run (`app.engine.rules.evaluate_tick`,
`app.engine.forecast.run_forecast`, `app.engine.alerts.sync_alerts`,
`app.insights.generate.regenerate`) once, synchronously — so findings, alerts
and AI-insight cards all exist the instant the process finishes booting. It
never hand-crafts a Finding/Alert/InsightCard row: every one is derived by the
real engine from the readings the real overlay produced, exactly as a
manually-triggered scenario would be.

**Cross-branch clusters (the point of the curated plan).** `app.insights
.generate` only emits its two headline cards when a pattern spans multiple
branches: `fleet_trend` needs the SAME degradation parameter trending in >=2
branches, `budget_forecast` sums near-term trend findings fleet-wide. So the
plan triggers `bearing_wear` (vibration_rms) on THREE branches at a modest
warp — enough raw ramp for the forecaster's live-warp fast path to open a
trend finding per branch, comfortably clearing the >=2 threshold with a margin
for a single marginal fit. Without such a cluster the insights screen stays
near-empty regardless of how many single-branch scenarios fire.

**Scoped reading generation (not a full-fleet tick).** We deliberately do NOT
call `app.simulator.tick.run_tick` here: it writes a healthy reading for every
online point in the fleet, which (a) is wasteful at boot and (b) would fold 14
minutes of healthy history into all 200 branches. Instead we emit readings
only for the monitoring points of the equipment each scenario runs on — the
same per-point `value_at` + `scenario_value` composition `run_tick` performs
internally, just scoped to the scenarios. Every other point stays untouched
("healthy at rest"); the live scheduler tick fills the rest of the fleet's
healthy readings normally once the app is up.

**Determinism & idempotency.** Branches are chosen by sorted id, so the same
fleet always populates the same way. The guard at the top short-circuits to 0
if any demo scenario run is already ACTIVE/RECOVERING or any Finding is open,
so a restart on an already-populated DB never double-populates.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.demo import service as demo_service
from app.engine.alerts import sync_alerts
from app.engine.forecast import run_forecast
from app.engine.rules import evaluate_tick
from app.insights.generate import regenerate as regenerate_insights
from app.models.finding import Finding
from app.models.fleet import Branch, BuildingSystem, Equipment, MonitoringPoint, PointSource
from app.models.reading import Reading
from app.models.scenario import ScenarioRun, ScenarioStatus
from app.models.user import Role, User
from app.simulator.overlay import RunsByEquipment, scenario_value
from app.simulator.signal import value_at

logger = logging.getLogger(__name__)

# Number of one-minute raw readings emitted per scenario point. Well above the
# forecaster's live-warp floor (`app.engine.forecast._MIN_POINTS_WARP` = 8) so
# every bearing_wear cluster point clears it with margin.
_N_TICKS = 14

# Warp presets. Outcome depends on the interaction of warp with each
# storyline's own simulated DURATION over the ~14-minute window:
#   * _TREND_WARP is a MODEST factor chosen so bearing_wear's 14-day ramp only
#     advances to ~30% — vibration climbs from 2.2 toward ~3.5, staying below
#     the 4.5 warning threshold: a pure rising trend the forecaster projects,
#     not a breach the rule evaluator would claim first.
#   * _FAST_WARP is the demo's standard x2016. It plateaus SHORT storylines
#     (panel_overheat 3d -> panel_temp ~78 > 75 critical; comms_cooling 2d ->
#     comms_temp ~34 and comms_humidity ~80, both critical) past their
#     thresholds within the window, so the rule evaluator opens critical
#     findings immediately. On the LONG ups_aging (60d) the same factor only
#     advances the impedance ramp to ~+10% (well under the +15% warning band),
#     so it too surfaces as a rising TREND rather than a rule breach — a
#     second cross-branch trend cluster (ups_impedance), on top of the
#     vibration one, for extra AI-insight coverage.
_TREND_WARP = 450.0
_FAST_WARP = 2016.0

# The curated plan: (storyline_key, count, warp). Total = 11 scenarios across
# 11 distinct branches, deriving ~13 findings — comfortably in the 10-15 band:
#   bearing_wear x3 -> 3 vibration TREND findings  (fleet_trend cluster #1)
#   ups_aging    x3 -> 3 ups_impedance TREND findings (fleet_trend cluster #2)
#   panel_overheat x3 -> 3 panel_temp CRITICAL findings
#   comms_cooling  x2 -> 4 CRITICAL findings (comms_temp + comms_humidity each)
# The two trend clusters (>=2 branches each) drive `fleet_trend` cards, and the
# near-term trend ETAs drive a `budget_forecast` card.
_PLAN: list[tuple[str, int, float]] = [
    ("bearing_wear", 3, _TREND_WARP),   # HVAC / vibration_rms  -> trend cluster
    ("ups_aging", 3, _FAST_WARP),       # ups / ups_impedance   -> trend cluster
    ("panel_overheat", 3, _FAST_WARP),  # electrical / panel_temp -> critical
    ("comms_cooling", 2, _FAST_WARP),   # environment / comms_temp + humidity -> critical
]

# Storyline -> (equipment system, the parameter its curve drives) used to pick
# a hosting equipment in the chosen branch. Every branch in the topology has
# one equipment of each of these systems carrying the named parameter
# (`app.simulator.topology`), so any branch can host any of these storylines.
_STORYLINE_TARGET: dict[str, tuple[BuildingSystem, str]] = {
    "bearing_wear": (BuildingSystem.HVAC, "vibration_rms"),
    "panel_overheat": (BuildingSystem.ELECTRICAL, "panel_temp"),
    "ups_aging": (BuildingSystem.UPS, "ups_impedance"),
    "comms_cooling": (BuildingSystem.ENVIRONMENT, "comms_temp"),
}


async def _already_populated(db: AsyncSession) -> bool:
    """True if any demo scenario is live or any Finding is open — the
    idempotency guard. Either condition means a previous populate (or a
    presenter's manual triggers) already put content on screen, so a restart
    must not stack a second wave on top."""
    active = (
        await db.execute(
            select(func.count())
            .select_from(ScenarioRun)
            .where(ScenarioRun.status.in_((ScenarioStatus.ACTIVE, ScenarioStatus.RECOVERING)))
        )
    ).scalar_one()
    if active:
        return True
    open_findings = (
        await db.execute(
            select(func.count()).select_from(Finding).where(Finding.closed_at.is_(None))
        )
    ).scalar_one()
    return bool(open_findings)


async def _resolve_actor(db: AsyncSession) -> User | None:
    """The user `ScenarioRun.created_by` (a non-nullable FK) is attributed to.

    First national manager by id — the same actor-resolution convention
    `app.demo.cli` uses for CLI-driven triggers; falls back to the lowest-id
    user of any role so a fleet seeded without a national manager still
    populates rather than silently no-opping.
    """
    national = (
        await db.execute(
            select(User).where(User.role == Role.NATIONAL_MANAGER).order_by(User.id)
        )
    ).scalars().first()
    if national is not None:
        return national
    return (await db.execute(select(User).order_by(User.id))).scalars().first()


async def _pick_equipment(
    db: AsyncSession, branch_id: int, system: BuildingSystem, parameter: str
) -> int | None:
    """The lowest-id equipment in `branch_id` of `system` that carries a
    `parameter` monitoring point, or None if the branch has none."""
    stmt = (
        select(Equipment.id)
        .join(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
        .where(
            Equipment.branch_id == branch_id,
            Equipment.system == system,
            MonitoringPoint.parameter == parameter,
        )
        .order_by(Equipment.id)
        .limit(1)
    )
    return (await db.execute(stmt)).scalars().first()


async def _emit_scenario_readings(
    db: AsyncSession,
    equipment_ids: list[int],
    runs_by_equipment: RunsByEquipment,
    tick_times: list[datetime],
    *,
    seed: int,
) -> None:
    """Write one Reading per (monitoring point of each scenario equipment, tick
    time), composing the storyline overlay on top of the healthy signal exactly
    as `app.simulator.tick.run_tick` does — just scoped to the scenario
    equipment instead of the whole fleet.

    Emitting every point of the equipment (not only the curve-driven one) keeps
    compound rules honest: e.g. the panel's l1/l2/l3 points all get readings so
    `phase_imbalance` can compute a spread, and the comms room's humidity point
    breaches alongside its temperature. `scenario_value` elevates only the
    parameters the storyline's curve actually drives; every other point gets
    its plain healthy value.
    """
    point_rows = (
        await db.execute(
            select(
                MonitoringPoint.id,
                MonitoringPoint.parameter,
                MonitoringPoint.nominal,
                Equipment.id,
                Equipment.baseline,
            )
            .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
            .where(
                Equipment.id.in_(equipment_ids),
                # only the simulator's own points (ingestion spec §5)
                MonitoringPoint.source == PointSource.SIM.value,
            )
        )
    ).all()

    # Collision-safe: the live simulator may already have written a reading at
    # (ts, point_id) for these recent tick_times (a re-seed onto an existing
    # DB — the demo reset keeps `readings` for history). ON CONFLICT DO UPDATE
    # so the scenario's ELEVATED value overwrites the sim's normal one (plain
    # DO NOTHING would keep the normal value and the storyline wouldn't trip).
    values = [
        {"ts": now, "point_id": point_id, "value": scenario_value(
            equipment_id, parameter,
            value_at(point_id, parameter, nominal, now, seed),
            nominal, now, runs_by_equipment, equipment_baseline=baseline,
        ), "quality": 0}
        for now in tick_times
        for point_id, parameter, nominal, equipment_id, baseline in point_rows
    ]
    if values:
        stmt = pg_insert(Reading).values(values)
        stmt = stmt.on_conflict_do_update(
            index_elements=["ts", "point_id"],
            set_={"value": stmt.excluded.value, "quality": stmt.excluded.quality},
        )
        await db.execute(stmt)
    await db.commit()


async def autopopulate_demo(db: AsyncSession) -> int:
    """Populate the fleet with the curated demo scenario set; return the count
    triggered.

    Config-gated (`settings.demo_autopopulate`) and idempotent
    (`_already_populated`). Returns 0 without side effects when disabled,
    already populated, or the fleet has no branches/users to populate against.
    See the module docstring for the full flow.
    """
    if not settings.demo_autopopulate:
        return 0
    if await _already_populated(db):
        return 0

    actor = await _resolve_actor(db)
    if actor is None:
        logger.info("demo autopopulate skipped: no user to attribute scenario runs to")
        return 0

    # Never a branch with any replay/device point (e.g. the public demo's
    # labelled replay branch): its data comes only through ingest, and a demo
    # storyline there would read as that data's finding (ingestion spec §5).
    ingest_branches = (
        select(Equipment.branch_id)
        .join(MonitoringPoint, MonitoringPoint.equipment_id == Equipment.id)
        .where(MonitoringPoint.source != PointSource.SIM.value)
    )
    branches = (
        await db.execute(
            select(Branch.id).where(Branch.id.not_in(ingest_branches)).order_by(Branch.id)
        )
    ).scalars().all()

    # Flatten the plan into per-scenario (storyline, warp) instances, each
    # assigned its own distinct branch by sorted id.
    instances: list[tuple[str, float]] = []
    for storyline_key, count, warp in _PLAN:
        instances.extend((storyline_key, warp) for _ in range(count))
    if len(branches) < len(instances):
        logger.info(
            "demo autopopulate: fleet has %d branches, plan needs %d; populating what fits",
            len(branches),
            len(instances),
        )

    # A single shared window: started_at is _N_TICKS minutes before end_now so
    # every emitted reading (end_now-(_N_TICKS-1)min .. end_now) sits inside the
    # forecaster's [run.started_at, now] fast-path bound.
    end_now = datetime.now(UTC).replace(second=0, microsecond=0)
    started_at = end_now - timedelta(minutes=_N_TICKS)
    tick_times = [end_now - timedelta(minutes=_N_TICKS - 1 - i) for i in range(_N_TICKS)]

    triggered = 0
    equipment_ids: list[int] = []
    for (storyline_key, warp), branch_id in zip(instances, branches, strict=False):
        system, parameter = _STORYLINE_TARGET[storyline_key]
        equipment_id = await _pick_equipment(db, branch_id, system, parameter)
        if equipment_id is None:
            continue
        await demo_service.trigger(
            db,
            storyline_key=storyline_key,
            branch_id=branch_id,
            equipment_id=equipment_id,
            warp_factor=warp,
            created_by=actor.id,
            now=started_at,
        )
        equipment_ids.append(equipment_id)
        triggered += 1

    if triggered == 0:
        return 0

    # Reload the freshly-triggered runs into the overlay's per-equipment shape
    # so `_emit_scenario_readings` composes the same values the live tier would.
    runs_by_equipment: RunsByEquipment = {}
    for run in await demo_service.active_runs(db):
        if run.equipment_id is not None:
            runs_by_equipment[run.equipment_id] = run

    await _emit_scenario_readings(
        db, equipment_ids, runs_by_equipment, tick_times, seed=settings.sim_seed
    )

    # Run the real engine passes once, in the order the scheduler jobs run them,
    # so findings -> alerts -> insight cards all materialize before boot returns.
    rule_outcome = await evaluate_tick(db, now=end_now)
    forecast_outcome = await run_forecast(db, now=end_now)
    alert_outcome = await sync_alerts(db, now=end_now)
    cards = await regenerate_insights(db, now=end_now)

    logger.info(
        "demo autopopulate: triggered=%d scenarios; rule findings opened=%d; "
        "trend findings opened=%d; alerts opened=%d; insight cards=%d",
        triggered,
        rule_outcome.opened,
        forecast_outcome.opened,
        alert_outcome.opened,
        cards,
    )
    return triggered
