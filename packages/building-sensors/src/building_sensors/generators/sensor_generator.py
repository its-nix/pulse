"""Single sensor generator."""

from datetime import datetime
from typing import Any

from building_sensors.generators.base import BaseGenerator
from building_sensors.models.base import BaseSensor
from building_sensors.models.readings import SensorReading


class SensorGenerator(BaseGenerator):
    """Generator for a single sensor.

    Wraps a BaseSensor instance and produces SensorReading instances.
    Useful for testing individual sensors or small-scale scenarios.
    """

    def __init__(self, sensor: BaseSensor) -> None:
        """Initialize single sensor generator.


            sensor: The sensor to generate readings from.
        """
        self._sensor = sensor

    def generate(self, timestamp: datetime | None = None) -> list[SensorReading]:
        """Generate a single sensor reading.

        Args:
            timestamp: Optional timestamp for the reading. If None, uses current time.

        Returns:
            List containing a single SensorReading.
        """
        ts = timestamp or datetime.now()
        reading = self._sensor.to_reading(ts)
        return [reading]

    def get_sensor_count(self) -> int:
        """Get sensor count (always 1 for single sensor generator).

        Returns:
            1
        """
        return 1

    def get_metadata(self) -> dict[str, Any]:
        """Get generator metadata.

        Returns:
            Dictionary with sensor configuration and status.
        """
        return {
            "generator_type": "single",
            "sensor_id": self._sensor.config.sensor_id,
            "system": self._sensor.config.system.value,
            "sensor_type": self._sensor.config.sensor_type.value,
            "floor": self._sensor.config.floor,
            "zone": self._sensor.zone,
            "location": self._sensor.config.location,
            "unit": self._sensor.config.unit,
            "is_active": self._sensor.is_active,
            "pattern_count": len(self._sensor._patterns),
            "has_anomaly": self._sensor.has_anomaly,
        }

    def get_sensor(self) -> BaseSensor:
        """Get the underlying sensor instance.

        Returns:
            The BaseSensor instance.
        """
        return self._sensor

    def reset(self) -> None:
        """Reset sensor state."""
        self._sensor.reset()
