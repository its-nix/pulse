"""Other building sensors (718 sensors).

Kitchen equipment, waste management, irrigation, solar panels, generators.
"""

import random
from datetime import datetime
from typing import ClassVar

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.base import BaseSensor, SensorBehavior, SensorConfig


class KitchenSensor(BaseSensor):
    """Kitchen equipment sensor (temperature, usage).

    Monitors commercial kitchen equipment status.
    Active during meal times.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.OTHER
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.KITCHEN_SENSOR
    DEFAULT_UNIT: ClassVar[str] = "C"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Kitchen equipment temperature."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Meal preparation times
        if weekday >= 5:  # Weekend
            if 11 <= hour < 14:  # Lunch only
                operation = 0.6
            else:
                operation = 0.1
        elif 7 <= hour < 9:  # Breakfast
            operation = 0.8
        elif 11 <= hour < 14:  # Lunch
            operation = 1.0
        elif 17 <= hour < 19:  # Dinner (if applicable)
            operation = 0.5
        else:
            operation = 0.1  # Idle/standby

        # Temperature when active (stove, oven, etc.)
        return self._behavior.base_value * operation


class WasteMonitor(BaseSensor):
    """Waste container level sensor (%).

    0% = empty, 100% = full.
    Fills gradually, empties when collected.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.OTHER
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.WASTE_MONITOR
    DEFAULT_UNIT: ClassVar[str] = "%"

    def __init__(self, config: SensorConfig, behavior: SensorBehavior, **kwargs):
        super().__init__(config, behavior, **kwargs)
        self._fill_rate = 0.5  # % per hour during business

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Waste level accumulates over time."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Simulate collection early morning
        if hour == 6:
            return 5.0  # Just collected

        # Accumulation during business hours
        if weekday >= 5:
            fill_rate = self._fill_rate * 0.2
        elif 8 <= hour < 18:
            fill_rate = self._fill_rate
        else:
            fill_rate = self._fill_rate * 0.1

        current = self._last_value if self._last_value > 0 else 5.0
        new_level = min(100, current + fill_rate)

        return new_level


class IrrigationSensor(BaseSensor):
    """Irrigation system flow sensor (L/min).

    Measures water flow during irrigation cycles.
    Typically runs early morning and evening.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.OTHER
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.IRRIGATION_SENSOR
    DEFAULT_UNIT: ClassVar[str] = "L/min"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Irrigation runs on schedule."""
        hour = timestamp.hour
        month = timestamp.month

        # Seasonal adjustment
        if month in (6, 7, 8):  # Summer - more irrigation
            seasonal_factor = 1.3
        elif month in (12, 1, 2):  # Winter - less irrigation
            seasonal_factor = 0.5
        else:
            seasonal_factor = 1.0

        # Schedule: early morning and evening
        if 5 <= hour < 7:  # Morning cycle
            operation = 1.0
        elif 18 <= hour < 20:  # Evening cycle
            operation = 0.8
        else:
            operation = 0.0

        return self._behavior.base_value * operation * seasonal_factor


class SolarPanelSensor(BaseSensor):
    """Solar panel output sensor (kW).

    Measures solar power generation.
    Follows sun intensity throughout day.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.OTHER
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.SOLAR_PANEL
    DEFAULT_UNIT: ClassVar[str] = "kW"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Solar output follows sun position."""
        hour = timestamp.hour
        month = timestamp.month
        import math

        # Day length and intensity vary by season
        if month in (6, 7, 8):  # Summer
            sunrise, sunset = 5.5, 20.0
            max_output = self._behavior.max_value
        elif month in (12, 1, 2):  # Winter
            sunrise, sunset = 7.0, 17.0
            max_output = self._behavior.max_value * 0.5
        else:
            sunrise, sunset = 6.0, 18.5
            max_output = self._behavior.max_value * 0.75

        # Night
        if hour < sunrise or hour > sunset:
            return 0.0

        # Day - sinusoidal output peaking at solar noon
        day_progress = (hour - sunrise) / (sunset - sunrise)
        sun_factor = math.sin(day_progress * math.pi)

        return max_output * sun_factor


class BatteryStatusSensor(BaseSensor):
    """Battery storage status sensor (%).

    For backup power or solar storage.
    Charges/discharges based on grid and solar availability.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.OTHER
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.BATTERY_STATUS
    DEFAULT_UNIT: ClassVar[str] = "%"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Battery state of charge."""
        hour = timestamp.hour

        # Simplified: charge during day, discharge at night
        if 8 <= hour < 18:
            # Charging from solar
            target = 90
        else:
            # Discharging or standby
            target = 70

        # Gradual movement toward target
        current = self._last_value if self._last_value > 0 else 75
        return current + (target - current) * 0.1


class GeneratorStatusSensor(BaseSensor):
    """Backup generator status sensor (0-3).

    0 = off, 1 = standby, 2 = running, 3 = fault.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.OTHER
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.GENERATOR_STATUS
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Generator normally in standby."""
        # Normally standby (1), only runs during power outages
        return 1.0


def create_other_sensor(
    sensor_id: str,
    sensor_type: SensorType,
    floor: int | None = None,
    zone: str | None = None,
    location: str | None = None,
) -> BaseSensor:
    """Factory function to create other system sensors."""
    config = SensorConfig(
        sensor_id=sensor_id,
        system=BuildingSystem.OTHER,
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
        SensorType.KITCHEN_SENSOR: "C",
        SensorType.WASTE_MONITOR: "%",
        SensorType.IRRIGATION_SENSOR: "L/min",
        SensorType.SOLAR_PANEL: "kW",
        SensorType.BATTERY_STATUS: "%",
        SensorType.GENERATOR_STATUS: "",
    }
    return units.get(sensor_type, "")


def _get_behavior(sensor_type: SensorType) -> SensorBehavior:
    behaviors = {
        SensorType.KITCHEN_SENSOR: SensorBehavior(
            base_value=80.0, min_value=20, max_value=200, noise_std=3
        ),
        SensorType.WASTE_MONITOR: SensorBehavior(
            base_value=50, min_value=0, max_value=100, noise_std=2
        ),
        SensorType.IRRIGATION_SENSOR: SensorBehavior(
            base_value=15.0, min_value=0, max_value=50, noise_std=1
        ),
        SensorType.SOLAR_PANEL: SensorBehavior(
            base_value=25.0, min_value=0, max_value=50, noise_std=1
        ),
        SensorType.BATTERY_STATUS: SensorBehavior(
            base_value=75, min_value=10, max_value=100, noise_std=2
        ),
        SensorType.GENERATOR_STATUS: SensorBehavior(
            base_value=1, min_value=0, max_value=3, noise_std=0
        ),
    }
    return behaviors.get(
        sensor_type, SensorBehavior(base_value=50, min_value=0, max_value=100, noise_std=1)
    )


def _get_sensor_class(sensor_type: SensorType) -> type[BaseSensor]:
    classes = {
        SensorType.KITCHEN_SENSOR: KitchenSensor,
        SensorType.WASTE_MONITOR: WasteMonitor,
        SensorType.IRRIGATION_SENSOR: IrrigationSensor,
        SensorType.SOLAR_PANEL: SolarPanelSensor,
        SensorType.BATTERY_STATUS: BatteryStatusSensor,
        SensorType.GENERATOR_STATUS: GeneratorStatusSensor,
    }
    return classes.get(sensor_type, KitchenSensor)
