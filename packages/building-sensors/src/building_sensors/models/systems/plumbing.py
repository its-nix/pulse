"""Plumbing system sensors (185 sensors).

Water meters, leak detection, pressure monitoring.
"""

from datetime import datetime
from typing import ClassVar

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.base import BaseSensor, SensorBehavior, SensorConfig


class WaterMeter(BaseSensor):
    """Water flow meter (m³/h).

    Measures water consumption rate.
    Correlates with occupancy and specific events (restroom use, cleaning).
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.PLUMBING
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.WATER_METER
    DEFAULT_UNIT: ClassVar[str] = "m3/h"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Water flow follows occupancy patterns."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Base flow (building systems, etc.)
        base_flow = self._behavior.base_value * 0.1

        # Occupancy-driven consumption
        if weekday >= 5:  # Weekend
            occupancy = 0.1
        elif 8 <= hour < 9:  # Morning arrival
            occupancy = 1.2
        elif 9 <= hour < 12:
            occupancy = 0.8
        elif 12 <= hour < 14:  # Lunch time - higher usage
            occupancy = 1.3
        elif 14 <= hour < 17:
            occupancy = 0.7
        elif 17 <= hour < 18:  # Evening departure
            occupancy = 0.9
        else:
            occupancy = 0.05

        variable_flow = (self._behavior.base_value - base_flow) * occupancy

        return base_flow + variable_flow


class LeakDetector(BaseSensor):
    """Water leak detection sensor (0-100).

    0 = no leak detected, 100 = major leak.
    Normally at 0, spikes during leak events.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.PLUMBING
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.LEAK_DETECTOR
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Normally 0, only spikes during anomaly injection."""
        # Normal operation: no leak
        return 0.0


class WaterPressureSensor(BaseSensor):
    """Water pressure sensor (bar).

    Measures water supply pressure.
    Should remain relatively stable.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.PLUMBING
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.WATER_PRESSURE
    DEFAULT_UNIT: ClassVar[str] = "bar"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Pressure slightly lower during peak usage."""
        hour = timestamp.hour

        # Slight pressure drop during peak hours
        if 8 <= hour < 10 or 12 <= hour < 14:
            load_factor = 0.95
        else:
            load_factor = 1.0

        return self._behavior.base_value * load_factor


class TankLevelSensor(BaseSensor):
    """Water tank level sensor (%).

    Measures water storage tank level.
    Follows fill/drain cycles.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.PLUMBING
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.TANK_LEVEL
    DEFAULT_UNIT: ClassVar[str] = "%"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Tank level fluctuates with usage and refill cycles."""
        hour = timestamp.hour

        # Simulate fill/drain cycle
        # Morning: draining (high usage)
        # Night: refilling
        if 6 <= hour < 12:
            # Draining
            progress = (hour - 6) / 6  # 0 to 1
            level = 90 - (progress * 30)  # 90% to 60%
        elif 12 <= hour < 18:
            # Stable with some drain
            level = 60 - ((hour - 12) * 2)  # 60% to 48%
        else:
            # Refilling overnight
            if hour >= 18:
                progress = (hour - 18) / 6
            else:
                progress = (hour + 6) / 6
            level = 50 + (progress * 40)  # 50% to 90%

        return max(self._behavior.min_value, min(self._behavior.max_value, level))


class WaterTemperatureSensor(BaseSensor):
    """Hot water temperature sensor (Celsius).

    Measures hot water supply temperature.
    Should remain at setpoint.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.PLUMBING
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.WATER_TEMPERATURE
    DEFAULT_UNIT: ClassVar[str] = "C"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Hot water temp stable around setpoint."""
        # Slight variation during high demand
        hour = timestamp.hour

        if 8 <= hour < 10 or 12 <= hour < 14:
            # High demand - slight temp drop
            return self._behavior.base_value * 0.98
        else:
            return self._behavior.base_value


def create_plumbing_sensor(
    sensor_id: str,
    sensor_type: SensorType,
    floor: int | None = None,
    zone: str | None = None,
    location: str | None = None,
) -> BaseSensor:
    """Factory function to create plumbing sensors."""
    config = SensorConfig(
        sensor_id=sensor_id,
        system=BuildingSystem.PLUMBING,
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
        SensorType.WATER_METER: "m3/h",
        SensorType.LEAK_DETECTOR: "",
        SensorType.WATER_PRESSURE: "bar",
        SensorType.TANK_LEVEL: "%",
        SensorType.WATER_TEMPERATURE: "C",
    }
    return units.get(sensor_type, "")


def _get_behavior(sensor_type: SensorType) -> SensorBehavior:
    behaviors = {
        SensorType.WATER_METER: SensorBehavior(
            base_value=5.0, min_value=0, max_value=50, noise_std=0.3
        ),
        SensorType.LEAK_DETECTOR: SensorBehavior(
            base_value=0, min_value=0, max_value=100, noise_std=0
        ),
        SensorType.WATER_PRESSURE: SensorBehavior(
            base_value=4.0, min_value=1, max_value=8, noise_std=0.1
        ),
        SensorType.TANK_LEVEL: SensorBehavior(
            base_value=70.0, min_value=10, max_value=100, noise_std=1
        ),
        SensorType.WATER_TEMPERATURE: SensorBehavior(
            base_value=55.0, min_value=40, max_value=70, noise_std=0.5
        ),
    }
    return behaviors.get(
        sensor_type, SensorBehavior(base_value=0, min_value=0, max_value=100, noise_std=0.5)
    )


def _get_sensor_class(sensor_type: SensorType) -> type[BaseSensor]:
    classes = {
        SensorType.WATER_METER: WaterMeter,
        SensorType.LEAK_DETECTOR: LeakDetector,
        SensorType.WATER_PRESSURE: WaterPressureSensor,
        SensorType.TANK_LEVEL: TankLevelSensor,
        SensorType.WATER_TEMPERATURE: WaterTemperatureSensor,
    }
    return classes.get(sensor_type, WaterMeter)
