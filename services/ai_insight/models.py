from sqlalchemy import Column, DateTime, Float, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import declarative_base

Base = declarative_base()

class AlertInsight(Base):
    __tablename__ = "alert_insights"

    alert_id = Column(UUID(as_uuid=True), primary_key=True)
    summary = Column(Text)
    likely_cause = Column(Text)
    recommended_action = Column(Text)
    severity_rationale = Column(Text)
    confidence_explanation = Column(Text)
    generated_at = Column(DateTime(timezone=True))

class RawReading(Base):
    __tablename__ = "raw_readings"

    timestamp = Column(DateTime(timezone=True), primary_key=True)
    sensor_id = Column(Text, primary_key=True)
    system = Column(Text)
    value = Column(Float)
    metadata_ = Column("metadata", JSONB)

class Anomaly(Base):
    __tablename__ = "anomalies"

    timestamp = Column(DateTime(timezone=True), primary_key=True)
    sensor_id = Column(Text, primary_key=True)
    system = Column(Text)
    detection_method = Column(Text)
    confidence = Column(Float)
    metric = Column(Text)
    extra = Column(JSONB)
