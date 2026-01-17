"""Unit tests for InMemoryAdapter."""

from datetime import datetime

import pytest

from building_sensors.core.types import BuildingSystem
from building_sensors.models.readings import SensorReading
from building_sensors.streaming.memory import InMemoryAdapter


class TestInMemoryAdapter:
    """Test InMemoryAdapter for testing streaming."""

    @pytest.mark.asyncio
    async def test_adapter_connect(self):
        """Test connecting to in-memory adapter."""
        adapter = InMemoryAdapter()

        await adapter.connect()

        assert adapter.is_connected() is True

    @pytest.mark.asyncio
    async def test_adapter_disconnect(self):
        """Test disconnecting from in-memory adapter."""
        adapter = InMemoryAdapter()

        await adapter.connect()
        await adapter.disconnect()

        assert adapter.is_connected() is False

    @pytest.mark.asyncio
    async def test_adapter_publish(self, fixed_timestamp: datetime):
        """Test publishing a reading."""
        adapter = InMemoryAdapter()
        await adapter.connect()

        reading = SensorReading(
            sensor_id="test_001",
            value=23.5,
            timestamp=fixed_timestamp,
            system=BuildingSystem.HVAC,
            unit="C",
        )

        await adapter.publish(reading)

        readings = adapter.get_all_readings()
        assert len(readings) == 1
        assert readings[0].sensor_id == "test_001"

    @pytest.mark.asyncio
    async def test_adapter_publish_batch(self, fixed_timestamp: datetime):
        """Test publishing a batch of readings."""
        adapter = InMemoryAdapter()
        await adapter.connect()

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

        await adapter.publish_batch(readings)

        stored_readings = adapter.get_all_readings()
        assert len(stored_readings) == 10

    @pytest.mark.asyncio
    async def test_adapter_get_readings_by_sensor(self, fixed_timestamp: datetime):
        """Test getting readings by sensor ID."""
        adapter = InMemoryAdapter()
        await adapter.connect()

        readings = [
            SensorReading(
                sensor_id="test_001",
                value=float(i),
                timestamp=fixed_timestamp,
                system=BuildingSystem.HVAC,
                unit="C",
            )
            for i in range(5)
        ]

        await adapter.publish_batch(readings)

        sensor_readings = adapter.get_readings_by_sensor("test_001")
        assert len(sensor_readings) == 5

    @pytest.mark.asyncio
    async def test_adapter_get_readings_by_system(self, fixed_timestamp: datetime):
        """Test getting readings by system."""
        adapter = InMemoryAdapter()
        await adapter.connect()

        readings = [
            SensorReading(
                sensor_id=f"hvac_{i:03d}",
                value=float(i),
                timestamp=fixed_timestamp,
                system=BuildingSystem.HVAC,
                unit="C",
            )
            for i in range(3)
        ] + [
            SensorReading(
                sensor_id=f"elec_{i:03d}",
                value=float(i),
                timestamp=fixed_timestamp,
                system=BuildingSystem.ELECTRICAL,
                unit="kW",
            )
            for i in range(2)
        ]

        await adapter.publish_batch(readings)

        hvac_readings = adapter.get_readings_by_system(BuildingSystem.HVAC)
        assert len(hvac_readings) == 3

    @pytest.mark.asyncio
    async def test_adapter_max_readings_limit(self, fixed_timestamp: datetime):
        """Test that adapter respects max_readings limit."""
        adapter = InMemoryAdapter(max_readings=10)
        await adapter.connect()

        readings = [
            SensorReading(
                sensor_id=f"test_{i:03d}",
                value=float(i),
                timestamp=fixed_timestamp,
                system=BuildingSystem.HVAC,
                unit="C",
            )
            for i in range(20)
        ]

        await adapter.publish_batch(readings)

        stored_readings = adapter.get_all_readings()
        assert len(stored_readings) == 10  # Should only keep last 10

    @pytest.mark.asyncio
    async def test_adapter_clear(self, fixed_timestamp: datetime):
        """Test clearing all readings."""
        adapter = InMemoryAdapter()
        await adapter.connect()

        reading = SensorReading(
            sensor_id="test_001",
            value=23.5,
            timestamp=fixed_timestamp,
            system=BuildingSystem.HVAC,
            unit="C",
        )

        await adapter.publish(reading)
        assert len(adapter.get_all_readings()) == 1

        adapter.clear()
        assert len(adapter.get_all_readings()) == 0

    @pytest.mark.asyncio
    async def test_adapter_get_status(self, fixed_timestamp: datetime):
        """Test getting adapter status."""
        adapter = InMemoryAdapter()
        await adapter.connect()

        reading = SensorReading(
            sensor_id="test_001",
            value=23.5,
            timestamp=fixed_timestamp,
            system=BuildingSystem.HVAC,
            unit="C",
        )

        await adapter.publish(reading)

        status = adapter.get_status()

        assert status["adapter_type"] == "in_memory"
        assert status["connected"] is True
        assert status["total_readings"] == 1
        assert status["publish_count"] == 1
