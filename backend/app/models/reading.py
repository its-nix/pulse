"""Time-series readings (TimescaleDB hypertable). point_id is app-enforced, no FK."""

from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, SmallInteger
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Reading(Base):
    __tablename__ = "readings"

    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    point_id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    value: Mapped[float] = mapped_column(Float)
    quality: Mapped[int] = mapped_column(SmallInteger, default=0)
