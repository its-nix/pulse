"""Unit tests for sensor readings and batch readings."""

from datetime import datetime

import pytest

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.readings import BatchReading, SensorReading


class TestSensorReading:
    """Test SensorReading model."""

    def test_sensor_reading_creation(self, fixed_timestamp: datetime):
        """Test creating a sensor reading."""
        reading = SensorReading(
            sensor_id="test_001",
            value=23.5,
            timestamp=fixed_timestamp,
            system=BuildingSystem.HVAC,
            floor=1,
            location="Room 101",
            unit="C",
            metadata={"source": "test", "zone": "north"},
        )

        assert reading.sensor_id == "test_001"
        assert reading.value == 23.5
        assert reading.timestamp == fixed_timestamp
        assert reading.system == BuildingSystem.HVAC
        assert reading.floor == 1
        assert reading.metadata["zone"] == "north"
        assert reading.location == "Room 101"
        assert reading.unit == "C"
        assert reading.metadata == {"source": "test", "zone": "north"}

    def test_sensor_reading_minimal(self, fixed_timestamp: datetime):
        """Test creating sensor reading with minimal fields."""
        reading = SensorReading(
            sensor_id="test_002",
            value=100.0,
            timestamp=fixed_timestamp,
            system=BuildingSystem.ELECTRICAL,
            unit="kW",
        )

        assert reading.sensor_id == "test_002"
        assert reading.value == 100.0
        assert reading.floor is None
        assert reading.location is None
        assert reading.metadata == {}

    def test_sensor_reading_to_kafka_message(self, fixed_timestamp: datetime):
        """Test converting sensor reading to Kafka message."""
        reading = SensorReading(
            sensor_id="test_003",
            value=23.5,
            timestamp=fixed_timestamp,
            system=BuildingSystem.HVAC,
            floor=1,
            unit="C",
            metadata={"test": "value", "zone": "north"},
        )

        message = reading.to_kafka_message()

        assert isinstance(message, dict)
        assert message["sensor_id"] == "test_003"
        assert message["value"] == 23.5
        assert message["system"] == "hvac"
        assert message["floor"] == 1
        assert message["metadata"]["zone"] == "north"
        assert message["unit"] == "C"
        assert "timestamp" in message
        assert message["metadata"] == {"test": "value", "zone": "north"}

    def test_sensor_reading_serialization(self, fixed_timestamp: datetime):
        """Test that reading can be serialized to JSON."""
        reading = SensorReading(
            sensor_id="test_004",
            value=23.5,
            timestamp=fixed_timestamp,
            system=BuildingSystem.HVAC,
            floor=1,
            unit="C",
        )

        # Pydantic model_dump should work
        data = reading.model_dump(mode="json")
        assert isinstance(data, dict)
        assert data["sensor_id"] == "test_004"


class TestBatchReading:
    """Test BatchReading model."""

    def test_batch_reading_creation(self, fixed_timestamp: datetime):
        """Test creating a batch reading."""
        readings = [
            SensorReading(
                sensor_id=f"test_{i:03d}",
                value=float(i),
                timestamp=fixed_timestamp,
                system=BuildingSystem.HVAC,
                unit="C",
            )
            for i in range(10)
        ]

        batch = BatchReading(
            batch_timestamp=fixed_timestamp,
            readings=readings,
        )

        assert batch.batch_timestamp == fixed_timestamp
        assert len(batch.readings) == 10
        assert len(batch) == 10

    def test_batch_reading_empty(self, fixed_timestamp: datetime):
        """Test creating empty batch reading."""
        batch = BatchReading(
            batch_timestamp=fixed_timestamp,
            readings=[],
        )

        assert batch.batch_timestamp == fixed_timestamp
        assert len(batch.readings) == 0
        assert len(batch) == 0

    def test_batch_reading_metadata(self, fixed_timestamp: datetime):
        """Test batch reading with batch_id."""
        readings = [
            SensorReading(
                sensor_id="test_001",
                value=23.5,
                timestamp=fixed_timestamp,
                system=BuildingSystem.HVAC,
                unit="C",
            )
        ]

        batch = BatchReading(
            batch_timestamp=fixed_timestamp,
            readings=readings,
            batch_id="test_batch_001",
        )

        assert batch.batch_id == "test_batch_001"
