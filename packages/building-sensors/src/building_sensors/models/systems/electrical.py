"""Electrical system sensors (215 sensors).

Power meters, voltage/current sensors, THD monitoring.
"""

from datetime import datetime
from typing import ClassVar

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.base import BaseSensor, SensorBehavior, SensorConfig


class PowerMeterSensor(BaseSensor):
    """Power consumption meter (kW).

    Measures real-time electrical power consumption.
    Values correlate strongly with occupancy and time of day.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.ELECTRICAL
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.POWER_METER
    DEFAULT_UNIT: ClassVar[str] = "kW"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Compute power based on time of day and occupancy patterns."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Base load (always on: emergency systems, servers, etc.)
        base_load = self._behavior.base_value * 0.3

        # Occupancy factor
        if weekday >= 5:  # Weekend
            occupancy = 0.1
        elif 8 <= hour < 18:  # Business hours
            occupancy = 1.0
        elif 7 <= hour < 8 or 18 <= hour < 20:  # Transition
            occupancy = 0.5
        else:  # Night
            occupancy = 0.15

        # Variable load based on occupancy
        variable_load = (self._behavior.base_value - base_load) * occupancy

        return base_load + variable_load


class VoltageSensor(BaseSensor):
    """Voltage monitoring sensor (V).

    Monitors line voltage stability. Typically 220V or 380V.
    Very stable under normal conditions.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.ELECTRICAL
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.VOLTAGE_SENSOR
    DEFAULT_UNIT: ClassVar[str] = "V"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Voltage is very stable, slight variation with load."""
        hour = timestamp.hour

        # Slight voltage sag during peak hours (heavy load)
        if 10 <= hour < 16:
            load_factor = 0.995  # -0.5% during peak
        else:
            load_factor = 1.002  # +0.2% during off-peak

        return self._behavior.base_value * load_factor


class CurrentSensor(BaseSensor):
    """Current monitoring sensor (A).

    Measures electrical current draw.
    Follows power consumption patterns.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.ELECTRICAL
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.CURRENT_SENSOR
    DEFAULT_UNIT: ClassVar[str] = "A"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Current follows power patterns with some lag."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        if weekday >= 5:
            load_factor = 0.2
        elif 9 <= hour < 17:
            load_factor = 1.0
        elif 7 <= hour < 9:
            load_factor = 0.6
        elif 17 <= hour < 19:
            load_factor = 0.7
        else:
            load_factor = 0.25

        return self._behavior.base_value * load_factor


class THDSensor(BaseSensor):
    """Total Harmonic Distortion sensor (%).

    Measures power quality via harmonic content.
    Higher during periods of high non-linear load (VFDs, LEDs, etc.).
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.ELECTRICAL
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.THD_SENSOR
    DEFAULT_UNIT: ClassVar[str] = "%"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """THD increases with non-linear loads during business hours."""
        hour = timestamp.hour

        # Non-linear loads (VFDs, lighting) active during work hours
        if 9 <= hour < 17:
            load_factor = 1.3  # Higher THD
        elif 7 <= hour < 9 or 17 <= hour < 19:
            load_factor = 1.1
        else:
            load_factor = 0.8  # Lower THD at night

        return self._behavior.base_value * load_factor


class PowerFactorSensor(BaseSensor):
    """Power factor sensor (ratio 0-1).

    Measures ratio of real to apparent power.
    Should stay close to 1.0 with power factor correction.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.ELECTRICAL
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.POWER_FACTOR
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Power factor typically stable with slight variation."""
        hour = timestamp.hour

        # Inductive loads can reduce PF slightly during operation
        if 9 <= hour < 17:
            return self._behavior.base_value * 0.98
        else:
            return self._behavior.base_value


def create_electrical_sensor(
    sensor_id: str,
    sensor_type: SensorType,
    floor: int | None = None,
    zone: str | None = None,
    location: str | None = None,
) -> BaseSensor:
    """Factory function to create electrical sensors.

    Args:
        sensor_id: Unique sensor identifier.
        sensor_type: Type of electrical sensor.
        floor: Optional floor number.
        zone: Optional zone identifier.
        location: Optional location description.

    Returns:
        Configured electrical sensor.
    """
    config = SensorConfig(
        sensor_id=sensor_id,
        system=BuildingSystem.ELECTRICAL,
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
    """Get unit for sensor type."""
    units = {
        SensorType.POWER_METER: "kW",
        SensorType.VOLTAGE_SENSOR: "V",
        SensorType.CURRENT_SENSOR: "A",
        SensorType.THD_SENSOR: "%",
        SensorType.POWER_FACTOR: "",
    }
    return units.get(sensor_type, "")


def _get_behavior(sensor_type: SensorType) -> SensorBehavior:
    """Get default behavior for sensor type."""
    behaviors = {
        SensorType.POWER_METER: SensorBehavior(
            base_value=50.0, min_value=0, max_value=500, noise_std=1.0
        ),
        SensorType.VOLTAGE_SENSOR: SensorBehavior(
            base_value=220.0, min_value=200, max_value=240, noise_std=0.5
        ),
        SensorType.CURRENT_SENSOR: SensorBehavior(
            base_value=100.0, min_value=0, max_value=500, noise_std=2.0
        ),
        SensorType.THD_SENSOR: SensorBehavior(
            base_value=5.0, min_value=0, max_value=25, noise_std=0.3
        ),
        SensorType.POWER_FACTOR: SensorBehavior(
            base_value=0.95, min_value=0.7, max_value=1.0, noise_std=0.01
        ),
    }
    return behaviors.get(
        sensor_type,
        SensorBehavior(base_value=0, min_value=0, max_value=100, noise_std=1),
    )


def _get_sensor_class(sensor_type: SensorType) -> type[BaseSensor]:
    """Get sensor class for sensor type."""
    classes = {
        SensorType.POWER_METER: PowerMeterSensor,
        SensorType.VOLTAGE_SENSOR: VoltageSensor,
        SensorType.CURRENT_SENSOR: CurrentSensor,
        SensorType.THD_SENSOR: THDSensor,
        SensorType.POWER_FACTOR: PowerFactorSensor,
    }
    return classes.get(sensor_type, PowerMeterSensor)
