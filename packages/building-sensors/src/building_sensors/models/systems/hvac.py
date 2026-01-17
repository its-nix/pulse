"""HVAC system sensors (1,100 sensors).

Temperature, humidity, CO2, airflow, pressure monitoring.
"""

from datetime import datetime
from typing import ClassVar

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.base import BaseSensor, SensorBehavior, SensorConfig


class TemperatureSensor(BaseSensor):
    """Indoor temperature sensor (Celsius).

    Measures zone/room temperature.
    Follows setpoint schedules and occupancy patterns.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.HVAC
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.TEMPERATURE
    DEFAULT_UNIT: ClassVar[str] = "C"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Temperature follows setpoint schedule with thermal lag."""
        hour = timestamp.hour

        # Setpoint schedule
        if 7 <= hour < 20:
            setpoint = 22.0  # Occupied
        else:
            setpoint = 18.0  # Setback

        # Thermal lag: slowly approach setpoint
        current = self._last_value if self._last_value else setpoint
        lag_factor = 0.1  # 10% movement toward setpoint per reading

        return current + (setpoint - current) * lag_factor


class HumiditySensor(BaseSensor):
    """Relative humidity sensor (%).

    Measures indoor humidity levels.
    Typically maintained between 40-60% RH.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.HVAC
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.HUMIDITY
    DEFAULT_UNIT: ClassVar[str] = "%RH"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Humidity varies with season and HVAC operation."""
        month = timestamp.month
        hour = timestamp.hour

        # Seasonal base (outdoor influence)
        if month in (12, 1, 2):  # Winter - dry
            seasonal_base = 38
        elif month in (6, 7, 8):  # Summer - humid
            seasonal_base = 55
        else:  # Transition
            seasonal_base = 48

        # Occupancy adds moisture
        if 9 <= hour < 17:
            occupancy_factor = 1.05
        else:
            occupancy_factor = 1.0

        return seasonal_base * occupancy_factor


class CO2Sensor(BaseSensor):
    """CO2 concentration sensor (ppm).

    Measures indoor CO2 levels.
    Strong correlation with occupancy.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.HVAC
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.CO2
    DEFAULT_UNIT: ClassVar[str] = "ppm"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """CO2 builds up with occupancy, decreases with ventilation."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        outdoor_co2 = 420  # Baseline outdoor CO2

        # Occupancy schedule
        if weekday >= 5:  # Weekend
            occupancy = 0.1
        elif 9 <= hour < 17:
            occupancy = 1.0
        elif 7 <= hour < 9:  # Ramp up
            progress = (hour - 7) / 2
            occupancy = progress
        elif 17 <= hour < 19:  # Ramp down
            progress = (19 - hour) / 2
            occupancy = progress
        else:
            occupancy = 0.05

        # CO2 contribution from occupancy
        max_co2_contribution = 600  # Max ppm above outdoor at full occupancy
        co2_contribution = max_co2_contribution * occupancy

        return outdoor_co2 + co2_contribution


