"""
Shared SQLAlchemy models for the PdM PoC.

All services should import models from this module to avoid duplication.
Uses a single declarative base to ensure consistency across the application.
"""

from sqlalchemy import Boolean, Column, DateTime, Float, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import declarative_base

# Single declarative base for all models
Base = declarative_base()


# ====================================
# METADATA TABLES (Regular Postgres)
# ====================================

class Sensor(Base):
    """Sensor metadata and configuration."""
    __tablename__ = "sensors"

    sensor_id = Column(Text, primary_key=True)
    system = Column(Text, nullable=False)
    floor = Column(Integer)
    location = Column(Text)
    # 'metadata' is reserved by SQLAlchemy's Base, so we use metadata_
    metadata_ = Column("metadata", JSONB)

    def __repr__(self):
        return f"<Sensor(sensor_id='{self.sensor_id}', system='{self.system}')>"


class Alert(Base):
    """Alert lifecycle management."""
    __tablename__ = "alerts"

    alert_id = Column(UUID(as_uuid=True), primary_key=True)
    sensor_id = Column(Text, nullable=False)
    system = Column(Text)
    floor = Column(Integer)
    location = Column(Text)
    severity = Column(Text, nullable=False)  # CRITICAL, HIGH, MEDIUM, LOW
    priority_score = Column(Float, nullable=False)
    message = Column(Text, nullable=False)
    recommended_action = Column(Text)
    status = Column(Text, nullable=False)  # NEW, ACKNOWLEDGED, RESOLVED
    detection_method = Column(Text)
    timestamp = Column(DateTime(timezone=True), nullable=False)
    last_updated = Column(DateTime(timezone=True), nullable=False)

    def __repr__(self):
        return f"<Alert(alert_id='{self.alert_id}', severity='{self.severity}', status='{self.status}')>"


class AlertInsight(Base):
    """AI-generated insights for alerts (template-based M1, LLM M5+)."""
    __tablename__ = "alert_insights"

    alert_id = Column(UUID(as_uuid=True), primary_key=True)
    summary = Column(Text)
    likely_cause = Column(Text)
    recommended_action = Column(Text)
    severity_rationale = Column(Text)
    confidence_explanation = Column(Text)
    generated_at = Column(DateTime(timezone=True), nullable=False)

    def __repr__(self):
        return f"<AlertInsight(alert_id='{self.alert_id}')>"


# ====================================
# TIME-SERIES TABLES (TimescaleDB Hypertables)
# ====================================

class RawReading(Base):
    """Time-series sensor telemetry (5-year retention)."""
    __tablename__ = "raw_readings"

    # TimescaleDB hypertable: partitioned by timestamp
    # Composite primary key for SQLAlchemy mapping
    timestamp = Column(DateTime(timezone=True), primary_key=True)
    sensor_id = Column(Text, primary_key=True)
    system = Column(Text, nullable=False)
    value = Column(Float, nullable=False)
    # 'metadata' is reserved by SQLAlchemy's Base
    meta_data = Column("metadata", JSONB)

    def __repr__(self):
        return f"<RawReading(sensor_id='{self.sensor_id}', timestamp='{self.timestamp}', value={self.value})>"


class Anomaly(Base):
    """Detected anomalies from ML algorithms."""
    __tablename__ = "anomalies"

    # TimescaleDB hypertable: partitioned by timestamp
    # Composite primary key for SQLAlchemy mapping
    timestamp = Column(DateTime(timezone=True), primary_key=True)
    sensor_id = Column(Text, primary_key=True)
    system = Column(Text, nullable=False)
    detection_method = Column(Text, nullable=False)  # EWMA, IsolationForest, etc.
    confidence = Column(Float, nullable=False)
    metric = Column(Text)
    extra = Column(JSONB)

    def __repr__(self):
        return f"<Anomaly(sensor_id='{self.sensor_id}', method='{self.detection_method}', confidence={self.confidence})>"


class DetectorState(Base):
    """Stateful ML algorithm parameters."""
    __tablename__ = "detector_states"

    sensor_id = Column(Text, primary_key=True)
    detection_method = Column(Text, primary_key=True, default="EWMA")  # Composite PK
    state = Column(JSONB, nullable=False)  # Flexible state storage for different algorithms
    last_updated = Column(DateTime(timezone=True), nullable=False)

    # EWMA-specific columns (backward compatibility)
    # TODO: Migrate to use state JSONB
    ewma = Column(Float)
    baseline = Column(Float)
    consecutive_drift_count = Column(Integer)
    initialized = Column(Boolean)

    def __repr__(self):
        return f"<DetectorState(sensor_id='{self.sensor_id}', method='{self.detection_method}')>"


# ====================================
# HELPER FUNCTIONS
# ====================================

def get_all_tables():
    """Get list of all table names."""
    return [
        'sensors',
        'alerts',
        'alert_insights',
        'raw_readings',
        'anomalies',
        'detector_states'
    ]


def get_metadata_tables():
    """Get list of metadata (non-time-series) tables."""
    return ['sensors', 'alerts', 'alert_insights']


def get_timeseries_tables():
    """Get list of TimescaleDB hypertables."""
    return ['raw_readings', 'anomalies']
