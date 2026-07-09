"""Role-based access control: route guards and region scoping (spec §7.4)."""

from fastapi import Depends, HTTPException

from app.api.deps import get_current_user
from app.models.user import Role, User

_NATIONAL_VISIBILITY = {Role.NATIONAL_MANAGER, Role.EXECUTIVE}


def require_roles(*roles: Role):
    async def _check(user: User = Depends(get_current_user)) -> User:  # noqa: B008 (standard FastAPI DI pattern)
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="forbidden")
        return user

    return Depends(_check)


def region_filter(user: User) -> str | None:
    """None → no region restriction; otherwise restrict queries to this region."""
    if user.role in _NATIONAL_VISIBILITY:
        return None
    return user.region
