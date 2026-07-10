"""Tunable §9.2 alert thresholds: parameter-level defaults + per-equipment overrides."""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class ThresholdConfig(Base):
    """One default row per parameter (equipment_id NULL); optional per-equipment override.

    Postgres UNIQUE treats NULLs as distinct, so the "one default row per
    parameter" rule needs a partial unique index rather than a plain
    UniqueConstraint on (parameter, equipment_id).
    """

    __tablename__ = "threshold_configs"
    __table_args__ = (
        Index(
            "uq_threshold_default",
            "parameter",
            unique=True,
            postgresql_where=text("equipment_id IS NULL"),
        ),
        Index(
            "uq_threshold_override",
            "parameter",
            "equipment_id",
            unique=True,
            postgresql_where=text("equipment_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    parameter: Mapped[str] = mapped_column(String(32), index=True)
    equipment_id: Mapped[int | None] = mapped_column(
        ForeignKey("equipment.id", ondelete="CASCADE"), default=None
    )
    warning: Mapped[float | None] = mapped_column(Float, default=None)
    critical: Mapped[float | None] = mapped_column(Float, default=None)
    extra: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    updated_by: Mapped[str | None] = mapped_column(String(64), default=None)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
