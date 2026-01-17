"""Lighting system sensors (2,210 sensors).

Occupancy sensors, daylight sensors, emergency lighting.
"""

import random
from datetime import datetime
from typing import ClassVar

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.base import BaseSensor, SensorBehavior, SensorConfig


class OccupancySensor(BaseSensor):
    """Occupancy/motion detection sensor (0/1).

    0 = unoccupied, 1 = occupied.
    Follows realistic occupancy patterns with randomness.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.LIGHTING
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.OCCUPANCY_SENSOR
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Occupancy based on time with probabilistic variation."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Probability of occupancy
        if weekday >= 5:  # Weekend
            prob = 0.05
        elif 9 <= hour < 17:  # Core hours
            prob = 0.85
        elif 8 <= hour < 9:  # Arrival
            prob = 0.6
        elif 17 <= hour < 19:  # Departure
            prob = 0.4
        elif 7 <= hour < 8 or 19 <= hour < 20:
            prob = 0.2
        else:
            prob = 0.02

        # Random determination based on probability
        return 1.0 if random.random() < prob else 0.0


class DaylightSensor(BaseSensor):
    """Daylight level sensor (lux).

    Measures ambient light from windows/skylights.
    Follows sun position and weather patterns.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.LIGHTING
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.DAYLIGHT_SENSOR
    DEFAULT_UNIT: ClassVar[str] = "lux"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Daylight based on time of day and season."""
        hour = timestamp.hour
        month = timestamp.month
        import math

        # Sunrise/sunset times vary by season (simplified)
        if month in (6, 7, 8):  # Summer
            sunrise, sunset = 5.5, 20.5
            max_lux = self._behavior.max_value
        elif month in (12, 1, 2):  # Winter
            sunrise, sunset = 7.5, 17.0
            max_lux = self._behavior.max_value * 0.6
        else:  # Spring/Fall
            sunrise, sunset = 6.5, 18.5
            max_lux = self._behavior.max_value * 0.8

        # Night
        if hour < sunrise or hour > sunset:
            return 0.0

        # Day - sinusoidal pattern peaking at noon
        day_progress = (hour - sunrise) / (sunset - sunrise)
        sun_factor = math.sin(day_progress * math.pi)

        return max_lux * sun_factor


class EmergencyLightSensor(BaseSensor):
    """Emergency lighting status sensor (0-2).

    0 = off (normal), 1 = on (power failure/test), 2 = fault.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.LIGHTING
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.EMERGENCY_LIGHT
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Normally off (0), only on during power failure or test."""
        return 0.0


class LightLevelSensor(BaseSensor):
    """Indoor light level sensor (lux).

    Measures combined artificial + natural light.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.LIGHTING
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.LIGHT_LEVEL
    DEFAULT_UNIT: ClassVar[str] = "lux"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Light level based on occupancy and time."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Artificial lighting during occupied hours
        if weekday >= 5:  # Weekend
            if 10 <= hour < 18:
                artificial = 200  # Some activity
            else:
                artificial = 50  # Emergency/security only
        elif 7 <= hour < 20:  # Weekday work hours
            artificial = 400  # Office standard
        elif 6 <= hour < 7 or 20 <= hour < 21:
            artificial = 200  # Transition
        else:
            artificial = 50  # Night security

        return float(artificial)


class LightSwitchSensor(BaseSensor):
    """Light switch/circuit status (0/1).

    0 = off, 1 = on.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.LIGHTING
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.LIGHT_SWITCH
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Light status based on schedule."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        if weekday >= 5:  # Weekend
            return 1.0 if 10 <= hour < 16 else 0.0
        elif 7 <= hour < 20:
            return 1.0
        else:
            return 0.0


def create_lighting_sensor(
    sensor_id: str,
    sensor_type: SensorType,
    floor: int | None = None,
    zone: str | None = None,
    location: str | None = None,
) -> BaseSensor:
    """Factory function to create lighting sensors."""
    config = SensorConfig(
        sensor_id=sensor_id,
        system=BuildingSystem.LIGHTING,
        sensor_type=sensor_type,
        floor=floor,
        zone=zone,
        location=location,
        unit=_get_unit(sensor_type),
    )

    behavior = _get_behavior(sensor_type)
    sensor_class = _get_sensor_class(sensor_type)
    return sensor_class(config=config, behavior=behavior)


def _get_unit(sensor_type: SensorType) -> str:
    units = {
        SensorType.OCCUPANCY_SENSOR: "",
        SensorType.DAYLIGHT_SENSOR: "lux",
        SensorType.EMERGENCY_LIGHT: "",
        SensorType.LIGHT_LEVEL: "lux",
        SensorType.LIGHT_SWITCH: "",
    }
    return units.get(sensor_type, "")


def _get_behavior(sensor_type: SensorType) -> SensorBehavior:
    behaviors = {
        SensorType.OCCUPANCY_SENSOR: SensorBehavior(
            base_value=0, min_value=0, max_value=1, noise_std=0
        ),
        SensorType.DAYLIGHT_SENSOR: SensorBehavior(
            base_value=500, min_value=0, max_value=10000, noise_std=50
        ),
        SensorType.EMERGENCY_LIGHT: SensorBehavior(
            base_value=0, min_value=0, max_value=2, noise_std=0
        ),
        SensorType.LIGHT_LEVEL: SensorBehavior(
            base_value=400, min_value=0, max_value=2000, noise_std=20
        ),
        SensorType.LIGHT_SWITCH: SensorBehavior(
            base_value=0, min_value=0, max_value=1, noise_std=0
        ),
    }
    return behaviors.get(
        sensor_type, SensorBehavior(base_value=0, min_value=0, max_value=100, noise_std=0)
    )


def _get_sensor_class(sensor_type: SensorType) -> type[BaseSensor]:
    classes = {
        SensorType.OCCUPANCY_SENSOR: OccupancySensor,
        SensorType.DAYLIGHT_SENSOR: DaylightSensor,
        SensorType.EMERGENCY_LIGHT: EmergencyLightSensor,
        SensorType.LIGHT_LEVEL: LightLevelSensor,
        SensorType.LIGHT_SWITCH: LightSwitchSensor,
    }
    return classes.get(sensor_type, OccupancySensor)
