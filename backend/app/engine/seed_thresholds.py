"""Seed §9.2 default alert thresholds (parameter-level, equipment_id NULL).

Runnable as `python -m app.engine.seed_thresholds`. Idempotent: only inserts
rows for parameters that don't already have a default row.

Values are seeded verbatim from PRD §9.2 / Plan 5 Global Constraints, keyed
by the frozen parameter strings in `app.simulator.catalog.PARAMS` where a
direct signal exists. Two rows are synthetic (not raw catalog parameters)
because they encode compound/derived rules the evaluator reads by name:
- `phase_imbalance`: max-min spread among phase_load_l1..l3 > 20% -> warning.
- `flood`: keyed on the catalog's `flood` parameter but carries no
  warning/critical floats — any value above 0 is immediate critical.

Note: PRD prose calls the THD parameter "thd_pct", but the frozen catalog
key (ground truth, see app/simulator/catalog.py) is `thd`. This seeder uses
the catalog key.
"""

import asyncio
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.threshold import ThresholdConfig


@dataclass(frozen=True)
class ThresholdSeed:
    parameter: str
    warning: float | None
    critical: float | None
    extra: dict[str, Any] = field(default_factory=dict)


DEFAULT_THRESHOLDS: list[ThresholdSeed] = [
    ThresholdSeed("vibration_rms", 4.5, 7.1),
    ThresholdSeed("phase_load_l1", 85.0, 95.0),
    ThresholdSeed("phase_load_l2", 85.0, 95.0),
    ThresholdSeed("phase_load_l3", 85.0, 95.0),
    ThresholdSeed("phase_imbalance", None, None, {"imbalance_pct": 20}),
    ThresholdSeed("thd", 5.0, 8.0),
    ThresholdSeed("panel_temp", 60.0, 75.0),
    ThresholdSeed(
        "ups_impedance", None, None, {"baseline_warn_pct": 15, "baseline_crit_pct": 25}
    ),
    ThresholdSeed("ups_battery_temp", 35.0, 38.0),
    ThresholdSeed("comms_humidity", 65.0, 75.0),
    ThresholdSeed("flood", None, None, {"immediate_critical_above": 0}),
    ThresholdSeed("comms_temp", 27.0, 32.0),
    ThresholdSeed("hvac_runtime", None, None, {"off_hours_max_h": 1}),
]


async def seed_defaults(db: AsyncSession, *, commit: bool = True) -> int:
    """Insert missing default (equipment_id NULL) threshold rows. Returns rows inserted.

    `commit=False` lets a caller fold this insert into a larger transaction
    it already controls, so a delete-then-reseed pair (e.g.
    `app.api.demo.perform_reset`'s global threshold restore) commits ONCE,
    atomically -- the insert-if-missing `existing_stmt` query below still
    sees the caller's just-executed-but-uncommitted delete within the same
    transaction/session (ordinary read-your-own-writes), so the "insert
    missing" logic is correct either way. Every other caller (`seed_if_empty`,
    this module's own `python -m` entrypoint) wants the default,
    self-committing behavior and should not pass this.
    """
    existing_stmt = select(ThresholdConfig.parameter).where(ThresholdConfig.equipment_id.is_(None))
    existing = (await db.execute(existing_stmt)).scalars().all()
    existing_params = set(existing)

    inserted = 0
    for seed in DEFAULT_THRESHOLDS:
        if seed.parameter in existing_params:
            continue
        db.add(
            ThresholdConfig(
                parameter=seed.parameter,
                equipment_id=None,
                warning=seed.warning,
                critical=seed.critical,
                extra=dict(seed.extra),
                updated_by="system:seed",
            )
        )
        inserted += 1

    if commit:
        await db.commit()
    return inserted


async def seed_if_empty(db: AsyncSession) -> int:
    """Startup safety net (Plan 5 final review F3).

    A skipped runbook step (deploy/README step 8) leaves `threshold_configs`
    completely empty, in which case the rule evaluator has nothing to
    compare readings against and silently produces zero findings/alerts
    forever — the worst possible failure mode for a client demo, since
    nothing errors or logs a warning on its own. Guard: only seed when the
    table has *zero* rows at all (not just zero default rows), so this is a
    strict no-op the moment any row exists — including a partially-tuned
    table — and never overwrites a manager's tuned values. Returns the
    number of rows inserted (0 if the table was already non-empty).
    """
    count = (await db.execute(select(func.count()).select_from(ThresholdConfig))).scalar_one()
    if count > 0:
        return 0
    return await seed_defaults(db)


async def _main() -> None:
    from app.core.db import SessionLocal

    async with SessionLocal() as db:
        inserted = await seed_defaults(db)
        print(f"Threshold defaults inserted: {inserted}")


if __name__ == "__main__":
    asyncio.run(_main())
