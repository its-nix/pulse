"""`POST /api/ingest/v1/readings` — the vendor-neutral ingestion endpoint
(ingestion design spec 2026-09-28, §4). `v1` is the contract version: a
breaking change gets `v2`, served side by side until adapters move over.

Status codes an adapter acts on (§4.2):
  * 200 — done; never retry. `rejected` lists per-reading problems to log.
  * 401 — missing/unknown/revoked token (or a source this instance forbids).
  * 413 — body over 1 MB or more than 5,000 readings: split it.
  * 422 — not JSON / contract drift (unknown field, naive `sent_at`, ...).
  * 429 / 503 — retry the same body with backoff; ingest is idempotent.

Gateway tokens are not user sessions: no cookie, no read access, and a
per-token rate limit (keyed on the token's hash, not the client IP, since
several gateways may sit behind one NAT). The body is read raw so the size
cap is enforced before parsing.
"""

import logging
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_db
from app.core.ratelimit import limiter
from app.core.security import hash_token
from app.ingest import service
from app.ingest.schema import MAX_BODY_BYTES, MAX_READINGS, IngestResult, ReadingsBatch

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ingest/v1", tags=["ingest"])


def _now() -> datetime:
    """The server clock; a seam so tests can post at a fixed instant."""
    return datetime.now(UTC)


def _bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, credentials = header.partition(" ")
    if scheme.lower() != "bearer" or not credentials:
        return None
    return credentials.strip()


def _token_rate_key(request: Request) -> str:
    return "ingest:" + hash_token(_bearer(request) or "")


_DB_DOWN = (OperationalError, InterfaceError, OSError, TimeoutError)


def _inline_defs(schema: dict[str, Any]) -> dict[str, Any]:
    """`schema` with pydantic's local `#/$defs/...` refs inlined, so the raw-body
    route can still document its contract in the OpenAPI document."""
    defs = schema.pop("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            ref = node.get("$ref", "")
            if ref.startswith("#/$defs/"):
                return walk(defs[ref.removeprefix("#/$defs/")])
            return {k: walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    result: dict[str, Any] = walk(schema)
    return result


@router.post(
    "/readings",
    response_model=IngestResult,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": _inline_defs(ReadingsBatch.model_json_schema())}
            },
        }
    },
)
@limiter.limit(settings.ingest_rate_limit, key_func=_token_rate_key)
async def ingest_readings(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> IngestResult:
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="body_too_large")

    try:
        token = await service.authenticate(db, _bearer(request))
    except _DB_DOWN:
        logger.exception("ingest: database unavailable during auth")
        raise HTTPException(status_code=503, detail="database_unavailable") from None
    if token is None:
        raise HTTPException(
            status_code=401, detail="invalid_token", headers={"WWW-Authenticate": "Bearer"}
        )

    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="body_too_large")
    try:
        batch = ReadingsBatch.model_validate_json(body)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422, detail=exc.errors(include_url=False, include_input=False)
        ) from None
    if len(batch.readings) > MAX_READINGS:
        raise HTTPException(status_code=413, detail="too_many_readings")

    try:
        return await service.ingest(db, token, batch, now=_now())
    except _DB_DOWN:
        logger.exception("ingest: database unavailable")
        raise HTTPException(status_code=503, detail="database_unavailable") from None
