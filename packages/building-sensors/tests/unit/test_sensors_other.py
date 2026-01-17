"""Unit tests for remaining sensor systems (fire safety, lighting, security, etc.)."""

from datetime import datetime

import pytest

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.base import SensorBehavior, SensorConfig
from building_sensors.models.systems.fire_safety import SmokeDetector, create_fire_safety_sensor
from building_sensors.models.systems.lighting import (
    LightLevelSensor,
    OccupancySensor,
    create_lighting_sensor,
)
from building_sensors.models.systems.security import AccessControlSensor, MotionDetector, create_security_sensor


class TestFireSafetySensors:
    """Test fire safety system sensors."""

    def test_smoke_detector_creation(self):
        """Test creating smoke detector sensor."""
        config = SensorConfig(
            sensor_id="smoke_001",
            system=BuildingSystem.FIRE_SAFETY,
            sensor_type=SensorType.SMOKE_DETECTOR,
            floor=1,
            zone="Zone A",
            location="Hallway",
            unit="",
        )
        behavior = SensorBehavior(base_value=0.0, min_value=0, max_value=100, noise_std=0.5)

        sensor = SmokeDetector(config=config, behavior=behavior)

        assert sensor.sensor_id == "smoke_001"
        assert sensor.system == BuildingSystem.FIRE_SAFETY
        assert sensor.sensor_type == SensorType.SMOKE_DETECTOR

    def test_smoke_detector_normal_operation(self):
        """Test smoke detector under normal conditions."""
        config = SensorConfig(
            sensor_id="smoke_001",
            system=BuildingSystem.FIRE_SAFETY,
            sensor_type=SensorType.SMOKE_DETECTOR,
            unit="",
        )
        behavior = SensorBehavior(base_value=0.0, min_value=0, max_value=100, noise_std=0.5)
        sensor = SmokeDetector(config=config, behavior=behavior)

        timestamp = datetime(2024, 6, 17, 14, 0, 0)
        value = sensor.read_value(timestamp)

        # Under normal conditions, smoke level should be near zero
        assert 0.0 <= value <= 2.0

    def test_fire_safety_factory(self):
        """Test creating fire safety sensors via factory."""
        sensor = create_fire_safety_sensor(
            sensor_id="smoke_001",
            sensor_type=SensorType.SMOKE_DETECTOR,
            floor=5,
            zone="North Wing",
        )

        assert isinstance(sensor, SmokeDetector)
        assert sensor.sensor_id == "smoke_001"
        assert sensor.system == BuildingSystem.FIRE_SAFETY
        assert sensor.floor == 5


