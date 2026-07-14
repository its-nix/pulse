"""Scope grammar + region-scoped resolution + breadcrumb (Plan 10 Task 1).

This module is the SINGLE chokepoint every later situation task (verdict,
leaf/aggregate feed, rail, the endpoint itself) goes through to turn a raw
`?scope=` query string into a region-filtered set of branch ids. Every
resolution path here ANDs `region_filter(user)` (`app.api.rbac`) onto its
`Branch`-joined query, mirroring the `_scoped_branch` pattern already used
by `app.api.branch_detail`/`app.api.workplan`/`app.api.alerts` (a single
query with the region predicate baked in, `None` -> identical
`404 {"detail": "not_found"}`, never a distinguishable 403). This module
keeps its own `_scoped_branch` (duplicated, not imported from
`branch_detail.py`) — the same per-module duplication convention
`app.api.workplan`'s docstring documents ("this module doesn't import those
modules' private helpers").

**Anti-leak invariants (binding, Codex-reviewed):**
  - A regional manager's `branch:<id>`/`equipment:<id>` outside their region
    gets the IDENTICAL 404 as a nonexistent id (single query, `None` -> 404;
    never a second query that could produce a distinguishable 403).
  - `region:<name>` existence (against `app.models.fleet.Region`'s value
    set) is checked BEFORE visibility and is invariant to the caller's role
    — a bogus region string 404s for every role alike. A REAL region the
    caller cannot see (or that genuinely has no branches) returns an empty
    200 list, never a 404 — existence and visibility are deliberately two
    different questions with two different failure shapes.
  - `region_filter` is ANDed onto every `Branch`-joined query, at every
    level (including `national`) — a null-region non-national user (bad
    seed data / a bug elsewhere) fails CLOSED via `region_filter`'s own
    `false()` predicate, never silently widens to the whole fleet.
"""

import re
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.rbac import region_filter
from app.api.situation_models import CrumbOut, ScopeLevel
from app.models.fleet import Branch, Equipment, Region
from app.models.user import Role, User
from app.models.workorder import Assignee, WorkOrder, WorkOrderStatus

_NATIONAL_CRUMB = CrumbOut(label="תמונת מצב ארצית", scope="national")
_MYWORK_CRUMB = CrumbOut(label="העבודות שלי", scope="mywork")

# Roles that can navigate all the way up to the national crumb — everyone
# else (regional_manager, technician) is scoped below national, so a
# national crumb in their breadcrumb would link somewhere they can't go.
_CAN_SEE_NATIONAL = {Role.NATIONAL_MANAGER, Role.EXECUTIVE}

_VALID_REGIONS = {r.value for r in Region}

# Strict bounded ASCII id: 1-9 digits, no leading zero (so "0"/"007" reject,
# never a bare `.isdigit()`/`int()` pair — that combo accepts non-ASCII
# digit characters `int()` then rejects, and unbounded-length digit strings
# that blow past `int()`'s own digit-count guard or overflow the int4
# `Branch.id`/`Equipment.id` columns at bind time. 9 digits (max 999999999)
# stays safely under int32 max (2147483647).
_ID_RE = re.compile(r"[1-9][0-9]{0,8}")


@dataclass(frozen=True)
class Scope:
    level: ScopeLevel
    region: str | None = None
    branch_id: int | None = None
    equipment_id: int | None = None


def _role_default(user: User) -> Scope:
    """The scope an absent/reset `?scope=` (or a non-technician's `mywork`) resolves to."""
    if user.role in _CAN_SEE_NATIONAL:
        return Scope(level=ScopeLevel.NATIONAL)
    if user.role == Role.REGIONAL_MANAGER:
        return Scope(level=ScopeLevel.REGION, region=user.region)
    return Scope(level=ScopeLevel.MYWORK)


