"""Demo scenario runs: time-warped storyline overlays (Plan 7 Task 1, spec §4.1/§4.7/§10).

A `ScenarioRun` row is the persistent handle a presenter's "trigger storyline"
action creates. It is consulted (read-only) by two other tiers that must stay
in lockstep — the simulator tick writer and the live WebSocket streamer
(Plan 7 Task 2's single `app.simulator.overlay.scenario_delta` function) — so
that a chart backed by persisted readings and one backed by the live stream
show the identical elevated value at any instant. This module only owns the
row's lifecycle (`app.demo.service`); it does not touch readings, findings,
alerts, or `Branch.gateway_online` — those effects are Task 2's.

`equipment_id` is nullable specifically for the `gateway_outage` storyline
(spec §10 #7), which degrades an entire branch's connectivity rather than one
piece of equipment — see `app.demo.storylines.STORYLINES["gateway_outage"]`
(`is_outage=True`, `system=None`). Every other storyline always sets it.

`warp_factor` is duplicated onto `equipment.baseline["warp"]` while a run is
ACTIVE/RECOVERING (`app.demo.service.trigger`/`complete_recovery`) — that
JSONB key is the Plan-5 forecaster hook (`app.engine.forecast`'s warp-aware
fit, Plan 7 Task 3) and, per spec §4.1, the thing that keeps time-warp
"internally honest, externally natural": readings are written at real
timestamps, but the curve advances `warp_factor ×` faster than real time
(`app.demo.storylines.curve`'s `simulated_elapsed_s` argument), and any
reader (finding details, audit log, forecaster ETA) can look up the same
factor from either the equipment tag or this row.

`params` is a free-form JSONB bag for storyline-specific trigger flags (e.g.
`comms_cooling`'s `{"flood": true}` variant, spec §10 #4) AND, internally,
`app.demo.service.abort`'s own bookkeeping key `"aborted"` — see that
module's docstring for why `complete_recovery` needs it to pick the final
status (COMPLETED vs ABORTED).
"""

import enum
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, Float, ForeignKey, Index, Integer, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


def _enum_values(e: type[enum.Enum]) -> list[str]:
    return [m.value for m in e]


class ScenarioStatus(enum.StrEnum):
    ACTIVE = "active"
    RECOVERING = "recovering"
    COMPLETED = "completed"
    ABORTED = "aborted"


class ScenarioRun(Base):
    """One trigger-to-recovery lifecycle of a demo storyline (spec §4.7 panel action).

    The partial index below is the "fast overlay lookup" path: Task 2's tick
    writer and live streamer both need, for every (branch, equipment) point
    they're about to emit a reading for, "is there a currently-ACTIVE run
    covering this point?" many times per tick — narrower and far more
    selective than a full-table scan filtered by the (already-indexed)
    `status` column alone. RECOVERING runs are comparatively rare (at most a
    handful concurrently in a demo) and their curve lookup only needs
    `active_runs()`'s ACTIVE+RECOVERING scan, not this hot per-point index.
    """

    __tablename__ = "scenario_runs"
    __table_args__ = (
        Index(
            "ix_scenario_runs_active_lookup",
            "branch_id",
            "equipment_id",
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    storyline: Mapped[str] = mapped_column(String(32), index=True)
    branch_id: Mapped[int] = mapped_column(
        ForeignKey("branches.id", ondelete="CASCADE"), index=True
    )
    equipment_id: Mapped[int | None] = mapped_column(
        ForeignKey("equipment.id", ondelete="CASCADE"), index=True, default=None
    )
    warp_factor: Mapped[float] = mapped_column(Float)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[ScenarioStatus] = mapped_column(
        Enum(ScenarioStatus, name="scenario_status", values_callable=_enum_values),
        default=ScenarioStatus.ACTIVE,
        index=True,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    recovery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
