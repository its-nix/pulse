"""Environmental system sensors (570 sensors).

Air quality, vibration, flood detection, noise monitoring.
"""

import random
from datetime import datetime
from typing import ClassVar

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.base import BaseSensor, SensorBehavior, SensorConfig


class AirQualitySensor(BaseSensor):
    """General air quality index sensor (0-500).

    Composite measure of VOC, PM2.5, etc.
    Lower is better. <50 = good, >200 = poor.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.ENVIRONMENTAL
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.AIR_QUALITY
    DEFAULT_UNIT: ClassVar[str] = "AQI"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Air quality varies with occupancy and ventilation."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Baseline outdoor AQI
        baseline = 35

        # Indoor sources increase AQI
        if weekday >= 5:
            indoor_contribution = 5
        elif 9 <= hour < 17:
            indoor_contribution = 25  # Occupancy adds to AQI
        elif 7 <= hour < 9 or 17 <= hour < 19:
            indoor_contribution = 15
        else:
            indoor_contribution = 5

        return baseline + indoor_contribution


class VOCSensor(BaseSensor):
    """Volatile Organic Compounds sensor (ppb).

    Measures VOC concentration.
    Higher during occupied hours and cleaning.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.ENVIRONMENTAL
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.VOC_SENSOR
    DEFAULT_UNIT: ClassVar[str] = "ppb"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """VOC from occupants and cleaning."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Baseline outdoor VOC
        baseline = 50

        # Indoor sources
        if 6 <= hour < 8:  # Early morning cleaning
            contribution = 150
        elif weekday >= 5:
            contribution = 20
        elif 9 <= hour < 17:
            contribution = 80
        else:
            contribution = 30

        return baseline + contribution


class PM25Sensor(BaseSensor):
    """PM2.5 particulate matter sensor (µg/m³).

    Measures fine particulate pollution.
    Should be low indoors with good filtration.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.ENVIRONMENTAL
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.PM25_SENSOR
    DEFAULT_UNIT: ClassVar[str] = "ug/m3"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """PM2.5 mostly from outdoor air."""
        # Indoor PM2.5 should be lower than outdoor due to filtration
        outdoor_pm25 = 15  # Typical urban level
        filtration_factor = 0.6  # 40% reduction

        return outdoor_pm25 * filtration_factor


class VibrationSensor(BaseSensor):
    """Vibration sensor (mm/s).

    Measures structural vibration from equipment.
    Baseline low, increases near HVAC/mechanical equipment.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.ENVIRONMENTAL
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.VIBRATION_SENSOR
    DEFAULT_UNIT: ClassVar[str] = "mm/s"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Vibration from HVAC and equipment."""
        hour = timestamp.hour

        # HVAC operation increases vibration
        if 6 <= hour < 20:
            operation = 1.0
        else:
            operation = 0.3

        return self._behavior.base_value * operation


class FloodDetector(BaseSensor):
    """Water/flood detection sensor (0-100).

    0 = dry, 100 = flooded.
    Normally 0.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.ENVIRONMENTAL
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.FLOOD_DETECTOR
    DEFAULT_UNIT: ClassVar[str] = ""

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Normally dry (0)."""
        return 0.0


class NoiseLevelSensor(BaseSensor):
    """Ambient noise level sensor (dB).

    Measures indoor noise levels.
    Higher during occupied hours.
    """

    DEFAULT_SYSTEM: ClassVar[BuildingSystem] = BuildingSystem.ENVIRONMENTAL
    DEFAULT_SENSOR_TYPE: ClassVar[SensorType] = SensorType.NOISE_LEVEL
    DEFAULT_UNIT: ClassVar[str] = "dB"

    def _compute_base_value(self, timestamp: datetime) -> float:
        """Noise from occupants and equipment."""
        hour = timestamp.hour
        weekday = timestamp.weekday()

        # Background noise
        baseline = 40  # dB

        # Activity noise
        if weekday >= 5:
            activity = 5
        elif 9 <= hour < 12 or 14 <= hour < 17:
            activity = 20  # Normal work activity
        elif 12 <= hour < 14:
            activity = 15  # Lunch - less activity
        elif 7 <= hour < 9 or 17 <= hour < 19:
            activity = 12
        else:
            activity = 2  # Night - quiet

        return baseline + activity


def create_environmental_sensor(
    sensor_id: str,
    sensor_type: SensorType,
    floor: int | None = None,
    zone: str | None = None,
    location: str | None = None,
) -> BaseSensor:
    """Factory function to create environmental sensors."""
    config = SensorConfig(
        sensor_id=sensor_id,
        system=BuildingSystem.ENVIRONMENTAL,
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
        SensorType.AIR_QUALITY: "AQI",
        SensorType.VOC_SENSOR: "ppb",
        SensorType.PM25_SENSOR: "ug/m3",
        SensorType.VIBRATION_SENSOR: "mm/s",
        SensorType.FLOOD_DETECTOR: "",
        SensorType.NOISE_LEVEL: "dB",
    }
    return units.get(sensor_type, "")


def _get_behavior(sensor_type: SensorType) -> SensorBehavior:
    behaviors = {
        SensorType.AIR_QUALITY: SensorBehavior(
            base_value=50, min_value=0, max_value=500, noise_std=3
        ),
        SensorType.VOC_SENSOR: SensorBehavior(
            base_value=100, min_value=0, max_value=1000, noise_std=10
        ),
        SensorType.PM25_SENSOR: SensorBehavior(
            base_value=10, min_value=0, max_value=100, noise_std=1
        ),
        SensorType.VIBRATION_SENSOR: SensorBehavior(
            base_value=2.5, min_value=0, max_value=20, noise_std=0.2
        ),
        SensorType.FLOOD_DETECTOR: SensorBehavior(
            base_value=0, min_value=0, max_value=100, noise_std=0
        ),
        SensorType.NOISE_LEVEL: SensorBehavior(
            base_value=50, min_value=30, max_value=90, noise_std=2
        ),
    }
    return behaviors.get(
        sensor_type, SensorBehavior(base_value=50, min_value=0, max_value=100, noise_std=1)
    )


def _get_sensor_class(sensor_type: SensorType) -> type[BaseSensor]:
    classes = {
        SensorType.AIR_QUALITY: AirQualitySensor,
        SensorType.VOC_SENSOR: VOCSensor,
        SensorType.PM25_SENSOR: PM25Sensor,
        SensorType.VIBRATION_SENSOR: VibrationSensor,
        SensorType.FLOOD_DETECTOR: FloodDetector,
        SensorType.NOISE_LEVEL: NoiseLevelSensor,
    }
    return classes.get(sensor_type, AirQualitySensor)