def parse_scope(raw: str | None, user: User) -> Scope:
    """Parse the `?scope=` grammar: `national` | `region:<name>` | `branch:<int>`
    | `equipment:<int>` | `mywork`.

    Existence/visibility of the target (a bogus region, an out-of-scope
    branch) is deliberately NOT checked here — only `resolve_branch_ids`
    touches the DB, so a malformed grammar always 400s and a well-formed but
    nonexistent/out-of-scope target always 404s from the same chokepoint,
    never a 400 that would leak which case applies.
    """
    if not raw:
        return _role_default(user)

    if raw == "national":
        return Scope(level=ScopeLevel.NATIONAL)

    if raw == "mywork":
        if user.role != Role.TECHNICIAN:
            return _role_default(user)
        return Scope(level=ScopeLevel.MYWORK)

    if raw.startswith("region:"):
        region = raw.removeprefix("region:")
        if not region:
            raise HTTPException(status_code=400, detail="bad_scope")
        return Scope(level=ScopeLevel.REGION, region=region)

    if raw.startswith("branch:"):
        rest = raw.removeprefix("branch:")
        if not _ID_RE.fullmatch(rest):
            raise HTTPException(status_code=400, detail="bad_scope")
        return Scope(level=ScopeLevel.BRANCH, branch_id=int(rest))

    if raw.startswith("equipment:"):
        rest = raw.removeprefix("equipment:")
        if not _ID_RE.fullmatch(rest):
            raise HTTPException(status_code=400, detail="bad_scope")
        return Scope(level=ScopeLevel.EQUIPMENT, equipment_id=int(rest))

    raise HTTPException(status_code=400, detail="bad_scope")


async def _scoped_branch(db: AsyncSession, branch_id: int, user: User) -> Branch:
    """Fetch the branch scoped to the caller's region; 404 if missing or out of scope.

    Duplicated from `app.api.branch_detail._scoped_branch` on purpose (see
    module docstring) — identical single-query-then-404 shape, no behavior
    change to that module.
    """
    stmt = select(Branch).where(Branch.id == branch_id)
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(scope)
    branch = (await db.execute(stmt)).scalar_one_or_none()
    if branch is None:
        raise HTTPException(status_code=404, detail="not_found")
    return branch


async def _scoped_equipment_branch_id(db: AsyncSession, equipment_id: int, user: User) -> int:
    """Resolve equipment -> its branch id, region-scoped; 404 for missing/out of scope.

    One query joining Equipment -> Branch with the region predicate baked
    in, mirroring `_scoped_branch` — an out-of-scope equipment id and a
    nonexistent one both fall through the same `None` -> 404 path.
    """
    stmt = (
        select(Branch.id)
        .select_from(Equipment)
        .join(Branch, Equipment.branch_id == Branch.id)
        .where(Equipment.id == equipment_id)
    )
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(scope)
    branch_id = (await db.execute(stmt)).scalar_one_or_none()
    if branch_id is None:
        raise HTTPException(status_code=404, detail="not_found")
    return branch_id


async def _national_branch_ids(db: AsyncSession, user: User) -> list[int]:
    stmt = select(Branch.id)
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(scope)
    return list((await db.execute(stmt)).scalars().all())


async def _region_branch_ids(db: AsyncSession, region_raw: str, user: User) -> list[int]:
    """Branches in `region_raw`, region-scoped.

    `region_raw` existence (against the real `Region` enum) is checked
    FIRST and is the same for every caller — a bogus region string 404s
    regardless of role, so a region's existence never leaks by whether the
    response differs across roles. A real region the caller cannot see (or
    a real, visible region with zero branches) both return an empty 200 —
    those two cases are indistinguishable by design (Global Constraints).
    """
    if region_raw not in _VALID_REGIONS:
        raise HTTPException(status_code=404, detail="not_found")

    stmt = select(Branch.id).where(Branch.region == region_raw)
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(scope)
    return list((await db.execute(stmt)).scalars().all())


async def _mywork_branch_ids(db: AsyncSession, user: User) -> list[int]:
    """Branches with an open WorkOrder assigned to this user, region-scoped.

    "Open" = `status != DONE` (mirrors `app.api.workplan`'s `chips`
    grouping: planned/in_progress are open, done is not — `WorkOrder
    .closed_at` is only ever set alongside `status=DONE`, so the two
    predicates agree). Region-filtered defensively even though a
    technician's own assigned work orders are already implicitly in their
    region in practice — keeps this level consistent with every other
    level's "region_filter is ANDed unconditionally" invariant.
    """
    stmt = (
        select(Branch.id)
        .distinct()
        .select_from(WorkOrder)
        .join(Assignee, WorkOrder.assignee_id == Assignee.id)
        .join(Branch, WorkOrder.branch_id == Branch.id)
        .where(Assignee.user_id == user.id, WorkOrder.status != WorkOrderStatus.DONE)
    )
    scope = region_filter(user)
    if scope is not None:
        stmt = stmt.where(scope)
    return list((await db.execute(stmt)).scalars().all())


