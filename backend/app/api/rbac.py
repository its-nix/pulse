"""Role-based access control: route guards and region scoping (spec §7.4)."""

from fastapi import Depends, HTTPException
from sqlalchemy import ColumnElement, false

from app.api.deps import get_current_user
from app.models.fleet import Branch
from app.models.user import Role, User

_NATIONAL_VISIBILITY = {Role.NATIONAL_MANAGER, Role.EXECUTIVE}


def require_roles(*roles: Role):
    async def _check(user: User = Depends(get_current_user)) -> User:  # noqa: B008 (standard FastAPI DI pattern)
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="forbidden")
        return user

    return Depends(_check)


def region_filter(user: User) -> ColumnElement[bool] | None:
    """`None` → no region restriction (national_manager/executive see the
    whole fleet). Otherwise returns a SQLAlchemy predicate every caller ANDs
    onto its `Branch`-joined query via `.where(scope)`.

    P3 guardrail (Plan 9 Task 2a): a non-national/executive role is SUPPOSED
    to always carry a region, but if one somehow doesn't (bad seed data, a
    bug elsewhere), this must fail CLOSED — an always-false predicate that
    matches zero rows — never fall through to "no restriction", which would
    silently widen a regional/technician user's scope to the entire fleet.
    """
    if user.role in _NATIONAL_VISIBILITY:
        return None
    if user.region is None:
        return false()
    return Branch.region == user.region
