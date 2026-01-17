"""Security system sensors (510 sensors).

Motion detectors, access control, door contacts.
"""

import random
from datetime import datetime
from typing import ClassVar

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.base import BaseSensor, SensorBehavior, SensorConfig


class MotionDetector(BaseSensor):
    """Motion detection sensor (0/1).

    0 = no motion, 1 = motion detected.
    Similar to occupancy but for security zones.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.SECURITY
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.MOTION_DETECTOR
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Motion based on time with security focus."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Motion probability
        if weekday >= 5:  # Weekend
            if 10 <= hour < 16:
                prob = 0.15  # Some staff/security
            else:
                prob = 0.02  # Security patrols
        elif 8 <= hour < 18:  # Work hours
            prob = 0.7  # Normal activity
        elif 6 <= hour < 8 or 18 <= hour < 22:
            prob = 0.3  # Early/late workers
        else:
            prob = 0.02  # Night - security only

        return 1.0 if random.random() < prob else 0.0


class AccessControlSensor(BaseSensor):
    """Access control event sensor (0-3).

    0 = no event, 1 = valid access, 2 = invalid attempt, 3 = door forced.
    Tracks access events at secured doors.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.SECURITY
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.ACCESS_CONTROL
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Access events based on traffic patterns."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Event probability
        if weekday >= 5:
            event_prob = 0.05
        elif 8 <= hour < 9:  # Morning arrival rush
            event_prob = 0.8
        elif 9 <= hour < 12 or 14 <= hour < 17:
            event_prob = 0.3
        elif 12 <= hour < 14:  # Lunch traffic
            event_prob = 0.5
        elif 17 <= hour < 18:  # Evening departure
            event_prob = 0.7
        else:
            event_prob = 0.05

        if random.random() < event_prob:
            # 99% valid, 0.9% invalid, 0.1% forced
            roll = random.random()
            if roll < 0.99:
                return 1.0  # Valid access
            elif roll < 0.999:
                return 2.0  # Invalid attempt
            else:
                return 3.0  # Door forced (rare)
        return 0.0


class DoorContactSensor(BaseSensor):
    """Door contact/status sensor (0/1).

    0 = closed, 1 = open.
    Monitors door position for security.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.SECURITY
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.DOOR_CONTACT
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Door status - mostly closed, occasionally open."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Probability door is open
        if weekday >= 5:
            open_prob = 0.02
        elif 8 <= hour < 18:
            open_prob = 0.15  # More traffic, doors open more
        else:
            open_prob = 0.02

        return 1.0 if random.random() < open_prob else 0.0


class GlassBreakSensor(BaseSensor):
    """Glass break detection sensor (0/1).

    0 = normal, 1 = glass break detected.
    Extremely rare positive in normal operation.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.SECURITY
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.GLASS_BREAK
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Normally 0, only triggers during actual glass break."""
        return 0.0


class CCTVStatusSensor(BaseSensor):
    """CCTV camera status sensor (0-2).

    0 = offline, 1 = online/recording, 2 = motion detected.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.SECURITY
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.CCTV_STATUS
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """CCTV normally online (1), 2 when motion detected."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Motion probability
        if weekday >= 5:
            motion_prob = 0.1
        elif 8 <= hour < 18:
            motion_prob = 0.6
        else:
            motion_prob = 0.1

        if random.random() < motion_prob:
            return 2.0  # Motion detected
        return 1.0  # Online, no motion


def create_security_sensor(
    sensor_id: str,
    sensor_type: SensorType,
    floor: int | None = None,
    zone: str | None = None,
    location: str | None = None,
) -> BaseSensor:
    """Factory function to create security sensors."""
    config = SensorConfig(
        sensor_id=sensor_id,
        system=BuildingSystem.SECURITY,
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
    return ""


def _get_behavior(sensor_type: SensorType) -> SensorBehavior:
    behaviors = {
        SensorType.MOTION_DETECTOR: SensorBehavior(
            base_value=0, min_value=0, max_value=1, noise_std=0
        ),
        SensorType.ACCESS_CONTROL: SensorBehavior(
            base_value=0, min_value=0, max_value=3, noise_std=0
        ),
        SensorType.DOOR_CONTACT: SensorBehavior(
            base_value=0, min_value=0, max_value=1, noise_std=0
        ),
        SensorType.GLASS_BREAK: SensorBehavior(
            base_value=0, min_value=0, max_value=1, noise_std=0
        ),
        SensorType.CCTV_STATUS: SensorBehavior(
            base_value=1, min_value=0, max_value=2, noise_std=0
        ),
    }
    return behaviors.get(
        sensor_type, SensorBehavior(base_value=0, min_value=0, max_value=1, noise_std=0)
    )


def _get_sensor_class(sensor_type: SensorType) -> type[BaseSensor]:
    classes = {
        SensorType.MOTION_DETECTOR: MotionDetector,
        SensorType.ACCESS_CONTROL: AccessControlSensor,
        SensorType.DOOR_CONTACT: DoorContactSensor,
        SensorType.GLASS_BREAK: GlassBreakSensor,
        SensorType.CCTV_STATUS: CCTVStatusSensor,
    }
    return classes.get(sensor_type, MotionDetector)
