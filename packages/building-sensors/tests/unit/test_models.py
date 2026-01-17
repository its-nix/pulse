"""Unit tests for sensor models and configurations."""

from datetime import datetime

import pytest

from building_sensors.core.types import BuildingSystem, SensorStatus, SensorType
from building_sensors.models.base import BaseSensor, SensorBehavior, SensorConfig
from building_sensors.models.systems.hvac import TemperatureSensor
from building_sensors.patterns.noise import GaussianNoise
from building_sensors.patterns.temporal import TimeOfDayPattern


class TestSensorConfig:
    """Test SensorConfig model."""

    def test_sensor_config_creation(self):
        """Test creating a sensor config."""
        config = SensorConfig(
            sensor_id="test_001",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.TEMPERATURE,
            floor=1,
            zone="north",
            location="Room 101",
            unit="C",
        )

        assert config.sensor_id == "test_001"
        assert config.system == BuildingSystem.HVAC
        assert config.sensor_type == SensorType.TEMPERATURE
        assert config.floor == 1
        assert config.zone == "north"
        assert config.location == "Room 101"
        assert config.unit == "C"

    def test_sensor_config_minimal(self):
        """Test creating sensor config with minimal fields."""
        config = SensorConfig(
            sensor_id="test_002",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.POWER_METER,
            unit="kW",
        )

        assert config.sensor_id == "test_002"
        assert config.floor is None
        assert config.zone is None
        assert config.location is None

    def test_sensor_config_immutable(self):
        """Test that sensor config is frozen (immutable)."""
        config = SensorConfig(
            sensor_id="test_003",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.TEMPERATURE,
            unit="C",
        )

        with pytest.raises(Exception):  # Pydantic frozen error
            config.sensor_id = "modified"


class TestSensorBehavior:
    """Test SensorBehavior model."""

    def test_sensor_behavior_creation(self):
        """Test creating sensor behavior."""
        behavior = SensorBehavior(
            base_value=22.0,
            min_value=15.0,
            max_value=30.0,
            noise_std=0.5,
        )

        assert behavior.base_value == 22.0
        assert behavior.min_value == 15.0
        assert behavior.max_value == 30.0
        assert behavior.noise_std == 0.5

    def test_sensor_behavior_defaults(self):
        """Test sensor behavior with default noise."""
        behavior = SensorBehavior(
            base_value=100.0,
            min_value=0.0,
            max_value=200.0,
        )

        assert behavior.noise_std == 0.0  # Default value

    def test_sensor_behavior_immutable(self):
        """Test that sensor behavior is frozen."""
        behavior = SensorBehavior(
            base_value=22.0,
            min_value=15.0,
            max_value=30.0,
        )

        with pytest.raises(Exception):
            behavior.base_value = 25.0


class TestBaseSensor:
    """Test BaseSensor abstract class."""

    def test_sensor_initialization(self):
        """Test sensor initialization."""
        config = SensorConfig(
            sensor_id="temp_001",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.TEMPERATURE,
            floor=1,
            zone="north",
            unit="C",
        )
        behavior = SensorBehavior(
            base_value=22.0,
            min_value=15.0,
            max_value=30.0,
            noise_std=0.5,
        )

        sensor = TemperatureSensor(config=config, behavior=behavior)

        assert sensor.config == config
        assert sensor.behavior == behavior
        assert sensor.is_active is True
        assert sensor.last_value == 22.0  # Initialized to base_value
        assert sensor.last_timestamp is None

    def test_sensor_value_generation(self, fixed_timestamp: datetime):
        """Test sensor value generation."""
        config = SensorConfig(
            sensor_id="temp_002",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.TEMPERATURE,
            floor=1,
            unit="C",
        )
        behavior = SensorBehavior(
            base_value=22.0,
            min_value=15.0,
            max_value=30.0,
            noise_std=0.1,
        )

        sensor = TemperatureSensor(config=config, behavior=behavior)
        value = sensor.read_value(fixed_timestamp)

        assert isinstance(value, float)
        assert behavior.min_value <= value <= behavior.max_value
        assert sensor.last_value == value
        assert sensor.last_timestamp == fixed_timestamp

    def test_sensor_value_clamping(self, fixed_timestamp: datetime):
        """Test that sensor values are clamped to valid range."""
        config = SensorConfig(
            sensor_id="temp_003",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.TEMPERATURE,
            floor=1,
            unit="C",
        )
        behavior = SensorBehavior(
            base_value=22.0,
            min_value=20.0,
            max_value=25.0,
            noise_std=0.1,
        )

        sensor = TemperatureSensor(config=config, behavior=behavior)

        # Generate multiple values and verify all are in range
        for _ in range(100):
            value = sensor.read_value(fixed_timestamp)
            assert behavior.min_value <= value <= behavior.max_value

    def test_sensor_with_patterns(self, fixed_timestamp: datetime):
        """Test sensor with temporal patterns."""
        config = SensorConfig(
            sensor_id="temp_004",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.TEMPERATURE,
            floor=1,
            unit="C",
        )
        behavior = SensorBehavior(
            base_value=22.0,
            min_value=15.0,
            max_value=30.0,
            noise_std=0.1,
        )

        sensor = TemperatureSensor(config=config, behavior=behavior)

        # Add time-of-day pattern
        from building_sensors.patterns.temporal import TimeOfDayPatternConfig

        pattern_config = TimeOfDayPatternConfig(peak_hour=14, peak_factor=1.3, trough_factor=0.7)
        pattern = TimeOfDayPattern(pattern_config)
        sensor.add_pattern(pattern)

        assert len(sensor._patterns) == 1

        value = sensor.read_value(fixed_timestamp)
        assert isinstance(value, float)

    def test_sensor_reset(self, fixed_timestamp: datetime):
        """Test sensor reset functionality."""
        config = SensorConfig(
            sensor_id="temp_005",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.TEMPERATURE,
            floor=1,
            unit="C",
        )
        behavior = SensorBehavior(
            base_value=22.0,
            min_value=15.0,
            max_value=30.0,
            noise_std=0.5,  # Add noise to ensure values change
        )

        sensor = TemperatureSensor(config=config, behavior=behavior)

        # Generate some values - with noise, should eventually differ
        initial_value = sensor.last_value
        for _ in range(10):
            sensor.read_value(fixed_timestamp)
            if sensor.last_value != initial_value:
                break

        assert sensor.last_timestamp is not None

        # Reset
        sensor.reset()
        assert sensor.last_value == 22.0  # Reset to base_value
        assert sensor.last_timestamp is None

    def test_sensor_to_reading(self, fixed_timestamp: datetime):
        """Test converting sensor value to reading."""
        config = SensorConfig(
            sensor_id="temp_006",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.TEMPERATURE,
            floor=1,
            zone="north",
            location="Room 101",
            unit="C",
        )
        behavior = SensorBehavior(
            base_value=22.0,
            min_value=15.0,
            max_value=30.0,
        )

        sensor = TemperatureSensor(config=config, behavior=behavior)

        reading = sensor.to_reading(fixed_timestamp)

        assert reading.sensor_id == "temp_006"
        assert isinstance(reading.value, float)
        assert behavior.min_value <= reading.value <= behavior.max_value
        assert reading.timestamp == fixed_timestamp
        assert reading.system == BuildingSystem.HVAC
        assert reading.floor == 1
        assert reading.location == "Room 101"
        assert reading.unit == "C"
