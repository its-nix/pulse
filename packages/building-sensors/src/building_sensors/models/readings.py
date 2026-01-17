"""Sensor reading models matching the Kafka message schema."""

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from building_sensors.core.types import BuildingSystem, SensorType


class SensorReading(BaseModel):
    """Single sensor reading - matches Kafka message schema.

    This is the canonical format for sensor data published to Kafka
    and consumed by downstream systems (ThingsBoard, TimescaleDB).
    """

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "sensor_id": "hvac_temp_floor3_zone2",
                "value": 21.5,
                "timestamp": "2025-01-08T10:30:00Z",
                "system": "hvac",
                "floor": 3,
                "location": "Zone 2 North",
                "unit": "C",
                "metadata": {"zone": "north", "building_section": "A"},
            }
        }
    )

    sensor_id: str = Field(..., min_length=1, description="Unique sensor identifier")
    value: float = Field(..., description="Sensor reading value")
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Reading timestamp in UTC",
    )
    system: BuildingSystem = Field(..., description="Building system type")
    sensor_type: SensorType | None = Field(default=None, description="Type of sensor")
    floor: int | None = Field(default=None, description="Floor number")
    zone: str | None = Field(default=None, description="Zone identifier")
    location: str | None = Field(default=None, description="Human-readable location")
    unit: str = Field(..., description="Unit of measurement")
    metadata: dict[str, Any] = Field(
        default_factory=dict, description="Additional metadata"
    )

    def to_kafka_message(self) -> dict[str, Any]:
        """Convert to Kafka-compatible JSON dict.

        Returns a dictionary suitable for JSON serialization and
        publishing to Kafka.
        """
        return self.model_dump(mode="json")

    def to_mqtt_payload(self) -> dict[str, Any]:
        """Convert to MQTT payload format."""
        return self.model_dump(mode="json")

    @classmethod
    def create(
        cls,
        sensor_id: str,
        value: float,
        system: BuildingSystem,
        unit: str,
        floor: int | None = None,
        location: str | None = None,
        metadata: dict[str, Any] | None = None,
        timestamp: datetime | None = None,
    ) -> "SensorReading":
        """Factory method for creating sensor readings."""
        return cls(
            sensor_id=sensor_id,
            value=value,
            timestamp=timestamp or datetime.now(timezone.utc),
            system=system,
            floor=floor,
            location=location,
            unit=unit,
            metadata=metadata or {},
        )


class BatchReading(BaseModel):
    """Batch of sensor readings for efficient publishing."""

    model_config = ConfigDict(frozen=False)

    readings: list[SensorReading] = Field(
        default_factory=list, description="List of sensor readings"
    )
    batch_id: str | None = Field(default=None, description="Optional batch identifier")
    batch_timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="When this batch was created",
    )

    def __len__(self) -> int:
        return len(self.readings)

    def __iter__(self):
        return iter(self.readings)

    def __getitem__(self, index: int) -> SensorReading:
        return self.readings[index]

    def add(self, reading: SensorReading) -> None:
        """Add a reading to the batch."""
        self.readings.append(reading)

    def extend(self, readings: list[SensorReading]) -> None:
        """Add multiple readings to the batch."""
        self.readings.extend(readings)

    def clear(self) -> None:
        """Clear all readings from the batch."""
        self.readings.clear()

    def by_system(self, system: BuildingSystem) -> list[SensorReading]:
        """Filter readings by building system."""
        return [r for r in self.readings if r.system == system]

    def by_floor(self, floor: int) -> list[SensorReading]:
        """Filter readings by floor."""
        return [r for r in self.readings if r.floor == floor]

    def to_kafka_messages(self) -> list[dict[str, Any]]:
        """Convert all readings to Kafka message format."""
        return [r.to_kafka_message() for r in self.readings]
