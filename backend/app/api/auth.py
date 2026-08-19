"""Auth endpoints: login, logout, me."""

from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SESSION_COOKIE, CurrentUser
from app.core.config import settings
from app.core.db import get_db
from app.core.ratelimit import limiter
from app.services import auth as auth_svc

router = APIRouter(prefix="/api")


class LoginRequest(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=128)
    totp_code: str = Field(max_length=8)


class UserInfo(BaseModel):
    username: str
    display_name: str
    role: str
    region: str | None


def _cookie_kwargs() -> dict:
    return {
        "httponly": True,
        "samesite": "strict",
        # Not "dev" OR "test": the pytest suite drives the API over a plain
        # `http://test` ASGI transport (tests/conftest.py's `client`
        # fixture) — a `Secure` cookie there is silently dropped by the
        # client's cookie jar (never resent on subsequent requests), which
        # breaks every test that logs in then makes a follow-up call. Real
        # non-dev/non-test environments are always served over HTTPS
        # (tailscale serve/funnel — see deploy/README.md), so this never
        # weakens the cookie in an environment that actually needs it secure.
        "secure": settings.env not in ("dev", "test"),
        "max_age": settings.session_ttl_minutes * 60,
        "path": "/",
    }


@router.post("/auth/login", response_model=UserInfo)
@limiter.limit("10/minute")
async def login(
    request: Request,
    body: LoginRequest,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserInfo:
    try:
        user, token = await auth_svc.login(
            db, username=body.username, password=body.password, totp_code=body.totp_code
        )
    except auth_svc.LoginError as e:
        status = 423 if e.reason == "locked" else 401
        raise HTTPException(status_code=status, detail=e.reason) from e
    response.set_cookie(SESSION_COOKIE, token, **_cookie_kwargs())
    return UserInfo(username=user.username, display_name=user.display_name,
                    role=user.role.value, region=user.region)


@router.post("/auth/logout", status_code=204)
async def logout(
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    pdm_session: Annotated[str | None, Cookie()] = None,
) -> None:
    if pdm_session:
        await auth_svc.logout(db, pdm_session)
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me", response_model=UserInfo)
async def me(user: CurrentUser) -> UserInfo:
    return UserInfo(username=user.username, display_name=user.display_name,
                    role=user.role.value, region=user.region)
