"""Shared API dependencies: current user resolution."""

from typing import Annotated

from fastapi import Cookie, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.models.user import User
from app.services import auth as auth_svc

SESSION_COOKIE = "pdm_session"


async def get_current_user(
    db: Annotated[AsyncSession, Depends(get_db)],
    pdm_session: Annotated[str | None, Cookie()] = None,
) -> User:
    if pdm_session is None:
        raise HTTPException(status_code=401, detail="not_authenticated")
    user = await auth_svc.get_session_user(db, pdm_session)
    if user is None:
        raise HTTPException(status_code=401, detail="not_authenticated")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
