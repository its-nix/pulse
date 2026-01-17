"""Parking system sensors (510 sensors).

Occupancy sensors, LPR cameras, barrier controls.
"""

import random
from datetime import datetime
from typing import ClassVar

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.base import BaseSensor, SensorBehavior, SensorConfig


class ParkingOccupancySensor(BaseSensor):
    """Parking space occupancy sensor (0/1).

    0 = vacant, 1 = occupied.
    Follows arrival/departure patterns.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.PARKING
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.PARKING_OCCUPANCY
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Occupancy follows work hours."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Occupancy probability
        if weekday >= 5:  # Weekend
            prob = 0.15  # Minimal parking usage
        elif 9 <= hour < 17:  # Work hours
            prob = 0.85  # Most spaces occupied
        elif 7 <= hour < 9:  # Morning arrival
            # Gradual fill-up
            progress = (hour - 7) / 2
            prob = 0.3 + (0.55 * progress)
        elif 17 <= hour < 19:  # Evening departure
            # Gradual emptying
            progress = (hour - 17) / 2
            prob = 0.85 - (0.60 * progress)
        else:  # Night
            prob = 0.10

        return 1.0 if random.random() < prob else 0.0


class LPRCamera(BaseSensor):
    """License Plate Recognition camera event sensor (0-2).

    0 = no event, 1 = entry detected, 2 = exit detected.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.PARKING
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.LPR_CAMERA
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """LPR events based on traffic."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Event probability
        if weekday >= 5:
            event_prob = 0.03
        elif 7 <= hour < 9:  # Morning arrivals
            event_prob = 0.4
            # More entries than exits
            if random.random() < event_prob:
                return 1.0 if random.random() < 0.8 else 2.0
        elif 17 <= hour < 19:  # Evening departures
            event_prob = 0.4
            # More exits than entries
            if random.random() < event_prob:
                return 2.0 if random.random() < 0.8 else 1.0
        elif 9 <= hour < 17:
            event_prob = 0.1
        else:
            event_prob = 0.02

        if random.random() < event_prob:
            return 1.0 if random.random() < 0.5 else 2.0
        return 0.0


class ParkingBarrierSensor(BaseSensor):
    """Parking barrier/gate status (0-2).

    0 = closed, 1 = opening/closing, 2 = open.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.PARKING
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.PARKING_BARRIER
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Barrier follows traffic patterns."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Activity probability
        if weekday >= 5:
            activity = 0.05
        elif 7 <= hour < 9 or 17 <= hour < 19:  # Rush hours
            activity = 0.5
        elif 9 <= hour < 17:
            activity = 0.15
        else:
            activity = 0.02

        roll = random.random()
        if roll < activity * 0.3:
            return 2.0  # Open
        elif roll < activity * 0.5:
            return 1.0  # Opening/closing
        else:
            return 0.0  # Closed


class ParkingGuidanceSensor(BaseSensor):
    """Parking guidance display sensor (0-100).

    Reports available parking spots count.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.PARKING
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.PARKING_GUIDANCE
    DEFAULT_UNIT: ClassVar[str] = "spaces"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Available spaces inverse of occupancy."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Assume 100 total spaces (example)
        total_spaces = 100

        # Occupied spaces
        if weekday >= 5:
            occupied = int(total_spaces * 0.15)
        elif 9 <= hour < 17:
            occupied = int(total_spaces * 0.85)
        elif 7 <= hour < 9:
            progress = (hour - 7) / 2
            occupied = int(total_spaces * (0.3 + 0.55 * progress))
        elif 17 <= hour < 19:
            progress = (hour - 17) / 2
            occupied = int(total_spaces * (0.85 - 0.60 * progress))
        else:
            occupied = int(total_spaces * 0.10)

        available = total_spaces - occupied
        return float(available + random.randint(-3, 3))


def create_parking_sensor(
    sensor_id: str,
    sensor_type: SensorType,
    floor: int | None = None,
    zone: str | None = None,
    location: str | None = None,
) -> BaseSensor:
    """Factory function to create parking sensors."""
    config = SensorConfig(
        sensor_id=sensor_id,
        system=BuildingSystem.PARKING,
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
        SensorType.PARKING_OCCUPANCY: "",
        SensorType.LPR_CAMERA: "",
        SensorType.PARKING_BARRIER: "",
        SensorType.PARKING_GUIDANCE: "spaces",
    }
    return units.get(sensor_type, "")


def _get_behavior(sensor_type: SensorType) -> SensorBehavior:
    behaviors = {
        SensorType.PARKING_OCCUPANCY: SensorBehavior(
            base_value=0, min_value=0, max_value=1, noise_std=0
        ),
        SensorType.LPR_CAMERA: SensorBehavior(
            base_value=0, min_value=0, max_value=2, noise_std=0
        ),
        SensorType.PARKING_BARRIER: SensorBehavior(
            base_value=0, min_value=0, max_value=2, noise_std=0
        ),
        SensorType.PARKING_GUIDANCE: SensorBehavior(
            base_value=50, min_value=0, max_value=100, noise_std=2
        ),
    }
    return behaviors.get(
        sensor_type, SensorBehavior(base_value=0, min_value=0, max_value=1, noise_std=0)
    )


def _get_sensor_class(sensor_type: SensorType) -> type[BaseSensor]:
    classes = {
        SensorType.PARKING_OCCUPANCY: ParkingOccupancySensor,
        SensorType.LPR_CAMERA: LPRCamera,
        SensorType.PARKING_BARRIER: ParkingBarrierSensor,
        SensorType.PARKING_GUIDANCE: ParkingGuidanceSensor,
    }
    return classes.get(sensor_type, ParkingOccupancySensor)
