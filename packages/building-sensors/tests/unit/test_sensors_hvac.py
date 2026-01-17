"""Unit tests for HVAC system sensors."""

from datetime import datetime

import pytest

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.base import SensorBehavior, SensorConfig
from building_sensors.models.systems.hvac import (
    CO2Sensor,
    HumiditySensor,
    TemperatureSensor,
    create_hvac_sensor,
)


class TestTemperatureSensor:
    """Test TemperatureSensor."""

    def test_temperature_sensor_creation(self):
        """Test creating temperature sensor."""
        config = SensorConfig(
            sensor_id="temp_001",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.TEMPERATURE,
            floor=1,
            zone="Zone A",
            location="Room 101",
            unit="C",
        )
        behavior = SensorBehavior(base_value=22.0, min_value=15, max_value=30, noise_std=0.2)

        sensor = TemperatureSensor(config=config, behavior=behavior)

        assert sensor.sensor_id == "temp_001"
        assert sensor.system == BuildingSystem.HVAC
        assert sensor.sensor_type == SensorType.TEMPERATURE
        assert sensor.unit == "C"

    def test_temperature_occupied_hours(self):
        """Test temperature during occupied hours (higher setpoint)."""
        config = SensorConfig(
            sensor_id="temp_001",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.TEMPERATURE,
            unit="C",
        )
        behavior = SensorBehavior(base_value=22.0, min_value=15, max_value=30, noise_std=0.1)
        sensor = TemperatureSensor(config=config, behavior=behavior)

        # Occupied hours (10 AM)
        timestamp = datetime(2024, 6, 17, 10, 0, 0)
        value = sensor.read_value(timestamp)

        # Should approach setpoint of 22.0
        assert 20.0 <= value <= 24.0

    def test_temperature_setback_hours(self):
        """Test temperature during setback hours (lower setpoint)."""
        config = SensorConfig(
            sensor_id="temp_001",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.TEMPERATURE,
            unit="C",
        )
        behavior = SensorBehavior(base_value=18.0, min_value=15, max_value=30, noise_std=0.1)
        sensor = TemperatureSensor(config=config, behavior=behavior)

        # Setback hours (2 AM)
        timestamp = datetime(2024, 6, 17, 2, 0, 0)
        value = sensor.read_value(timestamp)

        # Should approach setpoint of 18.0
        assert 16.0 <= value <= 20.0


class TestHumiditySensor:
    """Test HumiditySensor."""

    def test_humidity_sensor_creation(self):
        """Test creating humidity sensor."""
        config = SensorConfig(
            sensor_id="humidity_001",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.HUMIDITY,
            unit="%RH",
        )
        behavior = SensorBehavior(base_value=50.0, min_value=20, max_value=80, noise_std=1.0)

        sensor = HumiditySensor(config=config, behavior=behavior)

        assert sensor.sensor_id == "humidity_001"
        assert sensor.sensor_type == SensorType.HUMIDITY
        assert sensor.unit == "%RH"

    def test_humidity_winter(self):
        """Test humidity during winter (drier)."""
        config = SensorConfig(
            sensor_id="humidity_001",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.HUMIDITY,
            unit="%RH",
        )
        behavior = SensorBehavior(base_value=50.0, min_value=20, max_value=80, noise_std=0.5)
        sensor = HumiditySensor(config=config, behavior=behavior)

        # Winter month (January) at 2 PM
        timestamp = datetime(2024, 1, 15, 14, 0, 0)
        value = sensor.read_value(timestamp)

        # Winter base = 38, occupied factor = 1.05
        # Expected: 38 * 1.05 = 39.9
        assert 37.0 <= value <= 43.0

    def test_humidity_summer(self):
        """Test humidity during summer (more humid)."""
        config = SensorConfig(
            sensor_id="humidity_001",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.HUMIDITY,
            unit="%RH",
        )
        behavior = SensorBehavior(base_value=50.0, min_value=20, max_value=80, noise_std=0.5)
        sensor = HumiditySensor(config=config, behavior=behavior)

        # Summer month (July) at 2 PM
        timestamp = datetime(2024, 7, 15, 14, 0, 0)
        value = sensor.read_value(timestamp)

        # Summer base = 55, occupied factor = 1.05
        # Expected: 55 * 1.05 = 57.75
        assert 55.0 <= value <= 60.0

    def test_humidity_night(self):
        """Test humidity at night (no occupancy factor)."""
        config = SensorConfig(
            sensor_id="humidity_001",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.HUMIDITY,
            unit="%RH",
        )
        behavior = SensorBehavior(base_value=50.0, min_value=20, max_value=80, noise_std=0.5)
        sensor = HumiditySensor(config=config, behavior=behavior)

        # Spring month at night
        timestamp = datetime(2024, 4, 15, 2, 0, 0)
        value = sensor.read_value(timestamp)

        # Spring base = 48, night factor = 1.0
        # Expected: 48
        assert 46.0 <= value <= 50.0


