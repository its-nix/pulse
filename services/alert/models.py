from sqlalchemy import Column, DateTime, Float, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import declarative_base

Base = declarative_base()

class Sensor(Base):
    __tablename__ = "sensors"

    sensor_id = Column(Text, primary_key=True)
    system = Column(Text)
    floor = Column(Integer)
    location = Column(Text)
    metadata_ = Column("metadata", JSONB)

class Alert(Base):
    __tablename__ = "alerts"

    alert_id = Column(UUID(as_uuid=True), primary_key=True)
    sensor_id = Column(Text)
    system = Column(Text)
    floor = Column(Integer)
    location = Column(Text)
    severity = Column(Text)
    priority_score = Column(Float)
    message = Column(Text)
    recommended_action = Column(Text)
    status = Column(Text)
    detection_method = Column(Text)
    timestamp = Column(DateTime(timezone=True))
    last_updated = Column(DateTime(timezone=True))
