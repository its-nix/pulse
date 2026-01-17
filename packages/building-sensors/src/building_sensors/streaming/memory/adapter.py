"""In-memory streaming adapter for testing."""

from collections import defaultdict
from datetime import datetime
from typing import Any

from building_sensors.core.types import BuildingSystem
from building_sensors.models.readings import SensorReading
from building_sensors.streaming.base import StreamingAdapter


class InMemoryAdapter(StreamingAdapter):
    """In-memory streaming adapter for testing and development.

    Stores all published readings in memory for inspection.
    Useful for testing without external dependencies.
    """

    def __init__(self, max_readings: int = 10000) -> None:
        """Initialize in-memory adapter.

        Args:
            max_readings: Maximum number of readings to keep in memory.
                         Oldest readings are dropped when limit is reached.
        """
        self._max_readings = max_readings
        self._readings: list[SensorReading] = []
        self._readings_by_sensor: dict[str, list[SensorReading]] = defaultdict(list)
        self._readings_by_system: dict[BuildingSystem, list[SensorReading]] = defaultdict(list)
        self._connected = False
        self._publish_count = 0
        self._last_publish_time: datetime | None = None

    async def connect(self) -> None:
        """Connect (no-op for in-memory adapter)."""
        self._connected = True

    async def disconnect(self) -> None:
        """Disconnect (no-op for in-memory adapter)."""
        self._connected = False

    async def publish(self, reading: SensorReading) -> None:
        """Publish a sensor reading to memory.

        Args:
            reading: Sensor reading to store.
        """
        # Add to main list
        self._readings.append(reading)
        if len(self._readings) > self._max_readings:
            # Remove oldest reading
            oldest = self._readings.pop(0)
            # Also remove from indexed collections
            self._readings_by_sensor[oldest.sensor_id].remove(oldest)
            self._readings_by_system[oldest.system].remove(oldest)

        # Add to indexed collections
        self._readings_by_sensor[reading.sensor_id].append(reading)
        self._readings_by_system[reading.system].append(reading)

        self._publish_count += 1
        self._last_publish_time = datetime.now()

    async def publish_batch(self, readings: list[SensorReading]) -> None:
        """Publish a batch of readings efficiently.

        Args:
            readings: List of sensor readings to store.
        """
        for reading in readings:
            await self.publish(reading)

    def is_connected(self) -> bool:
        """Check if adapter is connected.

        Returns:
            Always True for in-memory adapter.
        """
        return self._connected

    def get_status(self) -> dict[str, Any]:
        """Get adapter status.

        Returns:
            Dictionary with memory adapter statistics.
        """
        return {
            "adapter_type": "in_memory",
            "connected": self._connected,
            "total_readings": len(self._readings),
            "max_readings": self._max_readings,
            "publish_count": self._publish_count,
            "last_publish_time": self._last_publish_time.isoformat()
            if self._last_publish_time
            else None,
            "unique_sensors": len(self._readings_by_sensor),
            "systems": [system.value for system in self._readings_by_system.keys()],
        }

    def get_all_readings(self) -> list[SensorReading]:
        """Get all stored readings.

        Returns:
            List of all readings in memory.
        """
        return self._readings.copy()

    def get_readings_by_sensor(self, sensor_id: str) -> list[SensorReading]:
        """Get readings for a specific sensor.

        Args:
            sensor_id: Sensor identifier.

        Returns:
            List of readings for the sensor.
        """
        return self._readings_by_sensor.get(sensor_id, []).copy()

    def get_readings_by_system(self, system: BuildingSystem) -> list[SensorReading]:
        """Get readings for a specific building system.

        Args:
            system: Building system.

        Returns:
            List of readings for the system.
        """
        return self._readings_by_system.get(system, []).copy()

    def get_latest_reading(self, sensor_id: str) -> SensorReading | None:
        """Get the latest reading for a sensor.

        Args:
            sensor_id: Sensor identifier.

        Returns:
            Latest reading for the sensor, or None if no readings.
        """
        readings = self._readings_by_sensor.get(sensor_id, [])
        return readings[-1] if readings else None

    def clear(self) -> None:
        """Clear all stored readings."""
        self._readings.clear()
        self._readings_by_sensor.clear()
        self._readings_by_system.clear()
        self._publish_count = 0
        self._last_publish_time = None

    def get_sensor_ids(self) -> list[str]:
        """Get all unique sensor IDs that have published.

        Returns:
            List of sensor IDs.
        """
        return list(self._readings_by_sensor.keys())

    def get_systems(self) -> list[BuildingSystem]:
        """Get all building systems that have published.

        Returns:
            List of building systems.
        """
        return list(self._readings_by_system.keys())