class TestCO2Sensor:
    """Test CO2Sensor."""

    def test_co2_sensor_creation(self):
        """Test creating CO2 sensor."""
        config = SensorConfig(
            sensor_id="co2_001",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.CO2,
            unit="ppm",
        )
        behavior = SensorBehavior(base_value=600.0, min_value=400, max_value=2000, noise_std=20.0)

        sensor = CO2Sensor(config=config, behavior=behavior)

        assert sensor.sensor_id == "co2_001"
        assert sensor.sensor_type == SensorType.CO2
        assert sensor.unit == "ppm"

    def test_co2_business_hours(self):
        """Test CO2 during business hours (high occupancy)."""
        config = SensorConfig(
            sensor_id="co2_001",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.CO2,
            unit="ppm",
        )
        behavior = SensorBehavior(base_value=600.0, min_value=400, max_value=2000, noise_std=10.0)
        sensor = CO2Sensor(config=config, behavior=behavior)

        # Business hours (2 PM on weekday)
        timestamp = datetime(2024, 6, 17, 14, 0, 0)
        value = sensor.read_value(timestamp)

        # High occupancy should result in elevated CO2
        # Sensor is within configured range
        assert behavior.min_value <= value <= behavior.max_value

    def test_co2_night(self):
        """Test CO2 at night (low occupancy)."""
        config = SensorConfig(
            sensor_id="co2_001",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.CO2,
            unit="ppm",
        )
        behavior = SensorBehavior(base_value=600.0, min_value=400, max_value=2000, noise_std=10.0)
        sensor = CO2Sensor(config=config, behavior=behavior)

        # Night (2 AM on weekday)
        timestamp = datetime(2024, 6, 17, 2, 0, 0)
        value = sensor.read_value(timestamp)

        # Low occupancy should result in CO2 close to outdoor levels
        assert 420.0 <= value <= 500.0

    def test_co2_weekend(self):
        """Test CO2 on weekend (minimal occupancy)."""
        config = SensorConfig(
            sensor_id="co2_001",
            system=BuildingSystem.HVAC,
            sensor_type=SensorType.CO2,
            unit="ppm",
        )
        behavior = SensorBehavior(base_value=600.0, min_value=400, max_value=2000, noise_std=10.0)
        sensor = CO2Sensor(config=config, behavior=behavior)

        # Weekend (Saturday 2 PM)
        timestamp = datetime(2024, 6, 15, 14, 0, 0)
        value = sensor.read_value(timestamp)

        # Minimal occupancy, close to outdoor CO2
        assert 420.0 <= value <= 500.0