class AirflowSensor(BaseSensor):
    """Airflow velocity sensor (m/s).

    Measures air velocity in ducts or diffusers.
    Follows HVAC operation schedule.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.HVAC
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.AIRFLOW
    DEFAULT_UNIT: ClassVar[str] = "m/s"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Airflow follows HVAC operation schedule."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # HVAC operation schedule
        if weekday >= 5:  # Weekend - minimal
            operation = 0.2
        elif 6 <= hour < 20:  # Occupied hours
            operation = 1.0
        elif 5 <= hour < 6 or 20 <= hour < 21:  # Pre/post operation
            operation = 0.6
        else:  # Night - minimal ventilation
            operation = 0.15

        return self._behavior.base_value * operation


class DuctPressureSensor(BaseSensor):
    """Duct static pressure sensor (Pa).

    Measures pressure differential in HVAC ducts.
    Should remain stable during operation.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.HVAC
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.DUCT_PRESSURE
    DEFAULT_UNIT: ClassVar[str] = "Pa"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Duct pressure follows fan operation."""
        hour = timestamp.hour

        # Pressure follows fan speed
        if 7 <= hour < 19:
            operation = 1.0
        elif 6 <= hour < 7 or 19 <= hour < 20:
            operation = 0.7
        else:
            operation = 0.3

        return self._behavior.base_value * operation


class VAVPositionSensor(BaseSensor):
    """Variable Air Volume box position sensor (%).

    Measures VAV damper position.
    0% = closed, 100% = fully open.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.HVAC
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.VAV_POSITION
    DEFAULT_UNIT: ClassVar[str] = "%"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """VAV position based on cooling demand."""
        hour = timestamp.hour
        month = timestamp.month

        # Cooling demand higher in afternoon and summer
        if month in (6, 7, 8):  # Summer
            seasonal_factor = 1.3
        elif month in (12, 1, 2):  # Winter
            seasonal_factor = 0.7
        else:
            seasonal_factor = 1.0

        # Time-based demand (peak afternoon)
        if 12 <= hour < 16:
            time_factor = 1.2
        elif 9 <= hour < 12 or 16 <= hour < 18:
            time_factor = 1.0
        else:
            time_factor = 0.5

        position = self._behavior.base_value * seasonal_factor * time_factor
        return min(100, max(0, position))


def create_hvac_sensor(
    sensor_id: str,
    sensor_type: SensorType,
    floor: int | None = None,
    zone: str | None = None,
    location: str | None = None,
) -> BaseSensor:
    """Factory function to create HVAC sensors."""
    config = SensorConfig(
        sensor_id=sensor_id,
        system=BuildingSystem.HVAC,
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
        SensorType.TEMPERATURE: "C",
        SensorType.HUMIDITY: "%RH",
        SensorType.CO2: "ppm",
        SensorType.AIRFLOW: "m/s",
        SensorType.DUCT_PRESSURE: "Pa",
        SensorType.PRESSURE: "Pa",
        SensorType.VAV_POSITION: "%",
    }
    return units.get(sensor_type, "")


def _get_behavior(sensor_type: SensorType) -> SensorBehavior:
    """Get default behavior for sensor type."""
    behaviors = {
        SensorType.TEMPERATURE: SensorBehavior(
            base_value=22.0, min_value=15, max_value=30, noise_std=0.2
        ),
        SensorType.HUMIDITY: SensorBehavior(
            base_value=50.0, min_value=20, max_value=80, noise_std=1.0
        ),
        SensorType.CO2: SensorBehavior(
            base_value=450.0, min_value=400, max_value=2000, noise_std=10
        ),
        SensorType.AIRFLOW: SensorBehavior(
            base_value=2.5, min_value=0, max_value=10, noise_std=0.1
        ),
        SensorType.DUCT_PRESSURE: SensorBehavior(
            base_value=250.0, min_value=0, max_value=500, noise_std=5
        ),
        SensorType.PRESSURE: SensorBehavior(
            base_value=250.0, min_value=0, max_value=500, noise_std=5
        ),
        SensorType.VAV_POSITION: SensorBehavior(
            base_value=50.0, min_value=0, max_value=100, noise_std=2
        ),
    }
    return behaviors.get(
        sensor_type,
        SensorBehavior(base_value=22, min_value=0, max_value=100, noise_std=0.5),
    )


def _get_sensor_class(sensor_type: SensorType) -> type[BaseSensor]:
    """Get sensor class for sensor type."""
    classes = {
        SensorType.TEMPERATURE: TemperatureSensor,
        SensorType.HUMIDITY: HumiditySensor,
        SensorType.CO2: CO2Sensor,
        SensorType.AIRFLOW: AirflowSensor,
        SensorType.DUCT_PRESSURE: DuctPressureSensor,
        SensorType.PRESSURE: DuctPressureSensor,
        SensorType.VAV_POSITION: VAVPositionSensor,
    }
    return classes.get(sensor_type, TemperatureSensor)
