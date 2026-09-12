"""Read-only surface over the append-only audit log (spec §7.5).

**Why this exists (ICP review, 2026-09-08).** The audit log has been written
since Plan 9 and was never readable by a human. Two of the three buyer personas
asked for the same screen from opposite directions:

* the facilities/operations buyer, because Israeli law puts the maintenance
  obligations on the *owner* and presumes an officer breached their duty when
  the corporation offends — so a retained, exportable record of who was told
  what and when is evidence of diligence, and that is their real use case,
  ahead of prediction accuracy;
* the bank's information-security reviewer, because Bank of Israel Directive
  364 §61.7.1 requires an audit trail carrying "the identity of the accessing
  entity, the source…", §61.7.3 requires it to be access-restricted and
  retained, and §61.7.5 anticipates a contract clause to transmit those log
  files to the bank.

`GET /api/audit` answers the first; `GET /api/audit/export.csv` answers both —
CSV precisely because the record has to leave this system and land in a
committee pack or the bank's own log store.

**Access.** National-manager only, same gate as the allowlist admin screen
(`require_roles(Role.NATIONAL_MANAGER)` on every route). The log records who
changed a threshold and who muted equipment across the whole fleet, so it is
deliberately NOT region-scoped and therefore must not be reachable by a
regional manager or a technician. The executive read-only role is excluded for
the same reason: it is a dashboard role, not an audit role.

**Read-only, structurally.** This module issues SELECTs only. There is no
update or delete code path here or anywhere else against `audit_log`, which is
the property the tamper-evidence triggers exist to protect.
"""

import csv
import io
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.api.rbac import require_roles
from app.core.db import get_db
from app.models.audit import AuditLog
from app.models.user import Role

router = APIRouter(prefix="/api")

_NATIONAL_ONLY = require_roles(Role.NATIONAL_MANAGER)

# The list endpoint's page size. Bounded so a national manager cannot ask for
# an unbounded page; the CSV export has its own, larger cap.
_DEFAULT_LIMIT = 100
_MAX_LIMIT = 500

# The export's row ceiling. Generous enough for a quarterly committee pack
# (the log grows by tens of rows a day at demo scale, not thousands), low
# enough that the whole response is built in memory without a streaming query.
_EXPORT_MAX_ROWS = 10_000


class AuditEntryOut(BaseModel):
    """One audit row. `actor` is null for system-originated actions (the
    scheduler closing an alert, the seeder provisioning a user) — that is a
    real distinction the UI must show rather than blank out, because "nobody
    did this, the system did" is itself an audit answer."""

    id: int
    ts: datetime
    actor: str | None
    action: str
    entity: str | None
    details: dict[str, Any]


class AuditListOut(BaseModel):
    entries: list[AuditEntryOut]
    # Total matching rows, so the UI can say "showing 100 of 4,213" rather
    # than silently truncating — a truncated audit view that does not admit it
    # is worse than no audit view.
    total: int
    limit: int
    offset: int


def _filtered_stmt(action: str | None, actor: str | None):
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if actor:
        stmt = stmt.where(AuditLog.actor == actor)
    return stmt


@router.get("/audit", response_model=AuditListOut, dependencies=[_NATIONAL_ONLY])
async def list_audit(
    db: Annotated[AsyncSession, Depends(get_db)],
    action: Annotated[str | None, Query()] = None,
    actor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=_MAX_LIMIT)] = _DEFAULT_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditListOut:
    """Newest-first page of the audit log, optionally filtered by action or
    actor. Ordered by `id` descending rather than `ts` because `ts` carries a
    server default at second resolution and several rows can share it — `id`
    is the only strictly monotonic ordering the table has, so paging on it
    cannot skip or repeat a row between requests.
    """
    base = _filtered_stmt(action, actor)

    total = (await db.execute(select(func.count()).select_from(base.subquery()))).scalar_one()

    rows = (
        (await db.execute(base.order_by(AuditLog.id.desc()).limit(limit).offset(offset)))
        .scalars()
        .all()
    )

    return AuditListOut(
        entries=[
            AuditEntryOut(
                id=r.id,
                ts=r.ts,
                actor=r.actor,
                action=r.action,
                entity=r.entity,
                details=r.details or {},
            )
            for r in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/audit/actions", response_model=list[str], dependencies=[_NATIONAL_ONLY])
async def list_audit_actions(db: Annotated[AsyncSession, Depends(get_db)]) -> list[str]:
    """The distinct `action` values present, so the UI's filter offers only
    values that actually exist rather than a hardcoded list that drifts as new
    audited actions are added."""
    rows = (await db.execute(select(AuditLog.action).distinct())).scalars().all()
    return sorted(rows)


@router.get("/audit/export.csv", dependencies=[_NATIONAL_ONLY])
async def export_audit_csv(
    db: Annotated[AsyncSession, Depends(get_db)],
    user: CurrentUser,
    action: Annotated[str | None, Query()] = None,
    actor: Annotated[str | None, Query()] = None,
) -> StreamingResponse:
    """The same filtered view as `GET /api/audit`, as CSV, for handing to an
    audit committee or loading into the bank's own log store.

    UTF-8 **with a BOM**: the audit trail is Hebrew-adjacent (entity labels and
    detail values carry Hebrew), and Excel on Windows — which is what a bank
    committee pack is assembled in — renders a BOM-less UTF-8 CSV as mojibake.
    The BOM is the difference between a file that works and a file that gets
    mailed back.

    Exporting is itself an audited act in principle; it is deliberately NOT
    written to `audit_log` here, because this module is read-only by design
    (see the module docstring) and a GET that writes would make the export
    endpoint a mutation. If export logging is wanted later it belongs in a
    separate writer, not in this file.
    """
    rows = (
        (
            await db.execute(
                _filtered_stmt(action, actor).order_by(AuditLog.id.desc()).limit(_EXPORT_MAX_ROWS)
            )
        )
        .scalars()
        .all()
    )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "timestamp_utc", "actor", "action", "entity", "details"])
    for r in rows:
        writer.writerow(
            [
                r.id,
                r.ts.astimezone(UTC).isoformat() if r.ts else "",
                r.actor or "",
                r.action,
                r.entity or "",
                # The whole details blob as one JSON-ish cell rather than
                # exploded columns: the keys differ per action, so exploding
                # would give a sparse matrix that changes shape whenever a new
                # audited action lands.
                str(r.details or {}),
            ]
        )

    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M")
    filename = f"pulse-audit-{stamp}.csv"
    body = "﻿" + buf.getvalue()

    return StreamingResponse(
        iter([body]),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            # Names the requester inside the artifact's own transport, so a
            # file found later can be traced to the person who pulled it.
            "X-Exported-By": user.username,
        },
    )