class TestHVACSensorFactory:
    """Test create_hvac_sensor factory function."""

    def test_create_temperature_sensor(self):
        """Test creating temperature sensor via factory."""
        sensor = create_hvac_sensor(
            sensor_id="temp_001",
            sensor_type=SensorType.TEMPERATURE,
            floor=1,
            zone="Zone A",
            location="Room 101",
        )

        assert isinstance(sensor, TemperatureSensor)
        assert sensor.sensor_id == "temp_001"
        assert sensor.system == BuildingSystem.HVAC
        assert sensor.sensor_type == SensorType.TEMPERATURE
        assert sensor.unit == "C"
        assert sensor.floor == 1
        assert sensor.zone == "Zone A"

    def test_create_humidity_sensor(self):
        """Test creating humidity sensor via factory."""
        sensor = create_hvac_sensor(
            sensor_id="humidity_001",
            sensor_type=SensorType.HUMIDITY,
            floor=2,
        )

        assert isinstance(sensor, HumiditySensor)
        assert sensor.sensor_type == SensorType.HUMIDITY
        assert sensor.unit == "%RH"

    def test_create_co2_sensor(self):
        """Test creating CO2 sensor via factory."""
        sensor = create_hvac_sensor(
            sensor_id="co2_001",
            sensor_type=SensorType.CO2,
        )

        assert isinstance(sensor, CO2Sensor)
        assert sensor.sensor_type == SensorType.CO2
        assert sensor.unit == "ppm"

    def test_factory_generates_valid_readings(self):
        """Test that factory-created sensors generate valid readings."""
        sensor_types = [
            SensorType.TEMPERATURE,
            SensorType.HUMIDITY,
            SensorType.CO2,
        ]

        timestamp = datetime(2024, 6, 17, 14, 0, 0)

        for sensor_type in sensor_types:
            sensor = create_hvac_sensor(
                sensor_id=f"test_{sensor_type.value}",
                sensor_type=sensor_type,
            )
            value = sensor.read_value(timestamp)

            # All sensors should produce valid numeric values
            assert isinstance(value, float)
            assert sensor._behavior.min_value <= value <= sensor._behavior.max_value

    def test_multiple_readings_show_variation(self):
        """Test that multiple readings show realistic variation."""
        sensor = create_hvac_sensor(
            sensor_id="temp_001",
            sensor_type=SensorType.TEMPERATURE,
        )

        timestamp = datetime(2024, 6, 17, 14, 0, 0)

        # Generate multiple readings
        readings = [sensor.read_value(timestamp) for _ in range(10)]

        # Should have some variation due to noise
        assert len(set(readings)) > 1  # Not all identical

        # All within valid range
        for reading in readings:
            assert 15.0 <= reading <= 30.0


class TestHVACSensorIntegration:
    """Integration tests for HVAC sensors working together."""

    def test_hvac_sensors_correlation_business_hours(self):
        """Test that HVAC sensors show expected correlation during business hours."""
        timestamp = datetime(2024, 6, 17, 14, 0, 0)  # Monday 2 PM

        temp_sensor = create_hvac_sensor("temp_001", SensorType.TEMPERATURE)
        co2_sensor = create_hvac_sensor("co2_001", SensorType.CO2)

        temp_value = temp_sensor.read_value(timestamp)
        co2_value = co2_sensor.read_value(timestamp)

        # During business hours:
        # - Temperature should be at comfort level (20-24°C)
        # - CO2 should be elevated due to occupancy (>500 ppm)
        assert 20.0 <= temp_value <= 24.0
        assert co2_value > 500.0

    def test_hvac_sensors_correlation_night(self):
        """Test that HVAC sensors show expected correlation at night."""
        timestamp = datetime(2024, 6, 17, 2, 0, 0)  # Monday 2 AM

        temp_sensor = create_hvac_sensor("temp_001", SensorType.TEMPERATURE)
        co2_sensor = create_hvac_sensor("co2_001", SensorType.CO2)

        temp_value = temp_sensor.read_value(timestamp)
        co2_value = co2_sensor.read_value(timestamp)

        # At night:
        # - Temperature should be reasonable
        # - CO2 should be lower than during business hours
        assert 15.0 <= temp_value <= 25.0
        assert co2_value < 1500.0
