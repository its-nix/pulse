"""Smart room sensors (500 sensors).

Multi-sensor units combining temperature, humidity, occupancy.
"""

import random
from datetime import datetime
from typing import ClassVar

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.base import BaseSensor, SensorBehavior, SensorConfig


class MultiSensor(BaseSensor):
    """Multi-sensor unit combining temp, humidity, occupancy.

    Returns a composite value representing overall room conditions.
    For individual values, use the specific HVAC/Lighting sensors.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.SMART_ROOMS
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.MULTI_SENSOR
    DEFAULT_UNIT: ClassVar[str] = "index"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Composite room comfort index (0-100).

        Higher is better comfort.
        Based on temp, humidity, occupancy.
        """
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Temperature comfort (optimal 22°C)
        if 7 <= hour < 20:
            temp_comfort = 80  # Good setpoint
        else:
            temp_comfort = 60  # Setback

        # Humidity comfort (optimal 45-55%)
        humidity_comfort = 75

        # Occupancy appropriateness
        if weekday >= 5:
            occupancy_score = 70 if 10 <= hour < 16 else 60
        elif 9 <= hour < 17:
            occupancy_score = 90
        else:
            occupancy_score = 50

        # Composite
        comfort = (temp_comfort + humidity_comfort + occupancy_score) / 3
        return comfort


class RoomControllerSensor(BaseSensor):
    """Room automation controller status (0-3).

    0 = offline, 1 = idle, 2 = active, 3 = fault.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.SMART_ROOMS
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.ROOM_CONTROLLER
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Controller status based on activity."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Activity level
        if weekday >= 5:
            active_prob = 0.2
        elif 8 <= hour < 18:
            active_prob = 0.8
        else:
            active_prob = 0.3

        if random.random() < active_prob:
            return 2.0  # Active
        else:
            return 1.0  # Idle


def create_smart_room_sensor(
    sensor_id: str,
    sensor_type: SensorType,
    floor: int | None = None,
    zone: str | None = None,
    location: str | None = None,
) -> BaseSensor:
    """Factory function to create smart room sensors."""
    config = SensorConfig(
        sensor_id=sensor_id,
        system=BuildingSystem.SMART_ROOMS,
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
        SensorType.MULTI_SENSOR: "index",
        SensorType.ROOM_CONTROLLER: "",
    }
    return units.get(sensor_type, "")


def _get_behavior(sensor_type: SensorType) -> SensorBehavior:
    behaviors = {
        SensorType.MULTI_SENSOR: SensorBehavior(
            base_value=75, min_value=0, max_value=100, noise_std=2
        ),
        SensorType.ROOM_CONTROLLER: SensorBehavior(
            base_value=1, min_value=0, max_value=3, noise_std=0
        ),
    }
    return behaviors.get(
        sensor_type, SensorBehavior(base_value=50, min_value=0, max_value=100, noise_std=1)
    )


def _get_sensor_class(sensor_type: SensorType) -> type[BaseSensor]:
    classes = {
        SensorType.MULTI_SENSOR: MultiSensor,
        SensorType.ROOM_CONTROLLER: RoomControllerSensor,
    }
    return classes.get(sensor_type, MultiSensor)
