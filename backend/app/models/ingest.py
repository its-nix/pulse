"""Ingest gateway tokens (ingestion spec §4.4).

One bearer token per gateway, scoped to one branch and one provenance
(`replay` or `device`). Only the SHA-256 of the secret is stored — the same
pattern as `AuthSession.token_hash` (`app.core.security.hash_token`).
`last_seen_at`/`last_skew_s` are refreshed on every authenticated ingest call
(§4.6, §5 liveness).
"""

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class IngestToken(Base):
    __tablename__ = "ingest_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    branch_id: Mapped[int] = mapped_column(
        ForeignKey("branches.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(64))
    # 'replay' | 'device' — a `PointSource` minus `sim` (plain string + CHECK).
    source: Mapped[str] = mapped_column(String(8))
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # `sent_at - server_now` of the latest call, in seconds (§4.6).
    last_skew_s: Mapped[float | None] = mapped_column(Float, default=None)