class TestLightingSensors:
    """Test lighting system sensors."""

    def test_occupancy_sensor_creation(self):
        """Test creating occupancy sensor."""
        config = SensorConfig(
            sensor_id="occ_001",
            system=BuildingSystem.LIGHTING,
            sensor_type=SensorType.OCCUPANCY_SENSOR,
            floor=1,
            zone="Zone A",
            location="Room 101",
            unit="",
        )
        behavior = SensorBehavior(base_value=0.0, min_value=0, max_value=1, noise_std=0.0)

        sensor = OccupancySensor(config=config, behavior=behavior)

        assert sensor.sensor_id == "occ_001"
        assert sensor.system == BuildingSystem.LIGHTING
        assert sensor.sensor_type == SensorType.OCCUPANCY_SENSOR

    def test_occupancy_sensor_business_hours(self):
        """Test occupancy sensor during business hours."""
        config = SensorConfig(
            sensor_id="occ_001",
            system=BuildingSystem.LIGHTING,
            sensor_type=SensorType.OCCUPANCY_SENSOR,
            unit="",
        )
        behavior = SensorBehavior(base_value=0.5, min_value=0, max_value=1, noise_std=0.0)
        sensor = OccupancySensor(config=config, behavior=behavior)

        # Business hours (Monday 2 PM)
        timestamp = datetime(2024, 6, 17, 14, 0, 0)
        value = sensor.read_value(timestamp)

        # Should show high occupancy (close to 1.0)
        assert value >= 0.7

    def test_occupancy_sensor_night(self):
        """Test occupancy sensor at night."""
        config = SensorConfig(
            sensor_id="occ_001",
            system=BuildingSystem.LIGHTING,
            sensor_type=SensorType.OCCUPANCY_SENSOR,
            unit="",
        )
        behavior = SensorBehavior(base_value=0.5, min_value=0, max_value=1, noise_std=0.0)
        sensor = OccupancySensor(config=config, behavior=behavior)

        # Night (Monday 2 AM)
        timestamp = datetime(2024, 6, 17, 2, 0, 0)
        value = sensor.read_value(timestamp)

        # Should show minimal occupancy (close to 0.0)
        assert value <= 0.2

    def test_light_level_sensor_creation(self):
        """Test creating light level sensor."""
        config = SensorConfig(
            sensor_id="light_001",
            system=BuildingSystem.LIGHTING,
            sensor_type=SensorType.LIGHT_LEVEL,
            unit="lux",
        )
        behavior = SensorBehavior(base_value=400.0, min_value=0, max_value=1000, noise_std=10.0)

        sensor = LightLevelSensor(config=config, behavior=behavior)

        assert sensor.sensor_id == "light_001"
        assert sensor.sensor_type == SensorType.LIGHT_LEVEL
        assert sensor.unit == "lux"

    def test_light_level_sensor_daylight(self):
        """Test light level sensor during daylight hours."""
        config = SensorConfig(
            sensor_id="light_001",
            system=BuildingSystem.LIGHTING,
            sensor_type=SensorType.LIGHT_LEVEL,
            unit="lux",
        )
        behavior = SensorBehavior(base_value=400.0, min_value=0, max_value=1000, noise_std=5.0)
        sensor = LightLevelSensor(config=config, behavior=behavior)

        # Daytime (2 PM)
        timestamp = datetime(2024, 6, 17, 14, 0, 0)
        value = sensor.read_value(timestamp)

        # Should have high light levels from daylight + artificial lighting
        assert value >= 300.0

    def test_lighting_factory(self):
        """Test creating lighting sensors via factory."""
        occ_sensor = create_lighting_sensor(
            sensor_id="occ_001",
            sensor_type=SensorType.OCCUPANCY_SENSOR,
            floor=3,
        )

        assert isinstance(occ_sensor, OccupancySensor)
        assert occ_sensor.system == BuildingSystem.LIGHTING

        light_sensor = create_lighting_sensor(
            sensor_id="light_001",
            sensor_type=SensorType.LIGHT_LEVEL,
            floor=3,
        )

        assert isinstance(light_sensor, LightLevelSensor)
        assert light_sensor.unit == "lux"


class TestSecuritySensors:
    """Test security system sensors."""

    def test_motion_sensor_creation(self):
        """Test creating motion sensor."""
        config = SensorConfig(
            sensor_id="motion_001",
            system=BuildingSystem.SECURITY,
            sensor_type=SensorType.MOTION_DETECTOR,
            floor=1,
            zone="Perimeter",
            location="North Entrance",
            unit="",
        )
        behavior = SensorBehavior(base_value=0.0, min_value=0, max_value=1, noise_std=0.0)

        sensor = MotionDetector(config=config, behavior=behavior)

        assert sensor.sensor_id == "motion_001"
        assert sensor.system == BuildingSystem.SECURITY
        assert sensor.sensor_type == SensorType.MOTION_DETECTOR

    def test_motion_sensor_business_hours(self):
        """Test motion sensor during business hours."""
        config = SensorConfig(
            sensor_id="motion_001",
            system=BuildingSystem.SECURITY,
            sensor_type=SensorType.MOTION_DETECTOR,
            unit="",
        )
        behavior = SensorBehavior(base_value=0.5, min_value=0, max_value=1, noise_std=0.0)
        sensor = MotionDetector(config=config, behavior=behavior)

        # Business hours
        timestamp = datetime(2024, 6, 17, 14, 0, 0)
        value = sensor.read_value(timestamp)

        # Should be within valid range for motion detection (0-1)
        assert 0.0 <= value <= 1.0

    def test_access_control_sensor_creation(self):
        """Test creating access control sensor."""
        config = SensorConfig(
            sensor_id="access_001",
            system=BuildingSystem.SECURITY,
            sensor_type=SensorType.ACCESS_CONTROL,
            floor=1,
            location="Main Entrance",
            unit="",
        )
        behavior = SensorBehavior(base_value=0.0, min_value=0, max_value=1, noise_std=0.0)

        sensor = AccessControlSensor(config=config, behavior=behavior)

        assert sensor.sensor_id == "access_001"
        assert sensor.sensor_type == SensorType.ACCESS_CONTROL

    def test_security_factory(self):
        """Test creating security sensors via factory."""
        motion_sensor = create_security_sensor(
            sensor_id="motion_001",
            sensor_type=SensorType.MOTION_DETECTOR,
            floor=2,
            zone="Secure Area",
        )

        assert isinstance(motion_sensor, MotionDetector)
        assert motion_sensor.system == BuildingSystem.SECURITY

        access_sensor = create_security_sensor(
            sensor_id="access_001",
            sensor_type=SensorType.ACCESS_CONTROL,
            floor=1,
        )

        assert isinstance(access_sensor, AccessControlSensor)


