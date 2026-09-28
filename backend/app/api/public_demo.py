"""Public demo mode (VISION Phase 0 item 3): one-click visitor login and the
surface guard for a public, synthetic-data instance.

Everything here is inert unless `settings.public_demo` is True (default
False), so the existing tailnet deploy behaves exactly as before.

* `GET /api/public-demo` always answers `{"enabled": bool}` so the frontend
  can decide whether to sign a visitor in automatically.
* `POST /api/public-demo/login` (404 when the mode is off) issues a normal
  `pdm_session` for `settings.public_demo_username`. That account must be an
  active EXECUTIVE: the one role with fleet-wide visibility and no write
  route anywhere in the API (every mutating route is gated to managers or
  technicians via `app.api.rbac.require_roles`). Pointing the setting at any
  other role is refused with 503 rather than handing every anonymous
  visitor that role.
* `PublicDemoGuard` answers 404 for account admin (allowlist, audit) and
  every self-service / third-party identity flow (signup, password reset,
  Google OAuth) while the mode is on — for everyone, including a signed-in
  manager, since a public instance has no real accounts to administer.

Not a hardening layer: the VISION roadmap puts demo hardening on the "Not
now" list beyond keeping the instance free of anything real.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse

from app.api.auth import UserInfo, _cookie_kwargs
from app.api.deps import SESSION_COOKIE
from app.core.config import settings
from app.core.db import get_db
from app.core.ratelimit import limiter
from app.models.audit import AuditLog
from app.models.user import Role, User
from app.services.auth import issue_session

router = APIRouter(prefix="/api/public-demo")

BLOCKED_PREFIXES = (
    "/api/allowlist",
    "/api/audit",
    "/api/auth/signup",
    "/api/auth/password-reset",
    "/api/auth/google",
)


class PublicDemoStatus(BaseModel):
    enabled: bool


@router.get("", response_model=PublicDemoStatus)
async def status() -> PublicDemoStatus:
    return PublicDemoStatus(enabled=settings.public_demo)


@router.post("/login", response_model=UserInfo)
@limiter.limit("30/minute")
async def demo_login(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserInfo:
    if not settings.public_demo:
        raise HTTPException(status_code=404, detail="not_found")
    user = (
        await db.execute(select(User).where(User.username == settings.public_demo_username))
    ).scalar_one_or_none()
    if user is None or not user.is_active or user.role != Role.EXECUTIVE:
        raise HTTPException(status_code=503, detail="public_demo_user_unavailable")
    token = issue_session(db, user)
    db.add(AuditLog(actor=user.username, action="public_demo_login", details={}))
    await db.commit()
    response.set_cookie(SESSION_COOKIE, token, **_cookie_kwargs())
    return UserInfo(username=user.username, display_name=user.display_name,
                    role=user.role.value, region=user.region)


class PublicDemoGuard(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if settings.public_demo and request.url.path.startswith(BLOCKED_PREFIXES):
            return JSONResponse({"detail": "not_found"}, status_code=404)
        return await call_next(request)
