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

from sqlalchemy import select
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


async def seed_defaults(db: AsyncSession) -> int:
    """Insert missing default (equipment_id NULL) threshold rows. Returns rows inserted."""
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

    await db.commit()
    return inserted


async def _main() -> None:
    from app.core.db import SessionLocal

    async with SessionLocal() as db:
        inserted = await seed_defaults(db)
        print(f"Threshold defaults inserted: {inserted}")


if __name__ == "__main__":
    asyncio.run(_main())
