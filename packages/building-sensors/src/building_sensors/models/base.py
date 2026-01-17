"""Base sensor models and abstractions."""

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.readings import SensorReading

if TYPE_CHECKING:
    from building_sensors.anomalies.base import AnomalyInjector
    from building_sensors.patterns.base import PatternEngine


class SensorConfig(BaseModel):
    """Configuration for a sensor instance."""

    model_config = ConfigDict(frozen=True)

    sensor_id: str = Field(..., min_length=1, description="Unique sensor identifier")
    system: BuildingSystem = Field(..., description="Building system type")
    sensor_type: SensorType = Field(..., description="Type of sensor")
    floor: int | None = Field(default=None, description="Floor number")
    zone: str | None = Field(default=None, description="Zone identifier")
    location: str | None = Field(default=None, description="Human-readable location")
    unit: str = Field(..., description="Unit of measurement")
    metadata: dict[str, Any] = Field(default_factory=dict)


class SensorBehavior(BaseModel):
    """Defines the behavior characteristics of a sensor."""

    model_config = ConfigDict(frozen=True)

    base_value: float = Field(..., description="Nominal/expected sensor value")
    min_value: float = Field(..., description="Minimum valid sensor value")
    max_value: float = Field(..., description="Maximum valid sensor value")
    noise_std: float = Field(default=0.0, ge=0, description="Standard deviation of noise")
    update_interval_seconds: float = Field(
        default=5.0, ge=0.1, description="Update interval in seconds"
    )
    precision: int = Field(default=2, ge=0, le=6, description="Decimal precision for values")

    def clamp(self, value: float) -> float:
        """Clamp a value to the valid range."""
        return max(self.min_value, min(self.max_value, value))

    def round_value(self, value: float) -> float:
        """Round a value to the configured precision."""
        return round(value, self.precision)