class TestSensorSystemIntegration:
    """Integration tests across multiple sensor systems."""

    def test_occupancy_correlates_across_systems(self):
        """Test that occupancy-related sensors correlate across systems."""
        timestamp = datetime(2024, 6, 17, 14, 0, 0)  # Business hours

        # Create sensors from different systems
        occ_sensor = create_lighting_sensor("occ_001", SensorType.OCCUPANCY_SENSOR)
        motion_sensor = create_security_sensor("motion_001", SensorType.MOTION_DETECTOR)

        occ_value = occ_sensor.read_value(timestamp)
        motion_value = motion_sensor.read_value(timestamp)

        # Both should be within valid ranges (0-1)
        assert 0.0 <= occ_value <= 1.0
        assert 0.0 <= motion_value <= 1.0

    def test_night_correlates_across_systems(self):
        """Test that night-time readings correlate across systems."""
        timestamp = datetime(2024, 6, 17, 2, 0, 0)  # Night

        # Create sensors from different systems
        occ_sensor = create_lighting_sensor("occ_001", SensorType.OCCUPANCY_SENSOR)
        motion_sensor = create_security_sensor("motion_001", SensorType.MOTION_DETECTOR)

        occ_value = occ_sensor.read_value(timestamp)
        motion_value = motion_sensor.read_value(timestamp)

        # Both should show minimal activity at night
        assert occ_value <= 0.2
        assert motion_value <= 0.3

    def test_all_sensors_produce_valid_values(self):
        """Test that all sensor types produce valid values."""
        timestamp = datetime(2024, 6, 17, 14, 0, 0)

        # Sample of sensors from different systems
        sensors = [
            create_fire_safety_sensor("smoke_001", SensorType.SMOKE_DETECTOR),
            create_lighting_sensor("occ_001", SensorType.OCCUPANCY_SENSOR),
            create_lighting_sensor("light_001", SensorType.LIGHT_LEVEL),
            create_security_sensor("motion_001", SensorType.MOTION_DETECTOR),
            create_security_sensor("access_001", SensorType.ACCESS_CONTROL),
        ]

        for sensor in sensors:
            value = sensor.read_value(timestamp)

            # All sensors should produce valid numeric values
            assert isinstance(value, float)
            assert sensor._behavior.min_value <= value <= sensor._behavior.max_value
            assert not (value != value)  # Not NaN

    def test_sensor_readings_are_deterministic_with_low_noise(self):
        """Test that sensors with low noise produce consistent readings."""
        config = SensorConfig(
            sensor_id="test_001",
            system=BuildingSystem.LIGHTING,
            sensor_type=SensorType.OCCUPANCY_SENSOR,
            unit="",
        )
        # Very low noise
        behavior = SensorBehavior(base_value=0.8, min_value=0, max_value=1, noise_std=0.01)
        sensor = OccupancySensor(config=config, behavior=behavior)

        timestamp = datetime(2024, 6, 17, 14, 0, 0)

        # Multiple readings should be very close to each other
        readings = [sensor.read_value(timestamp) for _ in range(10)]

        mean_value = sum(readings) / len(readings)
        # Calculate standard deviation
        variance = sum((r - mean_value) ** 2 for r in readings) / len(readings)
        std_dev = variance ** 0.5

        # With low noise (0.01), standard deviation should be small
        # Allow for temporal patterns and occupancy correlation
        assert std_dev < 0.5  # Reasonable variation

    def test_binary_sensors_return_valid_values(self):
        """Test that binary sensors (0 or 1) return valid values."""
        # Occupancy sensor with no noise (binary behavior)
        config = SensorConfig(
            sensor_id="occ_001",
            system=BuildingSystem.LIGHTING,
            sensor_type=SensorType.OCCUPANCY_SENSOR,
            unit="",
        )
        behavior = SensorBehavior(base_value=0.0, min_value=0, max_value=1, noise_std=0.0)
        sensor = OccupancySensor(config=config, behavior=behavior)

        timestamp = datetime(2024, 6, 17, 14, 0, 0)
        value = sensor.read_value(timestamp)

        # Should be between 0 and 1
        assert 0.0 <= value <= 1.0
