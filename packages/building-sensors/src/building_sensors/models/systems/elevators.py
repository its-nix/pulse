"""Elevator system sensors (100 sensors).

Position, door, load, and speed sensors.
"""

from datetime import datetime
from typing import ClassVar

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.base import BaseSensor, SensorBehavior, SensorConfig


class ElevatorPositionSensor(BaseSensor):
    """Elevator position sensor (floor number).

    Reports current elevator car position.
    Cycles through floors based on usage patterns.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.ELEVATORS
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.ELEVATOR_POSITION
    DEFAULT_UNIT: ClassVar[str] = "floor"

    def __init__(self, config: SensorConfig, behavior: SensorBehavior, **kwargs):
        super().__init__(config, behavior, **kwargs)
        self._direction = 1  # 1 = up, -1 = down
        self._dwell_count = 0

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Simulate elevator moving between floors."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Usage factor affects movement frequency
        if weekday >= 5:
            usage = 0.2
        elif 8 <= hour < 9 or 17 <= hour < 18:  # Rush hours
            usage = 1.0
        elif 9 <= hour < 17:
            usage = 0.6
        else:
            usage = 0.1

        # Simulate movement
        import random
        if random.random() < usage * 0.3:  # Move probability
            if self._dwell_count > 0:
                self._dwell_count -= 1
                return self._last_value

            # Move to next floor
            next_floor = self._last_value + self._direction

            # Check bounds (assuming -8 to 42 for Poalim Center)
            if next_floor > 42:
                self._direction = -1
                next_floor = 42
            elif next_floor < -8:
                self._direction = 1
                next_floor = -8

            # Random direction change at some floors
            if random.random() < 0.1:
                self._direction *= -1

            # Dwell at floor
            self._dwell_count = random.randint(2, 5)

            return float(next_floor)

        return self._last_value


class ElevatorDoorSensor(BaseSensor):
    """Elevator door status sensor (0-2).

    0 = closed, 1 = opening/closing, 2 = fully open.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.ELEVATORS
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.ELEVATOR_DOOR
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Door status based on elevator activity."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        import random

        # Activity level
        if weekday >= 5:
            activity = 0.1
        elif 8 <= hour < 9 or 17 <= hour < 18:
            activity = 0.7
        elif 9 <= hour < 17:
            activity = 0.4
        else:
            activity = 0.05

        roll = random.random()
        if roll < activity * 0.3:
            return 2.0  # Fully open
        elif roll < activity * 0.5:
            return 1.0  # Opening/closing
        else:
            return 0.0  # Closed


class ElevatorLoadSensor(BaseSensor):
    """Elevator load sensor (kg).

    Measures passenger weight in elevator car.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.ELEVATORS
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.ELEVATOR_LOAD
    DEFAULT_UNIT: ClassVar[str] = "kg"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Load varies with occupancy."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        import random

        # Average person weight ~75kg
        # Load = number of people * avg weight

        if weekday >= 5:
            avg_people = random.randint(0, 2)
        elif 8 <= hour < 9 or 17 <= hour < 18:  # Rush
            avg_people = random.randint(4, 8)
        elif 9 <= hour < 17:
            avg_people = random.randint(2, 5)
        else:
            avg_people = random.randint(0, 1)

        return float(avg_people * 75 + random.randint(-20, 20))


class ElevatorSpeedSensor(BaseSensor):
    """Elevator speed sensor (m/s).

    Measures elevator car velocity.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.ELEVATORS
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.ELEVATOR_SPEED
    DEFAULT_UNIT: ClassVar[str] = "m/s"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Speed varies during movement."""
        import random

        # Typical elevator speed 1-4 m/s
        # 0 when stopped, ramps up/down during movement

        if random.random() < 0.3:  # Moving
            return random.uniform(1.5, 3.5)
        else:  # Stopped
            return 0.0


class ElevatorStatusSensor(BaseSensor):
    """Elevator operational status (0-3).

    0 = idle, 1 = moving, 2 = maintenance, 3 = fault.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.ELEVATORS
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.ELEVATOR_STATUS
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Status based on activity."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        import random

        # Activity determines idle vs moving
        if weekday >= 5:
            activity = 0.1
        elif 8 <= hour < 9 or 17 <= hour < 18:
            activity = 0.8
        elif 9 <= hour < 17:
            activity = 0.5
        else:
            activity = 0.05

        if random.random() < activity:
            return 1.0  # Moving
        else:
            return 0.0  # Idle


def create_elevator_sensor(
    sensor_id: str,
    sensor_type: SensorType,
    floor: int | None = None,
    zone: str | None = None,
    location: str | None = None,
) -> BaseSensor:
    """Factory function to create elevator sensors."""
    config = SensorConfig(
        sensor_id=sensor_id,
        system=BuildingSystem.ELEVATORS,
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
        SensorType.ELEVATOR_POSITION: "floor",
        SensorType.ELEVATOR_DOOR: "",
        SensorType.ELEVATOR_LOAD: "kg",
        SensorType.ELEVATOR_SPEED: "m/s",
        SensorType.ELEVATOR_STATUS: "",
    }
    return units.get(sensor_type, "")


def _get_behavior(sensor_type: SensorType) -> SensorBehavior:
    behaviors = {
        SensorType.ELEVATOR_POSITION: SensorBehavior(
            base_value=0, min_value=-8, max_value=42, noise_std=0
        ),
        SensorType.ELEVATOR_DOOR: SensorBehavior(
            base_value=0, min_value=0, max_value=2, noise_std=0
        ),
        SensorType.ELEVATOR_LOAD: SensorBehavior(
            base_value=300, min_value=0, max_value=1000, noise_std=10
        ),
        SensorType.ELEVATOR_SPEED: SensorBehavior(
            base_value=2.5, min_value=0, max_value=5, noise_std=0.1
        ),
        SensorType.ELEVATOR_STATUS: SensorBehavior(
            base_value=0, min_value=0, max_value=3, noise_std=0
        ),
    }
    return behaviors.get(
        sensor_type, SensorBehavior(base_value=0, min_value=0, max_value=100, noise_std=0)
    )


def _get_sensor_class(sensor_type: SensorType) -> type[BaseSensor]:
    classes = {
        SensorType.ELEVATOR_POSITION: ElevatorPositionSensor,
        SensorType.ELEVATOR_DOOR: ElevatorDoorSensor,
        SensorType.ELEVATOR_LOAD: ElevatorLoadSensor,
        SensorType.ELEVATOR_SPEED: ElevatorSpeedSensor,
        SensorType.ELEVATOR_STATUS: ElevatorStatusSensor,
    }
    return classes.get(sensor_type, ElevatorPositionSensor)