class BaseSensor(ABC):
    """Abstract base class for all sensor types.

    Implements the core sensor value generation pipeline:
    1. Compute base value (sensor-specific)
    2. Apply temporal patterns
    3. Add noise
    4. Apply anomaly (if active)
    5. Clamp to valid range
    """

    # Class-level defaults (can be overridden by subclasses)
    DEFAULT_UNIT: ClassVar[str] = ""
    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.OTHER
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.TEMPERATURE

    def __init__(
        self,
        config: SensorConfig,
        behavior: SensorBehavior,
        patterns: list["PatternEngine"] | None = None,
    ) -> None:
        """Initialize a sensor.

        Args:
            config: Sensor configuration (identity, location, metadata)
            behavior: Sensor behavior (value ranges, noise, update interval)
            patterns: Optional list of pattern engines to apply
        """
        self._config = config
        self._behavior = behavior
        self._patterns: list["PatternEngine"] = patterns or []
        self._anomaly: "AnomalyInjector | None" = None
        self._is_active: bool = True

        # State tracking
        self._last_value: float = behavior.base_value
        self._last_timestamp: datetime | None = None
        self._reading_count: int = 0

    # Properties
    @property
    def sensor_id(self) -> str:
        return self._config.sensor_id

    @property
    def system(self) -> BuildingSystem:
        return self._config.system

    @property
    def sensor_type(self) -> SensorType:
        return self._config.sensor_type

    @property
    def unit(self) -> str:
        return self._config.unit

    @property
    def floor(self) -> int | None:
        return self._config.floor

    @property
    def zone(self) -> str | None:
        return self._config.zone

    @property
    def location(self) -> str | None:
        return self._config.location

    @property
    def config(self) -> SensorConfig:
        return self._config

    @property
    def behavior(self) -> SensorBehavior:
        return self._behavior

    @property
    def is_active(self) -> bool:
        return self._is_active

    @property
    def last_value(self) -> float:
        return self._last_value

    @property
    def last_timestamp(self) -> datetime | None:
        return self._last_timestamp

    @property
    def reading_count(self) -> int:
        return self._reading_count

    @property
    def has_anomaly(self) -> bool:
        return self._anomaly is not None and self._anomaly.is_active

    @property
    def status(self) -> str:
        """Get sensor status as string.

        Returns:
            'active' if sensor is active, 'inactive' otherwise.
        """
        return "active" if self._is_active else "inactive"

    @property
    def patterns(self) -> list["PatternEngine"]:
        """Get read-only access to patterns.

        Returns:
            List of attached pattern engines.
        """
        return self._patterns.copy()  # Return copy for safety

    @property
    def last_update(self) -> datetime | None:
        """Alias for last_timestamp for API compatibility."""
        return self._last_timestamp

    # Pattern management
    def add_pattern(self, pattern: "PatternEngine") -> None:
        """Add a pattern engine to this sensor."""
        self._patterns.append(pattern)

    def remove_pattern(self, pattern: "PatternEngine") -> bool:
        """Remove a pattern engine from this sensor."""
        try:
            self._patterns.remove(pattern)
            return True
        except ValueError:
            return False

    def clear_patterns(self) -> None:
        """Remove all pattern engines."""
        self._patterns.clear()

    # Anomaly management
    def add_anomaly(self, anomaly: "AnomalyInjector") -> None:
        """Attach an anomaly injector to this sensor."""
        self._anomaly = anomaly

    def clear_anomalies(self) -> None:
        """Clear any attached anomaly."""
        self._anomaly = None

    def has_active_anomaly(self) -> bool:
        """Check if sensor has an active anomaly."""
        return self.has_anomaly

    # State management
    def activate(self) -> None:
        """Activate the sensor."""
        self._is_active = True

    def deactivate(self) -> None:
        """Deactivate the sensor."""
        self._is_active = False

    def reset(self) -> None:
        """Reset sensor state to initial values."""
        self._last_value = self._behavior.base_value
        self._last_timestamp = None
        self._reading_count = 0
        for pattern in self._patterns:
            pattern.reset()

    # Value generation
    @abstractmethod
    def _compute_base_value(self, timestamp: datetime) -> float:
        """Compute the base sensor value for the given timestamp.

        Subclasses implement sensor-specific value computation here.
        This is the raw value before patterns, noise, and anomalies.
        """
        ...

    def _apply_patterns(self, value: float, timestamp: datetime) -> float:
        """Apply all pattern engines to the value."""
        for pattern in self._patterns:
            value = pattern.apply(value, timestamp)
        return value

    def _add_noise(self, value: float) -> float:
        """Add random noise to the value."""
        if self._behavior.noise_std > 0:
            import random

            value += random.gauss(0, self._behavior.noise_std)
        return value

    def _apply_anomaly(self, value: float, timestamp: datetime) -> float:
        """Apply anomaly if one is attached and active."""
        if self._anomaly is not None and self._anomaly.is_active:
            value = self._anomaly.apply(value, timestamp)
        return value

    def read_value(self, timestamp: datetime | None = None) -> float:
        """Read a sensor value for the given timestamp.

        This is the main value generation method that applies the full
        processing pipeline: base value -> patterns -> noise -> anomaly -> clamp.

        Args:
            timestamp: The timestamp for the reading. Defaults to now.

        Returns:
            The generated sensor value.
        """
        if timestamp is None:
            timestamp = datetime.now(timezone.utc)

        if not self._is_active:
            return self._last_value

        # 1. Compute base value (sensor-specific)
        value = self._compute_base_value(timestamp)

        # 2. Apply patterns
        value = self._apply_patterns(value, timestamp)

        # 3. Add noise
        value = self._add_noise(value)

        # 4. Apply anomaly if active
        value = self._apply_anomaly(value, timestamp)

        # 5. Clamp to valid range and round
        value = self._behavior.clamp(value)
        value = self._behavior.round_value(value)

        # Update state
        self._last_value = value
        self._last_timestamp = timestamp
        self._reading_count += 1

        return value

    def create_reading(self, value: float, timestamp: datetime) -> SensorReading:
        """Create a SensorReading from a given value.

        This allows tests to separate value generation from reading creation.

        Args:
            value: The sensor value.
            timestamp: The timestamp for the reading.

        Returns:
            A SensorReading with the provided value and metadata.
        """
        return SensorReading(
            sensor_id=self.sensor_id,
            value=value,
            timestamp=timestamp,
            system=self.system,
            sensor_type=self.sensor_type,
            floor=self.floor,
            zone=self.zone,
            location=self.location,
            unit=self.unit,
            metadata=dict(self._config.metadata),
        )

    def to_reading(self, timestamp: datetime | None = None) -> SensorReading:
        """Generate a complete sensor reading.

        Args:
            timestamp: The timestamp for the reading. Defaults to now.

        Returns:
            A SensorReading with the generated value and metadata.
        """
        if timestamp is None:
            timestamp = datetime.now(timezone.utc)

        value = self.read_value(timestamp)

        return SensorReading(
            sensor_id=self.sensor_id,
            value=value,
            timestamp=timestamp,
            system=self.system,
            sensor_type=self.sensor_type,
            floor=self.floor,
            zone=self.zone,
            location=self.location,
            unit=self.unit,
            metadata=dict(self._config.metadata),
        )

    def __repr__(self) -> str:
        return (
            f"{self.__class__.__name__}("
            f"id={self.sensor_id!r}, "
            f"system={self.system.value!r}, "
            f"type={self.sensor_type.value!r})"
        )
