"""Building topology models for sensor deployment configuration."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from building_sensors.core.types import BuildingSystem, SensorType


class ZoneConfig(BaseModel):
    """Configuration for a building zone within a floor."""

    model_config = ConfigDict(frozen=True)

    zone_id: str = Field(..., min_length=1, description="Unique zone identifier")
    name: str = Field(..., description="Human-readable zone name")
    floor: int = Field(..., description="Floor number this zone belongs to")
    area_sqm: float | None = Field(default=None, ge=0, description="Zone area in square meters")
    sensors: dict[str, int] = Field(
        default_factory=dict,
        description="Sensor type to count mapping for this zone",
    )
    metadata: dict[str, Any] = Field(default_factory=dict)

    def get_sensor_count(self, sensor_type: str) -> int:
        """Get count of a specific sensor type in this zone."""
        return self.sensors.get(sensor_type, 0)

    @property
    def total_sensors(self) -> int:
        """Total number of sensors in this zone."""
        return sum(self.sensors.values())


class FloorConfig(BaseModel):
    """Configuration for a building floor."""

    model_config = ConfigDict(frozen=True)

    floor_number: int = Field(..., description="Floor number (negative for basements)")
    name: str | None = Field(default=None, description="Human-readable floor name")
    area_sqm: float | None = Field(default=None, ge=0, description="Floor area in square meters")
    usage: str | None = Field(
        default=None,
        description="Floor usage type (offices, parking, public, technical)",
    )
    zones: tuple[ZoneConfig, ...] = Field(
        default_factory=tuple, description="Zones on this floor"
    )
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("zones", mode="before")
    @classmethod
    def convert_zones_to_tuple(cls, v: Any) -> tuple[ZoneConfig, ...]:
        if isinstance(v, list):
            return tuple(v)
        return v

    @property
    def total_sensors(self) -> int:
        """Total number of sensors on this floor."""
        return sum(zone.total_sensors for zone in self.zones)

    @property
    def zone_count(self) -> int:
        """Number of zones on this floor."""
        return len(self.zones)


class SystemConfig(BaseModel):
    """Configuration for a building system's sensor deployment."""

    model_config = ConfigDict(frozen=True)

    system: BuildingSystem = Field(..., description="Building system type")
    total_sensors: int = Field(..., ge=0, description="Total sensor count for this system")
    sensor_distribution: dict[str, float] = Field(
        default_factory=dict,
        description="Sensor type to percentage distribution",
    )
    default_interval_seconds: float = Field(
        default=5.0, ge=0.1, description="Default reading interval"
    )
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("sensor_distribution")
    @classmethod
    def validate_distribution(cls, v: dict[str, float]) -> dict[str, float]:
        """Validate that distribution percentages sum to approximately 1.0."""
        if v:
            total = sum(v.values())
            if not (0.99 <= total <= 1.01):
                raise ValueError(f"Sensor distribution must sum to 1.0, got {total}")
        return v

    def get_sensor_count(self, sensor_type: str) -> int:
        """Get the number of sensors of a specific type."""
        percentage = self.sensor_distribution.get(sensor_type, 0.0)
        return int(self.total_sensors * percentage)


class BuildingConfig(BaseModel):
    """Complete building topology configuration."""

    model_config = ConfigDict(frozen=True)

    building_id: str = Field(..., min_length=1, description="Unique building identifier")
    name: str = Field(..., description="Building name")
    address: str | None = Field(default=None, description="Building address")
    total_floors: int = Field(..., ge=1, description="Number of floors above ground")
    basement_floors: int = Field(default=0, ge=0, description="Number of basement floors")
    total_area_sqm: float | None = Field(
        default=None, ge=0, description="Total building area in square meters"
    )

    floors: tuple[FloorConfig, ...] = Field(
        default_factory=tuple, description="Floor configurations"
    )
    systems: tuple[SystemConfig, ...] = Field(
        default_factory=tuple, description="Building system configurations"
    )

    default_update_interval: float = Field(
        default=5.0, ge=0.1, description="Default sensor update interval in seconds"
    )
    default_noise_level: float = Field(
        default=0.02, ge=0, le=1, description="Default noise level (0-1)"
    )
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("floors", "systems", mode="before")
    @classmethod
    def convert_to_tuple(cls, v: Any) -> tuple:
        if isinstance(v, list):
            return tuple(v)
        return v

    @property
    def total_sensors(self) -> int:
        """Total number of sensors in the building."""
        return sum(system.total_sensors for system in self.systems)

    @property
    def floor_range(self) -> range:
        """Range of floor numbers (including basements)."""
        return range(-self.basement_floors, self.total_floors + 1)

    def get_system(self, system: BuildingSystem) -> SystemConfig | None:
        """Get configuration for a specific building system."""
        for sys_config in self.systems:
            if sys_config.system == system:
                return sys_config
        return None

    def get_floor(self, floor_number: int) -> FloorConfig | None:
        """Get configuration for a specific floor."""
        for floor_config in self.floors:
            if floor_config.floor_number == floor_number:
                return floor_config
        return None

    def get_sensor_count(self, system: BuildingSystem) -> int:
        """Get sensor count for a specific system."""
        sys_config = self.get_system(system)
        return sys_config.total_sensors if sys_config else 0
