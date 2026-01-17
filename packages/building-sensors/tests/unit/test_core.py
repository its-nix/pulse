"""Unit tests for core types, exceptions, and protocols."""

import pytest

from building_sensors.core.exceptions import (
    AnomalyError,
    BuildingSensorsError,
    ConfigurationError,
    SensorError,
    StreamingError,
)
from building_sensors.core.types import (
    SENSOR_COUNTS,
    AnomalyType,
    BuildingSystem,
    PatternType,
    SensorStatus,
    SensorType,
)


class TestEnums:
    """Test enum definitions."""

    def test_building_system_enum(self):
        """Test BuildingSystem enum values."""
        assert BuildingSystem.ELECTRICAL.value == "electrical"
        assert BuildingSystem.HVAC.value == "hvac"
        assert BuildingSystem.PLUMBING.value == "plumbing"
        assert BuildingSystem.FIRE_SAFETY.value == "fire_safety"
        assert BuildingSystem.LIGHTING.value == "lighting"
        assert BuildingSystem.SECURITY.value == "security"
        assert BuildingSystem.ELEVATORS.value == "elevators"
        assert BuildingSystem.ENVIRONMENTAL.value == "environmental"
        assert BuildingSystem.SMART_ROOMS.value == "smart_rooms"
        assert BuildingSystem.PARKING.value == "parking"
        assert BuildingSystem.OTHER.value == "other"

    def test_sensor_type_enum_samples(self):
        """Test sample SensorType enum values."""
        assert SensorType.POWER_METER.value == "power_meter"
        assert SensorType.TEMPERATURE.value == "temperature"
        assert SensorType.WATER_METER.value == "water_meter"
        assert SensorType.SMOKE_DETECTOR.value == "smoke_detector"
        assert SensorType.OCCUPANCY_SENSOR.value == "occupancy_sensor"

    def test_anomaly_type_enum(self):
        """Test AnomalyType enum values."""
        assert AnomalyType.SPIKE.value == "spike"
        assert AnomalyType.DRIFT.value == "drift"
        assert AnomalyType.DROPOUT.value == "dropout"
        assert AnomalyType.STUCK.value == "stuck"
        assert AnomalyType.NOISE_INCREASE.value == "noise_increase"
        assert AnomalyType.OSCILLATION.value == "oscillation"
        assert AnomalyType.OFFSET.value == "offset"

    def test_pattern_type_enum(self):
        """Test PatternType enum values."""
        assert PatternType.TIME_OF_DAY.value == "time_of_day"
        assert PatternType.DAY_OF_WEEK.value == "day_of_week"
        assert PatternType.SEASONAL.value == "seasonal"
        assert PatternType.OCCUPANCY_CORRELATED.value == "occupancy_correlated"

    def test_sensor_status_enum(self):
        """Test SensorStatus enum values."""
        assert SensorStatus.ACTIVE.value == "active"
        assert SensorStatus.INACTIVE.value == "inactive"
        assert SensorStatus.ERROR.value == "error"
        assert SensorStatus.MAINTENANCE.value == "maintenance"


class TestSensorCounts:
    """Test sensor count constants."""

    def test_sensor_counts_dict_exists(self):
        """Test that SENSOR_COUNTS is properly defined."""
        assert isinstance(SENSOR_COUNTS, dict)
        assert len(SENSOR_COUNTS) == 11

    def test_sensor_counts_values(self):
        """Test specific sensor counts."""
        assert SENSOR_COUNTS[BuildingSystem.ELECTRICAL] == 215
        assert SENSOR_COUNTS[BuildingSystem.HVAC] == 1100
        assert SENSOR_COUNTS[BuildingSystem.PLUMBING] == 185
        assert SENSOR_COUNTS[BuildingSystem.FIRE_SAFETY] == 2770
        assert SENSOR_COUNTS[BuildingSystem.LIGHTING] == 2210
        assert SENSOR_COUNTS[BuildingSystem.SECURITY] == 510
        assert SENSOR_COUNTS[BuildingSystem.ELEVATORS] == 100
        assert SENSOR_COUNTS[BuildingSystem.ENVIRONMENTAL] == 570
        assert SENSOR_COUNTS[BuildingSystem.SMART_ROOMS] == 500
        assert SENSOR_COUNTS[BuildingSystem.PARKING] == 510
        assert SENSOR_COUNTS[BuildingSystem.OTHER] == 718

    def test_total_sensor_count(self):
        """Test that total sensors equals 9,388."""
        total = sum(SENSOR_COUNTS.values())
        assert total == 9388


class TestExceptions:
    """Test custom exception hierarchy."""

    def test_base_exception(self):
        """Test BuildingSensorsError base exception."""
        exc = BuildingSensorsError("Test error")
        assert str(exc) == "Test error"
        assert isinstance(exc, Exception)

    def test_sensor_error(self):
        """Test SensorError exception."""
        exc = SensorError("sensor_001", "Sensor failure")
        assert "sensor_001" in str(exc)
        assert "Sensor failure" in str(exc)
        assert isinstance(exc, BuildingSensorsError)

    def test_streaming_error(self):
        """Test StreamingError exception."""
        exc = StreamingError("Streaming failure")
        assert str(exc) == "Streaming failure"
        assert isinstance(exc, BuildingSensorsError)

    def test_configuration_error(self):
        """Test ConfigurationError exception."""
        exc = ConfigurationError("Config invalid")
        assert str(exc) == "Config invalid"
        assert isinstance(exc, BuildingSensorsError)

    def test_anomaly_error(self):
        """Test AnomalyError exception."""
        exc = AnomalyError("Anomaly failure")
        assert str(exc) == "Anomaly failure"
        assert isinstance(exc, BuildingSensorsError)

    def test_exception_with_sensor_id(self):
        """Test exception with sensor ID."""
        exc = SensorError("sensor_123", "Low battery")
        assert "sensor_123" in str(exc)
        assert "Low battery" in str(exc)
        assert exc.sensor_id == "sensor_123"