async def resolve_branch_ids(db: AsyncSession, scope: Scope, user: User) -> list[int]:
    """The in-scope, region-filtered branch id set for `scope`.

    The single identical-404 chokepoint (Global Constraints): every branch
    a caller can ever see through the situation endpoint passes through one
    of the helpers above, every one of which ANDs `region_filter(user)`.
    """
    if scope.level is ScopeLevel.NATIONAL:
        return await _national_branch_ids(db, user)
    if scope.level is ScopeLevel.REGION:
        if scope.region is None:
            # `_role_default` hands a regional/technician user with bad seed
            # data (`user.region is None`) a `Scope(REGION, region=None)` —
            # fail CLOSED to an empty result here rather than asserting (a
            # crash) or querying with `None` (which would 404 via
            # `_region_branch_ids`'s existence check, a distinguishable
            # signal). Never the whole fleet, never a 500.
            return []
        return await _region_branch_ids(db, scope.region, user)
    if scope.level is ScopeLevel.BRANCH:
        assert scope.branch_id is not None
        branch = await _scoped_branch(db, scope.branch_id, user)
        return [branch.id]
    if scope.level is ScopeLevel.EQUIPMENT:
        assert scope.equipment_id is not None
        branch_id = await _scoped_equipment_branch_id(db, scope.equipment_id, user)
        return [branch_id]
    return await _mywork_branch_ids(db, user)


async def build_breadcrumb(db: AsyncSession, scope: Scope, user: User) -> list[CrumbOut]:
    """The navigation chain for `scope`; the LAST crumb is the current scope.

    National is dropped for a caller who cannot navigate there
    (regional_manager/technician — anyone outside `_CAN_SEE_NATIONAL`), per
    Global Constraints; every other crumb's `scope` is the raw `?scope=`
    value that navigates there.
    """
    can_see_national = user.role in _CAN_SEE_NATIONAL

    if scope.level is ScopeLevel.NATIONAL:
        return [_NATIONAL_CRUMB]

    if scope.level is ScopeLevel.MYWORK:
        return [_MYWORK_CRUMB]

    if scope.level is ScopeLevel.REGION:
        crumbs = [_NATIONAL_CRUMB] if can_see_national else []
        region = scope.region or ""
        crumbs.append(CrumbOut(label=region, scope=f"region:{region}"))
        return crumbs

    if scope.level is ScopeLevel.BRANCH:
        crumbs = [_NATIONAL_CRUMB] if can_see_national else []
        assert scope.branch_id is not None
        # Scoped lookup (not bare `db.get`) — an out-of-region branch id must
        # 404 identically to a nonexistent one, never leak its name/region
        # via the breadcrumb (see module docstring's anti-leak invariants).
        branch = await _scoped_branch(db, scope.branch_id, user)
        crumbs.append(
            CrumbOut(label=branch.region.value, scope=f"region:{branch.region.value}")
        )
        crumbs.append(CrumbOut(label=branch.name, scope=f"branch:{branch.id}"))
        return crumbs

    # ScopeLevel.EQUIPMENT
    crumbs = [_NATIONAL_CRUMB] if can_see_national else []
    assert scope.equipment_id is not None
    # Scoped lookup, same reasoning as the BRANCH case above — resolves and
    # 404s through the exact same region-filtered helpers `resolve_branch_ids`
    # uses, so a breadcrumb never leaks existence/name for out-of-region
    # equipment. `_scoped_equipment_branch_id` having found a branch id means
    # this equipment row exists and is in scope, so the subsequent bare
    # `db.get` for its label is safe.
    branch_id = await _scoped_equipment_branch_id(db, scope.equipment_id, user)
    branch = await _scoped_branch(db, branch_id, user)
    equipment = await db.get(Equipment, scope.equipment_id)
    assert equipment is not None  # just confirmed in-scope above
    crumbs.append(CrumbOut(label=branch.region.value, scope=f"region:{branch.region.value}"))
    crumbs.append(CrumbOut(label=branch.name, scope=f"branch:{branch.id}"))
    crumbs.append(CrumbOut(label=equipment.label, scope=f"equipment:{equipment.id}"))
    return crumbs
