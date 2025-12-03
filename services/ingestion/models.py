from sqlalchemy import Column, DateTime, Float, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import declarative_base

Base = declarative_base()

class RawReading(Base):
    __tablename__ = "raw_readings"

    # In TimescaleDB, timestamp is the primary partitioning key.
    # SQLAlchemy requires a primary key. 
    # We can use timestamp + sensor_id as a composite PK for mapping purposes.
    timestamp = Column(DateTime(timezone=True), primary_key=True)
    sensor_id = Column(Text, primary_key=True)
    system = Column(Text)
    value = Column(Float)
    # 'metadata' is reserved by SQLAlchemy's Base, so we use a different name for the attribute
    # and map it to the 'metadata' column.
    meta_data = Column("metadata", JSONB)
