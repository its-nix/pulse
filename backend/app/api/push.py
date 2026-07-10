"""Web Push subscription endpoints (Plan 5 Task 7, spec §4.4).

`POST /api/push/subscribe` stores the browser's `PushSubscription.toJSON()`
verbatim on `User.push_subscription` (validated minimally — see
`PushSubscribeIn`). Available to every authenticated role; a user only ever
subscribes themselves (no `user_id` in the body, taken from the session).
Re-subscribing simply overwrites the previous subscription (a browser only
ever has one active subscription per origin at a time, so there is nothing
to reconcile).

Push hardening (Plan 6 Task 5, Global Constraints P5 mandate 6 — "push
hardening: https-only endpoints, 4KB payload cap"):
  * `endpoint` must be `https://` — `http://` is rejected with 422. Real
    browser Push services (`fcm.googleapis.com`, `updates.push.services.
    mozilla.com`, ...) are always https; an http endpoint can only be a
    malformed/malicious payload, never a legitimate subscription, so this is
    a strict tightening of the old Task 7 validator (which accepted either
    scheme) rather than a behavior change any real client can hit.
  * the full request body, serialized, is capped at 4KB (`_MAX_SUBSCRIPTION_BYTES`)
    — a real `PushSubscription.toJSON()` is a few hundred bytes; 4KB is
    generous headroom while still bounding what gets stored on `User.
    push_subscription` (an unbounded JSONB column) against an abusive or
    buggy caller.

`GET /api/push/vapid-key` hands the frontend `settings.vapid_public_key` so
it can call `PushManager.subscribe({applicationServerKey: key})` — an empty
string when VAPID isn't configured, which the frontend must treat as "push
unavailable" (see `app.notify.transport` — sends silently no-op without
keys, so subscribing without a key configured would be pointless but is not
itself rejected here, keeping this endpoint dependency-free of `transport`).
"""

import json
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import settings
from app.core.db import get_db

router = APIRouter(prefix="/api")

_MAX_SUBSCRIPTION_BYTES = 4096


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=1)
    auth: str = Field(min_length=1)


class PushSubscribeIn(BaseModel):
    endpoint: str = Field(min_length=1)
    keys: PushKeys

    @field_validator("endpoint")
    @classmethod
    def _endpoint_is_https(cls, v: str) -> str:
        if not v.startswith("https://"):
            raise ValueError("endpoint must be an https:// URL")
        return v

    @model_validator(mode="after")
    def _payload_size_cap(self) -> "PushSubscribeIn":
        size = len(json.dumps(self.model_dump(), ensure_ascii=False).encode("utf-8"))
        if size > _MAX_SUBSCRIPTION_BYTES:
            raise ValueError(f"subscription payload exceeds {_MAX_SUBSCRIPTION_BYTES} bytes")
        return self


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
async def vapid_key() -> VapidKeyOut:
    return VapidKeyOut(key=settings.vapid_public_key)
