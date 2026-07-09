"""Fleet topology: branches, equipment, monitoring points (spec §4.1/§5)."""

import enum
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Enum, Float, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


def _enum_values(e: type[enum.Enum]) -> list[str]:
    return [m.value for m in e]


class Region(enum.StrEnum):
    NORTH = "צפון"
    CENTER = "מרכז"
    SOUTH = "שפלה ודרום"
    JERUSALEM = "ירושלים"


class BranchSize(enum.StrEnum):
    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"


class BuildingSystem(enum.StrEnum):
    HVAC = "hvac"
    ELECTRICAL = "electrical"
    UPS = "ups"
    ENVIRONMENT = "environment"


class Branch(Base):
    __tablename__ = "branches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    region: Mapped[Region] = mapped_column(
        Enum(Region, name="region", values_callable=_enum_values), index=True
    )
    size: Mapped[BranchSize] = mapped_column(
        Enum(BranchSize, name="branch_size", values_callable=_enum_values)
    )
    address: Mapped[str] = mapped_column(String(256))
    gateway_online: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Equipment(Base):
    __tablename__ = "equipment"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    branch_id: Mapped[int] = mapped_column(
        ForeignKey("branches.id", ondelete="CASCADE"), index=True
    )
    system: Mapped[BuildingSystem] = mapped_column(
        Enum(BuildingSystem, name="building_system", values_callable=_enum_values)
    )
    kind: Mapped[str] = mapped_column(String(32))
    label: Mapped[str] = mapped_column(String(128))
    baseline: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class MonitoringPoint(Base):
    __tablename__ = "monitoring_points"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    equipment_id: Mapped[int] = mapped_column(
        ForeignKey("equipment.id", ondelete="CASCADE"), index=True
    )
    parameter: Mapped[str] = mapped_column(String(32), index=True)
    unit: Mapped[str] = mapped_column(String(16))
    nominal: Mapped[float] = mapped_column(Float)
