"""Fire safety system sensors (2,770 sensors).

Smoke detectors, heat sensors, sprinkler monitoring.
"""

from datetime import datetime
from typing import ClassVar

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.base import BaseSensor, SensorBehavior, SensorConfig


class SmokeDetector(BaseSensor):
    """Smoke detection sensor (0-100).

    0 = clear, 100 = dense smoke.
    Normally at 0, only spikes during fire events.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.FIRE_SAFETY
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.SMOKE_DETECTOR
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Normally 0 (clear), small baseline noise."""
        # Normal: no smoke, but tiny fluctuations
        return 0.0


class HeatDetector(BaseSensor):
    """Heat detection sensor (Celsius).

    Measures ambient temperature for fire detection.
    Alarms at ~57-77°C depending on type.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.FIRE_SAFETY
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.HEAT_DETECTOR
    DEFAULT_UNIT: ClassVar[str] = "C"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Follows ambient temperature, slightly warmer near ceiling."""
        hour = timestamp.hour
        month = timestamp.month

        # Base ambient (room temp + ceiling heat stratification)
        if month in (6, 7, 8):  # Summer
            base = 26
        elif month in (12, 1, 2):  # Winter
            base = 22
        else:
            base = 24

        # Slight variation during occupied hours (body heat, equipment)
        if 9 <= hour < 17:
            base += 1.5

        return base


class SprinklerMonitor(BaseSensor):
    """Sprinkler system status sensor (0/1).

    0 = standby (normal), 1 = activated.
    Monitors sprinkler valve or flow switch.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.FIRE_SAFETY
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.SPRINKLER_MONITOR
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Normally 0 (standby), only activates during fire."""
        return 0.0


class FireDoorSensor(BaseSensor):
    """Fire door status sensor (0/1).

    0 = closed (safe), 1 = open.
    Fire doors should remain closed.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.FIRE_SAFETY
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.FIRE_DOOR_STATUS
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Fire doors should be closed (0)."""
        return 0.0


class FireAlarmStatus(BaseSensor):
    """Fire alarm panel status (0-3).

    0 = normal, 1 = supervisory, 2 = trouble, 3 = alarm.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.FIRE_SAFETY
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.FIRE_ALARM_STATUS
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Normally 0 (normal status)."""
        return 0.0


class EmergencyExitSensor(BaseSensor):
    """Emergency exit status sensor (0/1).

    0 = clear/accessible, 1 = blocked/obstructed.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.FIRE_SAFETY
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.EMERGENCY_EXIT
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Exits should be clear (0)."""
        return 0.0


def create_fire_safety_sensor(
    sensor_id: str,
    sensor_type: SensorType,
    floor: int | None = None,
    zone: str | None = None,
    location: str | None = None,
) -> BaseSensor:
    """Factory function to create fire safety sensors."""
    config = SensorConfig(
        sensor_id=sensor_id,
        system=BuildingSystem.FIRE_SAFETY,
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
        SensorType.SMOKE_DETECTOR: "",
        SensorType.HEAT_DETECTOR: "C",
        SensorType.SPRINKLER_MONITOR: "",
        SensorType.FIRE_DOOR_STATUS: "",
        SensorType.FIRE_ALARM_STATUS: "",
        SensorType.EMERGENCY_EXIT: "",
    }
    return units.get(sensor_type, "")


def _get_behavior(sensor_type: SensorType) -> SensorBehavior:
    behaviors = {
        SensorType.SMOKE_DETECTOR: SensorBehavior(
            base_value=0, min_value=0, max_value=100, noise_std=0.1
        ),
        SensorType.HEAT_DETECTOR: SensorBehavior(
            base_value=24.0, min_value=10, max_value=100, noise_std=0.3
        ),
        SensorType.SPRINKLER_MONITOR: SensorBehavior(
            base_value=0, min_value=0, max_value=1, noise_std=0
        ),
        SensorType.FIRE_DOOR_STATUS: SensorBehavior(
            base_value=0, min_value=0, max_value=1, noise_std=0
        ),
        SensorType.FIRE_ALARM_STATUS: SensorBehavior(
            base_value=0, min_value=0, max_value=3, noise_std=0
        ),
        SensorType.EMERGENCY_EXIT: SensorBehavior(
            base_value=0, min_value=0, max_value=1, noise_std=0
        ),
    }
    return behaviors.get(
        sensor_type, SensorBehavior(base_value=0, min_value=0, max_value=100, noise_std=0)
    )


def _get_sensor_class(sensor_type: SensorType) -> type[BaseSensor]:
    classes = {
        SensorType.SMOKE_DETECTOR: SmokeDetector,
        SensorType.HEAT_DETECTOR: HeatDetector,
        SensorType.SPRINKLER_MONITOR: SprinklerMonitor,
        SensorType.FIRE_DOOR_STATUS: FireDoorSensor,
        SensorType.FIRE_ALARM_STATUS: FireAlarmStatus,
        SensorType.EMERGENCY_EXIT: EmergencyExitSensor,
    }
    return classes.get(sensor_type, SmokeDetector)
