"""Protocol definitions for the building-sensors package.

These protocols define the interfaces that various components must implement,
enabling loose coupling and easy testing through dependency injection.
"""

from collections.abc import AsyncIterator, Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

if TYPE_CHECKING:
    from building_sensors.core.types import AnomalyType, BuildingSystem, SensorType
    from building_sensors.models.readings import SensorReading


@runtime_checkable
class SensorProtocol(Protocol):
    """Protocol for sensor implementations."""

    @property
    def sensor_id(self) -> str:
        """Unique identifier for this sensor."""
        ...

    @property
    def system(self) -> "BuildingSystem":
        """Building system this sensor belongs to."""
        ...

    @property
    def sensor_type(self) -> "SensorType":
        """Type of sensor."""
        ...

    @property
    def unit(self) -> str:
        """Unit of measurement for sensor values."""
        ...

    @property
    def is_active(self) -> bool:
        """Whether the sensor is currently active."""
        ...

    def generate_value(self, timestamp: datetime) -> float:
        """Generate a sensor value for the given timestamp."""
        ...

    def to_reading(self, timestamp: datetime) -> "SensorReading":
        """Generate a complete sensor reading."""
        ...


@runtime_checkable
class PatternProtocol(Protocol):
    """Protocol for pattern engines that modify sensor values."""

    @property
    def pattern_type(self) -> str:
        """Type identifier for this pattern."""
        ...

    def compute_factor(self, timestamp: datetime) -> float:
        """Compute the modification factor for the given timestamp.

        Returns a factor that will be applied to the base value.
        Factor of 1.0 means no change.
        """
        ...

    def apply(self, base_value: float, timestamp: datetime) -> float:
        """Apply the pattern to a base value."""
        ...

    def reset(self) -> None:
        """Reset any internal state."""
        ...


@runtime_checkable
class AnomalyProtocol(Protocol):
    """Protocol for anomaly injectors."""

    @property
    def anomaly_id(self) -> str:
        """Unique identifier for this anomaly instance."""
        ...

    @property
    def anomaly_type(self) -> "AnomalyType":
        """Type of anomaly."""
        ...

    @property
    def is_active(self) -> bool:
        """Whether the anomaly is currently active."""
        ...

    def apply(self, value: float, timestamp: datetime) -> float:
        """Apply the anomaly to a sensor value."""
        ...

    def activate(self) -> None:
        """Activate the anomaly."""
        ...

    def deactivate(self) -> None:
        """Deactivate the anomaly."""
        ...


@runtime_checkable
class StreamingAdapterProtocol(Protocol):
    """Protocol for streaming adapters (Kafka, MQTT, etc.)."""

    @property
    def is_connected(self) -> bool:
        """Whether the adapter is currently connected."""
        ...

    @property
    def protocol_name(self) -> str:
        """Name of the streaming protocol."""
        ...

    async def connect(self) -> None:
        """Establish connection to the streaming service."""
        ...

    async def disconnect(self) -> None:
        """Close connection to the streaming service."""
        ...

    async def publish(self, reading: "SensorReading") -> None:
        """Publish a single sensor reading."""
        ...

    async def publish_batch(self, readings: Sequence["SensorReading"]) -> None:
        """Publish a batch of sensor readings."""
        ...


@runtime_checkable
class GeneratorProtocol(Protocol):
    """Protocol for sensor value generators."""

    @property
    def is_running(self) -> bool:
        """Whether the generator is currently running."""
        ...

    @property
    def sensor_count(self) -> int:
        """Number of sensors being managed."""
        ...

    async def start(self) -> None:
        """Start the generator."""
        ...

    async def stop(self) -> None:
        """Stop the generator."""
        ...

    def add_sensor(self, sensor: SensorProtocol) -> None:
        """Add a sensor to the generator."""
        ...

    def remove_sensor(self, sensor_id: str) -> bool:
        """Remove a sensor from the generator."""
        ...

    def get_sensor(self, sensor_id: str) -> SensorProtocol | None:
        """Get a sensor by ID."""
        ...

    async def generate_batch(self, timestamp: datetime) -> Sequence["SensorReading"]:
        """Generate readings for all sensors."""
        ...


@runtime_checkable
class TopologyProviderProtocol(Protocol):
    """Protocol for building topology providers."""

    def get_floors(self) -> Sequence[int]:
        """Get all floor numbers."""
        ...

    def get_zones(self, floor: int) -> Sequence[str]:
        """Get zone IDs for a floor."""
        ...

    def get_sensor_count(self, system: "BuildingSystem") -> int:
        """Get expected sensor count for a system."""
        ...

    def get_total_sensors(self) -> int:
        """Get total expected sensor count."""
        ...
