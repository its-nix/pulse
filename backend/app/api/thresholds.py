"""Threshold-management API (PRD §9.2 "tunable per-equipment by national
manager; changes audited"; Plan 6 Task 3 / P5 final-review mandate 7).

National-only end to end (`require_roles(Role.NATIONAL_MANAGER)` on every
route — no region scoping, matching `app.api.alerts.list_outbox`'s
national-only convention, since thresholds are a single global config
surface, not a per-branch one).

`GET /api/thresholds` lists every row (defaults + overrides). `PATCH
/api/thresholds/{parameter}` partially updates the DEFAULT row
(`equipment_id IS NULL`) — **fleet-wide blast radius: this affects every
piece of equipment without its own override, see that route's own
docstring for the full warning** — only fields present in the request body change
(`model_dump(exclude_unset=True)`), so omitting a field leaves it untouched
while explicitly sending `null` clears it. `PUT
/api/thresholds/{parameter}/equipment/{equipment_id}` is a full-replace
upsert of the OVERRIDE row for that (parameter, equipment) pair — standard
PUT idempotency: the three value fields (`warning`/`critical`/`extra`) are
always set to exactly what the body says (missing -> `None`/`{}`), not
merged onto whatever existed before; this is a deliberate PATCH-vs-PUT
semantic split (documented judgment call, brief only said "same body" for
the request shape, not the merge semantics). `DELETE .../equipment/{id}`
removes the override row.

Every write (PATCH/PUT/DELETE) records an `AuditLog` with `before`/`after`
threshold values in `details`.

Engine pickup: `app.engine.rules.effective_thresholds` loads every
`ThresholdConfig` row fresh on each `evaluate_tick` call (no caching — see
that module's `ThresholdMap` docstring), so a tuned value here is live on
the very next tick/forecast cycle with no extra invalidation step. Verified
by `tests/test_thresholds_api.py::test_engine_picks_up_tuned_threshold_next_tick`.
"""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.api.rbac import require_roles
from app.core.db import get_db
from app.models.audit import AuditLog
from app.models.fleet import Equipment
from app.models.threshold import ThresholdConfig
from app.models.user import Role

router = APIRouter(prefix="/api")

_NATIONAL_ONLY = require_roles(Role.NATIONAL_MANAGER)


class ThresholdOut(BaseModel):
    id: int
    parameter: str
    equipment_id: int | None
    equipment_label: str | None
    warning: float | None
    critical: float | None
    extra: dict[str, Any]
    updated_by: str | None
    updated_at: datetime


class ThresholdWriteIn(BaseModel):
    warning: float | None = None
    critical: float | None = None
    extra: dict[str, Any] | None = None


def _threshold_out(row: ThresholdConfig, equipment_label: str | None) -> ThresholdOut:
    return ThresholdOut(
        id=row.id,
        parameter=row.parameter,
        equipment_id=row.equipment_id,
        equipment_label=equipment_label,
        warning=row.warning,
        critical=row.critical,
        extra=row.extra or {},
        updated_by=row.updated_by,
        updated_at=row.updated_at,
    )


def _validate_range(warning: float | None, critical: float | None) -> None:
    if warning is not None and critical is not None and not (warning < critical):
        raise HTTPException(status_code=422, detail="warning_must_be_less_than_critical")


def _snapshot(row: ThresholdConfig) -> dict[str, Any]:
    return {"warning": row.warning, "critical": row.critical, "extra": row.extra}


@router.get("/thresholds", response_model=list[ThresholdOut], dependencies=[_NATIONAL_ONLY])
async def list_thresholds(db: Annotated[AsyncSession, Depends(get_db)]) -> list[ThresholdOut]:
    stmt = (
        select(ThresholdConfig, Equipment.label)
        .outerjoin(Equipment, ThresholdConfig.equipment_id == Equipment.id)
        .order_by(ThresholdConfig.parameter, ThresholdConfig.equipment_id)
    )
    rows = (await db.execute(stmt)).all()
    return [_threshold_out(row, label) for row, label in rows]


