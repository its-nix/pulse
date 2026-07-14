"""Approved-email allowlist admin API (Plan 11 Task 4, spec Track B).

National-manager-only end to end (`require_roles(Role.NATIONAL_MANAGER)` on
every route, matching `app.api.thresholds`/`app.api.alerts.list_outbox`'s
national-only convention — a single global admin surface, not a per-branch
one). `GET /api/allowlist` lists every entry (active + revoked, newest
first). `POST /api/allowlist` creates a new active entry. `DELETE
/api/allowlist/{id}` revokes one.

**Region-per-role rule (corrected — a prior version of this module got this
wrong for `TECHNICIAN`, see below):** `REGIONAL_MANAGER` **and**
`TECHNICIAN` entries MUST carry a `region` (422 `region_required` if
missing/empty). `app.api.rbac.region_filter` scopes BOTH roles by
`User.region` — a technician is not scoped by their *assigned work*, they
are scoped exactly like a regional manager, and `region_filter` returns an
always-false predicate (fails CLOSED to zero visible branches, see that
module's own docstring) for any non-national/executive user whose `region`
is `None`. `app.seed.py`'s `_REGIONAL_ROLES` set and
`app.notify.engine._recipients_for` (which targets technicians by
`User.region == region` for CRITICAL alerts) already assume every
technician carries a region; provisioning one with no region via this API
previously produced a technician who could see nothing and would never be
notified of anything — a silent, blind account, not merely "sees
everything" (which would at least be safe, if useless). `NATIONAL_MANAGER`
/ `EXECUTIVE` entries MUST NOT carry a region (422
`region_not_allowed_for_role` if provided): both already see the whole
fleet (`_NATIONAL_VISIBILITY` in `app.api.rbac`), so a region would be
meaningless. A `region`, when required, must also be one of the actual
`app.models.fleet.Region` enum values (not an arbitrary string) — otherwise
a JIT-provisioned regional/technician user's `region_filter` would never
match any `Branch.region` and the user would silently see nothing, which is
a worse failure mode than a clear 422 at allowlist-creation time.

**Revoke idempotency (documented judgment call): DELETE on an
already-revoked entry returns 409, not a silent 200 no-op.** This mirrors
the POST dup-active-entry 409 below — both are "the row's active/inactive
state doesn't allow this transition" conflicts, not not-found (404, wrong
id) or success (200, a real transition happened). A caller that retries a
revoke against a stale row should learn nothing changed, rather than assume
a second audit row / a second session-kill sweep just ran for no reason.

**Revoke-session mapping (the "kill that email's active sessions" step):**
`User` has no `email` column (only `username`, and a JIT-provisioned
google user's `username` is derived from the email's *local part*,
disambiguated against collisions — see `app.api.oauth`'s module docstring
"Account-linking rule" — so it is NOT reliably reversible back to the
original email). Instead of reconstructing that mapping, this module reuses
the mapping Task 3 already recorded durably: every successful Google login
writes `AuditLog(action="oauth_login", details={"email": <normalized>,
"user_id": <int>})` (`app.api.oauth.google_callback`). Revoking an entry
queries `AuditLog` for `action="oauth_login"` rows whose `details["email"]`
equals this entry's (already-normalized) email, collects the distinct
`user_id`s that were EVER provisioned/logged-in under that email, and
revokes (soft, `revoked_at`-set — same mechanism `app.services.auth.logout`
uses, not a hard delete) any of THEIR still-active `AuthSession` rows. This
is exact (no username-guessing) because it is built from the same audit
trail every write path in this codebase is already required to produce
(spec §7.5), and it naturally covers the (defensive, should-not-happen)
case of a `google_sub` re-link touching more than one row — every login
under this email, regardless of which `User.id` it landed on, gets its
sessions killed.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.api.rbac import require_roles
from app.core.db import get_db
from app.models.approved_email import ApprovedEmail, normalize_email
from app.models.audit import AuditLog
from app.models.fleet import Region
from app.models.user import AuthSession, Role, User

router = APIRouter(prefix="/api")

_NATIONAL_ONLY = require_roles(Role.NATIONAL_MANAGER)

# Basic RFC-ish shape check ("local@domain.tld") — deliberately not a full
# RFC 5322 grammar (this project has no `email-validator` dependency; adding
# one is out of this task's scope), just enough to reject obviously-invalid
# input at the admin API boundary. Real deliverability is never checked
# here — that's what Google's `email_verified` claim (Task 2/3) is for.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_ROLE_LABELS_HE: dict[Role, str] = {
    Role.NATIONAL_MANAGER: "מנהל ארצי",
    Role.REGIONAL_MANAGER: "מנהל אזורי",
    Role.TECHNICIAN: "טכנאי",
    Role.EXECUTIVE: "הנהלה",
}

_VALID_REGIONS = {r.value for r in Region}


class AllowlistOut(BaseModel):
    id: int
    email: str
    role: Role
    role_label_he: str
    region: str | None
    added_by_username: str | None
    added_at: datetime
    revoked_at: datetime | None
    active: bool


class AllowlistCreateIn(BaseModel):
    email: str
    role: Role
    region: str | None = None


def _out(row: ApprovedEmail, added_by_username: str | None) -> AllowlistOut:
    return AllowlistOut(
        id=row.id,
        email=row.email,
        role=row.role,
        role_label_he=_ROLE_LABELS_HE[row.role],
        region=row.region,
        added_by_username=added_by_username,
        added_at=row.added_at,
        revoked_at=row.revoked_at,
        active=row.active,
    )


async def _added_by_username(db: AsyncSession, added_by_id: int | None) -> str | None:
    if added_by_id is None:
        return None
    added_by = await db.get(User, added_by_id)
    return added_by.username if added_by is not None else None


# Both roles `app.api.rbac.region_filter` scopes by `User.region` — see the
# module docstring's "Region-per-role rule" for why `TECHNICIAN` belongs here
# too, not just `REGIONAL_MANAGER`.
_REGION_REQUIRED_ROLES = {Role.REGIONAL_MANAGER, Role.TECHNICIAN}


def _validate_region_rule(role: Role, region: str | None) -> None:
    if role in _REGION_REQUIRED_ROLES:
        if not region:
            raise HTTPException(status_code=422, detail="region_required")
        if region not in _VALID_REGIONS:
            raise HTTPException(status_code=422, detail="invalid_region")
    elif region is not None:
        raise HTTPException(status_code=422, detail="region_not_allowed_for_role")


@router.get("/allowlist", response_model=list[AllowlistOut], dependencies=[_NATIONAL_ONLY])
async def list_allowlist(db: Annotated[AsyncSession, Depends(get_db)]) -> list[AllowlistOut]:
    stmt = (
        select(ApprovedEmail, User.username)
        .outerjoin(User, ApprovedEmail.added_by == User.id)
        .order_by(ApprovedEmail.added_at.desc())
    )
    rows = (await db.execute(stmt)).all()
    return [_out(row, username) for row, username in rows]


@router.post(
    "/allowlist", response_model=AllowlistOut, status_code=201, dependencies=[_NATIONAL_ONLY]
)
async def add_allowlist_entry(
    body: AllowlistCreateIn,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AllowlistOut:
    if not _EMAIL_RE.match(body.email.strip()):
        raise HTTPException(status_code=422, detail="invalid_email")

    _validate_region_rule(body.role, body.region)

    email = normalize_email(body.email)
    # `ApprovedEmail.email` carries a DB-level UNIQUE constraint across ALL
    # rows (T1's model — active or revoked alike), so a previously-revoked
    # email can never simply get a second INSERTed row: that would 500 on
    # the unique-index violation, not cleanly 409. "409 if an ACTIVE entry
    # already exists" (brief) therefore implies the *other* case — a
    # revoked row for this email — is reactivated in place (role/region/
    # added_by/added_at updated to the new grant, `revoked_at` cleared)
    # rather than inserted fresh. Only a currently-ACTIVE row is a conflict.
    existing = (
        await db.execute(select(ApprovedEmail).where(ApprovedEmail.email == email))
    ).scalar_one_or_none()
    if existing is not None and existing.active:
        raise HTTPException(status_code=409, detail="already_allowlisted")

    reactivated = existing is not None
    # Capture the grant this reactivation overwrites BEFORE mutating it, so
    # the audit row below can record before->after in one place (LOW fix:
    # previously only the new grant was recorded, leaving the prior
    # role/region reconstructable only by digging up the entry's earlier
    # allowlist_added/allowlist_revoked rows).
    previous_role = existing.role.value if existing is not None else None
    previous_region = existing.region if existing is not None else None
    if existing is not None:
        entry = existing
        entry.role = body.role
        entry.region = body.region
        entry.added_by = user.id
        entry.added_at = datetime.now(UTC)
        entry.revoked_at = None
    else:
        entry = ApprovedEmail(email=email, role=body.role, region=body.region, added_by=user.id)
        db.add(entry)
    await db.flush()

    details: dict[str, object] = {
        "id": entry.id,
        "email": email,
        "role": body.role.value,
        "region": body.region,
        "reactivated": reactivated,
    }
    if reactivated:
        details["previous_role"] = previous_role
        details["previous_region"] = previous_region
    db.add(
        AuditLog(
            actor=user.username,
            action="allowlist_added",
            entity="approved_email",
            details=details,
        )
    )
    await db.commit()
    await db.refresh(entry)  # `added_at` is server-generated (see thresholds.py's same pattern)
    return _out(entry, user.username)


@router.delete("/allowlist/{entry_id}", response_model=AllowlistOut, dependencies=[_NATIONAL_ONLY])
async def revoke_allowlist_entry(
    entry_id: int,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AllowlistOut:
    entry = await db.get(ApprovedEmail, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="not_found")
    if entry.revoked_at is not None:
        # Documented decision (see module docstring): already-revoked is a
        # conflict, not a silent no-op success.
        raise HTTPException(status_code=409, detail="already_revoked")

    now = datetime.now(UTC)
    entry.revoked_at = now

    db.add(
        AuditLog(
            actor=user.username,
            action="allowlist_revoked",
            entity="approved_email",
            details={
                "id": entry.id,
                "email": entry.email,
                "role": entry.role.value,
                "region": entry.region,
            },
        )
    )

    # Kill active sessions for every user this email ever logged into via
    # Google (see module docstring "Revoke-session mapping").
    user_id_rows = (
        await db.execute(
            select(AuditLog.details["user_id"].astext).where(
                AuditLog.action == "oauth_login",
                AuditLog.details["email"].astext == entry.email,
            )
        )
    ).scalars().all()
    user_ids = {int(uid) for uid in user_id_rows if uid is not None}
    if user_ids:
        await db.execute(
            update(AuthSession)
            .where(AuthSession.user_id.in_(user_ids), AuthSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )

    await db.commit()
    await db.refresh(entry)
    added_by_username = await _added_by_username(db, entry.added_by)
    return _out(entry, added_by_username)
