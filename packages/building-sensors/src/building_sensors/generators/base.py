"""Base generator abstract class."""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from building_sensors.models.readings import SensorReading


class BaseGenerator(ABC):
    """Abstract base class for all generators.

    Generators are responsible for orchestrating sensor value generation
    and producing SensorReading instances ready for streaming.
    """

    @abstractmethod
    def generate(self, timestamp: datetime | None = None) -> list[SensorReading]:
        """Generate sensor readings.

        Args:
            timestamp: Optional timestamp for the readings. If None, uses current time.

        Returns:
            List of sensor readings generated.
        """
        pass

    @abstractmethod
    def get_sensor_count(self) -> int:
        """Get the number of sensors managed by this generator.

        Returns:
            Total sensor count.
        """
        pass

    @abstractmethod
    def get_metadata(self) -> dict[str, Any]:
        """Get generator metadata.

        Returns:
            Dictionary containing generator configuration and status.
        """
        pass

    def start(self) -> None:
        """Start the generator (optional hook for initialization)."""
        pass

    def stop(self) -> None:
        """Stop the generator (optional hook for cleanup)."""
        pass

    def reset(self) -> None:
        """Reset the generator state (optional hook)."""
        pass