@router.patch(
    "/thresholds/{parameter}", response_model=ThresholdOut, dependencies=[_NATIONAL_ONLY]
)
async def update_default_threshold(
    parameter: str,
    body: ThresholdWriteIn,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ThresholdOut:
    """**⚠ FLEET-WIDE BLAST RADIUS (P7 final-review mandate 2 / P8 backlog):**
    this patches the DEFAULT row (`equipment_id IS NULL`) for `parameter` —
    every piece of equipment in the entire fleet that does **not** already
    have its own override (`PUT /api/thresholds/{parameter}/equipment/{id}`)
    picks up the new warning/critical value on its very next
    tick/forecast cycle (`app.engine.rules.effective_thresholds` loads every
    row fresh, no caching). There is no branch/region/equipment scope on
    this route — changing a default here can open or close alerts across
    every branch in the country at once. If the intent is to tune one piece
    of equipment (the common case, e.g. a demo or a genuinely different
    installation), use the scoped path instead:
    `PUT /api/thresholds/{parameter}/equipment/{equipment_id}` — that only
    ever affects the named equipment. Reach for this endpoint only when the
    change is deliberately meant to apply fleet-wide.
    """
    row = (
        await db.execute(
            select(ThresholdConfig).where(
                ThresholdConfig.parameter == parameter, ThresholdConfig.equipment_id.is_(None)
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="unknown_parameter")

    before = _snapshot(row)
    fields = body.model_dump(exclude_unset=True)
    new_warning = fields.get("warning", row.warning)
    new_critical = fields.get("critical", row.critical)
    _validate_range(new_warning, new_critical)

    if "warning" in fields:
        row.warning = fields["warning"]
    if "critical" in fields:
        row.critical = fields["critical"]
    if "extra" in fields:
        row.extra = fields["extra"] or {}
    row.updated_by = user.username

    db.add(
        AuditLog(
            actor=user.username,
            action="threshold_updated",
            entity="threshold_config",
            details={
                "parameter": parameter,
                "equipment_id": None,
                "before": before,
                "after": _snapshot(row),
            },
        )
    )
    await db.commit()
    # `updated_at` has `onupdate=func.now()` (server-generated) — SQLAlchemy
    # expires that attribute after an UPDATE flush regardless of
    # `expire_on_commit`, and a later synchronous attribute access outside an
    # awaited ORM call raises `MissingGreenlet`. Explicit refresh reloads it
    # inside this awaited call, in the correct async context.
    await db.refresh(row)
    return _threshold_out(row, None)


@router.put(
    "/thresholds/{parameter}/equipment/{equipment_id}",
    response_model=ThresholdOut,
    dependencies=[_NATIONAL_ONLY],
)
async def upsert_threshold_override(
    parameter: str,
    equipment_id: int,
    body: ThresholdWriteIn,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ThresholdOut:
    equipment = await db.get(Equipment, equipment_id)
    if equipment is None:
        raise HTTPException(status_code=404, detail="equipment_not_found")

    _validate_range(body.warning, body.critical)

    row = (
        await db.execute(
            select(ThresholdConfig).where(
                ThresholdConfig.parameter == parameter,
                ThresholdConfig.equipment_id == equipment_id,
            )
        )
    ).scalar_one_or_none()
    before = _snapshot(row) if row is not None else None

    if row is None:
        row = ThresholdConfig(
            parameter=parameter,
            equipment_id=equipment_id,
            warning=body.warning,
            critical=body.critical,
            extra=body.extra or {},
            updated_by=user.username,
        )
        db.add(row)
    else:
        row.warning = body.warning
        row.critical = body.critical
        row.extra = body.extra or {}
        row.updated_by = user.username
    await db.flush()

    db.add(
        AuditLog(
            actor=user.username,
            action="threshold_override_upserted",
            entity="threshold_config",
            details={
                "parameter": parameter,
                "equipment_id": equipment_id,
                "before": before,
                "after": _snapshot(row),
            },
        )
    )
    await db.commit()
    await db.refresh(row)  # see `update_default_threshold`'s comment (onupdate expiry)
    return _threshold_out(row, equipment.label)


@router.delete(
    "/thresholds/{parameter}/equipment/{equipment_id}",
    status_code=204,
    dependencies=[_NATIONAL_ONLY],
)
async def delete_threshold_override(
    parameter: str,
    equipment_id: int,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    row = (
        await db.execute(
            select(ThresholdConfig).where(
                ThresholdConfig.parameter == parameter,
                ThresholdConfig.equipment_id == equipment_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="override_not_found")

    before = _snapshot(row)
    db.add(
        AuditLog(
            actor=user.username,
            action="threshold_override_deleted",
            entity="threshold_config",
            details={
                "parameter": parameter,
                "equipment_id": equipment_id,
                "before": before,
                "after": None,
            },
        )
    )
    await db.delete(row)
    await db.commit()
