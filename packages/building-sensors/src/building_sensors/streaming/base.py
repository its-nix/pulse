"""Base streaming adapter abstract class."""

from abc import ABC, abstractmethod
from typing import Any

from building_sensors.models.readings import SensorReading


class StreamingAdapter(ABC):
    """Abstract base class for streaming adapters.

    Streaming adapters are responsible for publishing sensor readings
    to external systems (Kafka, MQTT, etc.).
    """

    @abstractmethod
    async def connect(self) -> None:
        """Connect to the streaming system.

        Raises:
            StreamingError: If connection fails.
        """
        pass

    @abstractmethod
    async def disconnect(self) -> None:
        """Disconnect from the streaming system."""
        pass

    @abstractmethod
    async def publish(self, reading: SensorReading) -> None:
        """Publish a single sensor reading.

        Args:
            reading: Sensor reading to publish.

        Raises:
            StreamingError: If publish fails.
        """
        pass

    async def publish_batch(self, readings: list[SensorReading]) -> None:
        """Publish a batch of sensor readings.

        Default implementation publishes one by one. Subclasses should
        override for optimized batch publishing if supported.

        Args:
            readings: List of sensor readings to publish.

        Raises:
            StreamingError: If publish fails.
        """
        for reading in readings:
            await self.publish(reading)

    @abstractmethod
    def is_connected(self) -> bool:
        """Check if adapter is connected.

        Returns:
            True if connected, False otherwise.
        """
        pass

    @abstractmethod
    def get_status(self) -> dict[str, Any]:
        """Get adapter status information.

        Returns:
            Dictionary with adapter status and metrics.
        """
        pass

    async def close(self) -> None:
        """Close the adapter and release resources.

        Calls disconnect() by default. Subclasses can override for
        additional cleanup.
        """
        await self.disconnect()
