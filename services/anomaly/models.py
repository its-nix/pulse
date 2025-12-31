from sqlalchemy import Boolean, Column, DateTime, Float, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import declarative_base

Base = declarative_base()

class Anomaly(Base):
    __tablename__ = "anomalies"

    timestamp = Column(DateTime(timezone=True), primary_key=True)
    sensor_id = Column(Text, primary_key=True)
    system = Column(Text)
    detection_method = Column(Text)
    confidence = Column(Float)
    metric = Column(Text)
    extra = Column(JSONB)


class DetectorState(Base):
    __tablename__ = "detector_states"

    sensor_id = Column(Text, primary_key=True)
    ewma = Column(Float)
    baseline = Column(Float)
    consecutive_drift_count = Column(Integer)
    initialized = Column(Boolean)
    last_updated = Column(DateTime(timezone=True))
