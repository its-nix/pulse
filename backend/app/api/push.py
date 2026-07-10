"""Web Push subscription endpoints (Plan 5 Task 7, spec §4.4).

`POST /api/push/subscribe` stores the browser's `PushSubscription.toJSON()`
verbatim on `User.push_subscription` (validated minimally — see
`PushSubscribeIn`). Available to every authenticated role; a user only ever
subscribes themselves (no `user_id` in the body, taken from the session).
Re-subscribing simply overwrites the previous subscription (a browser only
ever has one active subscription per origin at a time, so there is nothing
to reconcile).

`GET /api/push/vapid-key` hands the frontend `settings.vapid_public_key` so
it can call `PushManager.subscribe({applicationServerKey: key})` — an empty
string when VAPID isn't configured, which the frontend must treat as "push
unavailable" (see `app.notify.transport` — sends silently no-op without
keys, so subscribing without a key configured would be pointless but is not
itself rejected here, keeping this endpoint dependency-free of `transport`).
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import settings
from app.core.db import get_db

router = APIRouter(prefix="/api")


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=1)
    auth: str = Field(min_length=1)


class PushSubscribeIn(BaseModel):
    endpoint: str = Field(min_length=1)
    keys: PushKeys

    @field_validator("endpoint")
    @classmethod
    def _endpoint_is_url(cls, v: str) -> str:
        if not (v.startswith("https://") or v.startswith("http://")):
            raise ValueError("endpoint must be an http(s) URL")
        return v


class VapidKeyOut(BaseModel):
    key: str


@router.post("/push/subscribe", status_code=204)
async def subscribe(
    body: PushSubscribeIn,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    user.push_subscription = body.model_dump()
    await db.commit()


@router.get("/push/vapid-key", response_model=VapidKeyOut)
async def vapid_key(user: CurrentUser) -> VapidKeyOut:
    return VapidKeyOut(key=settings.vapid_public_key)
