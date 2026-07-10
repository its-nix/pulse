"""Findings: rule/trend detections surfaced per monitoring point (Plan 3 §9.1)."""

import enum
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


def _enum_values(e: type[enum.Enum]) -> list[str]:
    return [m.value for m in e]


class FindingSeverity(enum.StrEnum):
    CRITICAL = "critical"
    WARNING = "warning"
    TREND = "trend"


class FindingKind(enum.StrEnum):
    RULE = "rule"
    TREND = "trend"


class Finding(Base):
    __tablename__ = "findings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    monitoring_point_id: Mapped[int] = mapped_column(
        ForeignKey("monitoring_points.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[FindingKind] = mapped_column(
        Enum(FindingKind, name="finding_kind", values_callable=_enum_values)
    )
    severity: Mapped[FindingSeverity] = mapped_column(
        Enum(FindingSeverity, name="finding_severity", values_callable=_enum_values)
    )
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
