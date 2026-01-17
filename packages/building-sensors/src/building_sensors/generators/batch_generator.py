"""Efficient batch generator for multiple sensors."""

from collections import defaultdict
from datetime import datetime
from typing import Any

from building_sensors.core.types import BuildingSystem
from building_sensors.generators.base import BaseGenerator
from building_sensors.models.base import BaseSensor
from building_sensors.models.readings import BatchReading, SensorReading


class BatchGenerator(BaseGenerator):
    """Efficient batch generator for multiple sensors.

    Optimized for generating readings from many sensors simultaneously.
    Supports grouping sensors by system, floor, or other criteria.
    """

    def __init__(self, sensors: list[BaseSensor]) -> None:
        """Initialize batch generator.

        Args:
            sensors: List of sensors to generate readings from.
        """
        self._sensors = sensors
        self._sensor_map = {s.config.sensor_id: s for s in sensors}

        # Pre-group sensors for efficient querying
        self._sensors_by_system: dict[BuildingSystem, list[BaseSensor]] = defaultdict(list)
        self._sensors_by_floor: dict[int, list[BaseSensor]] = defaultdict(list)
        self._sensors_by_zone: dict[str, list[BaseSensor]] = defaultdict(list)

        for sensor in sensors:
            self._sensors_by_system[sensor.config.system].append(sensor)
            if sensor.config.floor is not None:
                self._sensors_by_floor[sensor.config.floor].append(sensor)
            if sensor.config.zone is not None:
                self._sensors_by_zone[sensor.config.zone].append(sensor)

    def generate(self, timestamp: datetime | None = None) -> list[SensorReading]:
        """Generate readings from all sensors.

        Args:
            timestamp: Optional timestamp for readings. If None, uses current time.

        Returns:
            List of SensorReading instances for all sensors.
        """
        ts = timestamp or datetime.now()
        readings: list[SensorReading] = []

        for sensor in self._sensors:
            reading = sensor.to_reading(ts)
            readings.append(reading)

        return readings

    def generate_batch(self, timestamp: datetime | None = None) -> BatchReading:
        """Generate batch reading from all sensors.

        Args:
            timestamp: Optional timestamp for readings. If None, uses current time.

        Returns:
            BatchReading instance containing all sensor readings.
        """
        readings = self.generate(timestamp)
        return BatchReading(
            batch_timestamp=timestamp or datetime.now(),
            readings=readings,
        )

    def generate_by_system(
        self, system: BuildingSystem, timestamp: datetime | None = None
    ) -> list[SensorReading]:
        """Generate readings for a specific building system.

        Args:
            system: Building system to generate readings for.
            timestamp: Optional timestamp for readings.

        Returns:
            List of SensorReading instances for the specified system.
        """
        ts = timestamp or datetime.now()
        sensors = self._sensors_by_system.get(system, [])
        readings: list[SensorReading] = []

        for sensor in sensors:
            reading = sensor.to_reading(ts)
            readings.append(reading)

        return readings

    def generate_by_floor(
        self, floor: int, timestamp: datetime | None = None
    ) -> list[SensorReading]:
        """Generate readings for a specific floor.

        Args:
            floor: Floor number to generate readings for.
            timestamp: Optional timestamp for readings.

        Returns:
            List of SensorReading instances for the specified floor.
        """
        ts = timestamp or datetime.now()
        sensors = self._sensors_by_floor.get(floor, [])
        readings: list[SensorReading] = []

        for sensor in sensors:
            reading = sensor.to_reading(ts)
            readings.append(reading)

        return readings

    def generate_by_zone(
        self, zone: str, timestamp: datetime | None = None
    ) -> list[SensorReading]:
        """Generate readings for a specific zone.

        Args:
            zone: Zone identifier to generate readings for.
            timestamp: Optional timestamp for readings.

        Returns:
            List of SensorReading instances for the specified zone.
        """
        ts = timestamp or datetime.now()
        sensors = self._sensors_by_zone.get(zone, [])
        readings: list[SensorReading] = []

        for sensor in sensors:
            reading = sensor.to_reading(ts)
            readings.append(reading)

        return readings

    def get_sensor_count(self) -> int:
        """Get total sensor count.

        Returns:
            Number of sensors in this batch generator.
        """
        return len(self._sensors)

    def get_metadata(self) -> dict[str, Any]:
        """Get batch generator metadata.

        Returns:
            Dictionary with sensor counts by system, floor, zone, etc.
        """
        system_counts = {
            system.value: len(sensors) for system, sensors in self._sensors_by_system.items()
        }
        floor_counts = {floor: len(sensors) for floor, sensors in self._sensors_by_floor.items()}
        zone_counts = {zone: len(sensors) for zone, sensors in self._sensors_by_zone.items()}

        # Count sensors with active anomalies
        active_anomalies = sum(1 for s in self._sensors if s.has_anomaly)

        return {
            "generator_type": "batch",
            "total_sensors": len(self._sensors),
            "system_counts": system_counts,
            "floor_counts": floor_counts,
            "zone_counts": zone_counts,
            "active_anomalies": active_anomalies,
        }

    def get_sensor(self, sensor_id: str) -> BaseSensor | None:
        """Get a sensor by ID.

        Args:
            sensor_id: Sensor identifier.

        Returns:
            BaseSensor instance if found, None otherwise.
        """
        return self._sensor_map.get(sensor_id)

    def get_sensors_by_system(self, system: BuildingSystem) -> list[BaseSensor]:
        """Get all sensors for a building system.

        Args:
            system: Building system.

        Returns:
            List of sensors for the specified system.
        """
        return self._sensors_by_system.get(system, [])

    def get_sensors_by_floor(self, floor: int) -> list[BaseSensor]:
        """Get all sensors on a floor.

        Args:
            floor: Floor number.

        Returns:
            List of sensors on the specified floor.
        """
        return self._sensors_by_floor.get(floor, [])

    def get_sensors_by_zone(self, zone: str) -> list[BaseSensor]:
        """Get all sensors in a zone.

        Args:
            zone: Zone identifier.

        Returns:
            List of sensors in the specified zone.
        """
        return self._sensors_by_zone.get(zone, [])

    def add_sensor(self, sensor: BaseSensor) -> None:
        """Add a sensor to the batch generator at runtime.

        Args:
            sensor: Sensor to add.
        """
        if sensor.config.sensor_id in self._sensor_map:
            return  # Already exists

        self._sensors.append(sensor)
        self._sensor_map[sensor.config.sensor_id] = sensor
        self._sensors_by_system[sensor.config.system].append(sensor)

        if sensor.config.floor is not None:
            self._sensors_by_floor[sensor.config.floor].append(sensor)
        if sensor.config.zone is not None:
            self._sensors_by_zone[sensor.config.zone].append(sensor)

    def remove_sensor(self, sensor_id: str) -> bool:
        """Remove a sensor from the batch generator.

        Args:
            sensor_id: ID of sensor to remove.

        Returns:
            True if sensor was removed, False if not found.
        """
        sensor = self._sensor_map.get(sensor_id)
        if sensor is None:
            return False

        # Remove from main list
        self._sensors.remove(sensor)
        del self._sensor_map[sensor_id]

        # Remove from grouped collections
        self._sensors_by_system[sensor.config.system].remove(sensor)
        if sensor.config.floor is not None:
            self._sensors_by_floor[sensor.config.floor].remove(sensor)
        if sensor.config.zone is not None:
            self._sensors_by_zone[sensor.config.zone].remove(sensor)

        return True

    def reset(self) -> None:
        """Reset all sensors."""
        for sensor in self._sensors:
            sensor.reset()
