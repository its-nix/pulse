"""Unit tests for electrical system sensors."""

from datetime import datetime

import pytest

from building_sensors.core.types import BuildingSystem, SensorType
from building_sensors.models.base import SensorBehavior, SensorConfig
from building_sensors.models.systems.electrical import (
    CurrentSensor,
    PowerFactorSensor,
    PowerMeterSensor,
    THDSensor,
    VoltageSensor,
    create_electrical_sensor,
)


class TestPowerMeterSensor:
    """Test PowerMeterSensor."""

    def test_power_meter_creation(self):
        """Test creating power meter sensor."""
        config = SensorConfig(
            sensor_id="power_001",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.POWER_METER,
            floor=1,
            zone="Zone A",
            location="Main Distribution Panel",
            unit="kW",
        )
        behavior = SensorBehavior(base_value=50.0, min_value=0, max_value=500, noise_std=1.0)

        sensor = PowerMeterSensor(config=config, behavior=behavior)

        assert sensor.sensor_id == "power_001"
        assert sensor.system == BuildingSystem.ELECTRICAL
        assert sensor.sensor_type == SensorType.POWER_METER
        assert sensor.unit == "kW"

    def test_power_meter_business_hours(self):
        """Test power consumption during business hours."""
        config = SensorConfig(
            sensor_id="power_001",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.POWER_METER,
            unit="kW",
        )
        behavior = SensorBehavior(base_value=100.0, min_value=0, max_value=500, noise_std=0.1)
        sensor = PowerMeterSensor(config=config, behavior=behavior)

        # Monday at 2 PM (business hours)
        timestamp = datetime(2024, 6, 17, 14, 0, 0)
        value = sensor.read_value(timestamp)

        # Should be at full load (base_load + full variable_load)
        # base_load = 100 * 0.3 = 30
        # variable_load = (100 - 30) * 1.0 = 70
        # total = 100
        assert 90.0 <= value <= 110.0  # Allow for noise

    def test_power_meter_night_time(self):
        """Test power consumption at night."""
        config = SensorConfig(
            sensor_id="power_001",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.POWER_METER,
            unit="kW",
        )
        behavior = SensorBehavior(base_value=100.0, min_value=0, max_value=500, noise_std=0.1)
        sensor = PowerMeterSensor(config=config, behavior=behavior)

        # Monday at 2 AM (night)
        timestamp = datetime(2024, 6, 17, 2, 0, 0)
        value = sensor.read_value(timestamp)

        # Should be at minimal load (base_load + minimal variable_load)
        # base_load = 100 * 0.3 = 30
        # variable_load = (100 - 30) * 0.15 = 10.5
        # total = 40.5
        assert 35.0 <= value <= 45.0  # Allow for noise

    def test_power_meter_weekend(self):
        """Test power consumption on weekend."""
        config = SensorConfig(
            sensor_id="power_001",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.POWER_METER,
            unit="kW",
        )
        behavior = SensorBehavior(base_value=100.0, min_value=0, max_value=500, noise_std=0.1)
        sensor = PowerMeterSensor(config=config, behavior=behavior)

        # Saturday at 2 PM (weekend)
        timestamp = datetime(2024, 6, 15, 14, 0, 0)
        value = sensor.read_value(timestamp)

        # Should be at minimal load even during daytime
        # base_load = 100 * 0.3 = 30
        # variable_load = (100 - 30) * 0.1 = 7
        # total = 37
        assert 32.0 <= value <= 42.0  # Allow for noise


class TestVoltageSensor:
    """Test VoltageSensor."""

    def test_voltage_sensor_creation(self):
        """Test creating voltage sensor."""
        config = SensorConfig(
            sensor_id="voltage_001",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.VOLTAGE_SENSOR,
            unit="V",
        )
        behavior = SensorBehavior(base_value=220.0, min_value=200, max_value=240, noise_std=0.5)

        sensor = VoltageSensor(config=config, behavior=behavior)

        assert sensor.sensor_id == "voltage_001"
        assert sensor.sensor_type == SensorType.VOLTAGE_SENSOR
        assert sensor.unit == "V"

    def test_voltage_sensor_peak_hours(self):
        """Test voltage during peak hours (slight sag)."""
        config = SensorConfig(
            sensor_id="voltage_001",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.VOLTAGE_SENSOR,
            unit="V",
        )
        behavior = SensorBehavior(base_value=220.0, min_value=200, max_value=240, noise_std=0.1)
        sensor = VoltageSensor(config=config, behavior=behavior)

        # Peak hours (2 PM)
        timestamp = datetime(2024, 6, 17, 14, 0, 0)
        value = sensor.read_value(timestamp)

        # Should be slightly lower: 220 * 0.995 = 218.9
        assert 217.0 <= value <= 220.0

    def test_voltage_sensor_off_peak(self):
        """Test voltage during off-peak (slight rise)."""
        config = SensorConfig(
            sensor_id="voltage_001",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.VOLTAGE_SENSOR,
            unit="V",
        )
        behavior = SensorBehavior(base_value=220.0, min_value=200, max_value=240, noise_std=0.1)
        sensor = VoltageSensor(config=config, behavior=behavior)

        # Off-peak (2 AM)
        timestamp = datetime(2024, 6, 17, 2, 0, 0)
        value = sensor.read_value(timestamp)

        # Should be slightly higher: 220 * 1.002 = 220.44
        assert 220.0 <= value <= 222.0


class TestCurrentSensor:
    """Test CurrentSensor."""

    def test_current_sensor_creation(self):
        """Test creating current sensor."""
        config = SensorConfig(
            sensor_id="current_001",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.CURRENT_SENSOR,
            unit="A",
        )
        behavior = SensorBehavior(base_value=100.0, min_value=0, max_value=500, noise_std=2.0)

        sensor = CurrentSensor(config=config, behavior=behavior)

        assert sensor.sensor_id == "current_001"
        assert sensor.sensor_type == SensorType.CURRENT_SENSOR
        assert sensor.unit == "A"

    def test_current_sensor_business_hours(self):
        """Test current during business hours."""
        config = SensorConfig(
            sensor_id="current_001",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.CURRENT_SENSOR,
            unit="A",
        )
        behavior = SensorBehavior(base_value=100.0, min_value=0, max_value=500, noise_std=0.5)
        sensor = CurrentSensor(config=config, behavior=behavior)

        # Business hours (10 AM)
        timestamp = datetime(2024, 6, 17, 10, 0, 0)
        value = sensor.read_value(timestamp)

        # Should be at full load: 100 * 1.0 = 100
        assert 95.0 <= value <= 105.0

    def test_current_sensor_night(self):
        """Test current at night."""
        config = SensorConfig(
            sensor_id="current_001",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.CURRENT_SENSOR,
            unit="A",
        )
        behavior = SensorBehavior(base_value=100.0, min_value=0, max_value=500, noise_std=0.5)
        sensor = CurrentSensor(config=config, behavior=behavior)

        # Night (2 AM)
        timestamp = datetime(2024, 6, 17, 2, 0, 0)
        value = sensor.read_value(timestamp)

        # Should be at minimal load: 100 * 0.25 = 25
        assert 20.0 <= value <= 30.0


class TestTHDSensor:
    """Test THDSensor."""

    def test_thd_sensor_creation(self):
        """Test creating THD sensor."""
        config = SensorConfig(
            sensor_id="thd_001",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.THD_SENSOR,
            unit="%",
        )
        behavior = SensorBehavior(base_value=5.0, min_value=0, max_value=25, noise_std=0.3)

        sensor = THDSensor(config=config, behavior=behavior)

        assert sensor.sensor_id == "thd_001"
        assert sensor.sensor_type == SensorType.THD_SENSOR
        assert sensor.unit == "%"

    def test_thd_sensor_business_hours(self):
        """Test THD during business hours (higher)."""
        config = SensorConfig(
            sensor_id="thd_001",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.THD_SENSOR,
            unit="%",
        )
        behavior = SensorBehavior(base_value=5.0, min_value=0, max_value=25, noise_std=0.1)
        sensor = THDSensor(config=config, behavior=behavior)

        # Business hours (2 PM)
        timestamp = datetime(2024, 6, 17, 14, 0, 0)
        value = sensor.read_value(timestamp)

        # Should be higher: 5.0 * 1.3 = 6.5
        assert 6.0 <= value <= 7.0

    def test_thd_sensor_night(self):
        """Test THD at night (lower)."""
        config = SensorConfig(
            sensor_id="thd_001",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.THD_SENSOR,
            unit="%",
        )
        behavior = SensorBehavior(base_value=5.0, min_value=0, max_value=25, noise_std=0.1)
        sensor = THDSensor(config=config, behavior=behavior)

        # Night (2 AM)
        timestamp = datetime(2024, 6, 17, 2, 0, 0)
        value = sensor.read_value(timestamp)

        # Should be lower: 5.0 * 0.8 = 4.0
        assert 3.5 <= value <= 4.5


class TestPowerFactorSensor:
    """Test PowerFactorSensor."""

    def test_power_factor_creation(self):
        """Test creating power factor sensor."""
        config = SensorConfig(
            sensor_id="pf_001",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.POWER_FACTOR,
            unit="",
        )
        behavior = SensorBehavior(base_value=0.95, min_value=0.7, max_value=1.0, noise_std=0.01)

        sensor = PowerFactorSensor(config=config, behavior=behavior)

        assert sensor.sensor_id == "pf_001"
        assert sensor.sensor_type == SensorType.POWER_FACTOR
        assert sensor.unit == ""

    def test_power_factor_business_hours(self):
        """Test power factor during business hours."""
        config = SensorConfig(
            sensor_id="pf_001",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.POWER_FACTOR,
            unit="",
        )
        behavior = SensorBehavior(base_value=0.95, min_value=0.7, max_value=1.0, noise_std=0.005)
        sensor = PowerFactorSensor(config=config, behavior=behavior)

        # Business hours (2 PM)
        timestamp = datetime(2024, 6, 17, 14, 0, 0)
        value = sensor.read_value(timestamp)

        # Should be slightly lower: 0.95 * 0.98 = 0.931
        assert 0.92 <= value <= 0.94

    def test_power_factor_night(self):
        """Test power factor at night."""
        config = SensorConfig(
            sensor_id="pf_001",
            system=BuildingSystem.ELECTRICAL,
            sensor_type=SensorType.POWER_FACTOR,
            unit="",
        )
        behavior = SensorBehavior(base_value=0.95, min_value=0.7, max_value=1.0, noise_std=0.005)
        sensor = PowerFactorSensor(config=config, behavior=behavior)

        # Night (2 AM)
        timestamp = datetime(2024, 6, 17, 2, 0, 0)
        value = sensor.read_value(timestamp)

        # Should be at base: 0.95
        assert 0.94 <= value <= 0.96


class TestElectricalSensorFactory:
    """Test create_electrical_sensor factory function."""

    def test_create_power_meter(self):
        """Test creating power meter via factory."""
        sensor = create_electrical_sensor(
            sensor_id="power_001",
            sensor_type=SensorType.POWER_METER,
            floor=1,
            zone="Zone A",
            location="Main Panel",
        )

        assert isinstance(sensor, PowerMeterSensor)
        assert sensor.sensor_id == "power_001"
        assert sensor.system == BuildingSystem.ELECTRICAL
        assert sensor.sensor_type == SensorType.POWER_METER
        assert sensor.unit == "kW"
        assert sensor.floor == 1
        assert sensor.zone == "Zone A"

    def test_create_voltage_sensor(self):
        """Test creating voltage sensor via factory."""
        sensor = create_electrical_sensor(
            sensor_id="voltage_001",
            sensor_type=SensorType.VOLTAGE_SENSOR,
            floor=2,
        )

        assert isinstance(sensor, VoltageSensor)
        assert sensor.sensor_type == SensorType.VOLTAGE_SENSOR
        assert sensor.unit == "V"

    def test_create_current_sensor(self):
        """Test creating current sensor via factory."""
        sensor = create_electrical_sensor(
            sensor_id="current_001",
            sensor_type=SensorType.CURRENT_SENSOR,
        )

        assert isinstance(sensor, CurrentSensor)
        assert sensor.sensor_type == SensorType.CURRENT_SENSOR
        assert sensor.unit == "A"

    def test_create_thd_sensor(self):
        """Test creating THD sensor via factory."""
        sensor = create_electrical_sensor(
            sensor_id="thd_001",
            sensor_type=SensorType.THD_SENSOR,
        )

        assert isinstance(sensor, THDSensor)
        assert sensor.sensor_type == SensorType.THD_SENSOR
        assert sensor.unit == "%"

    def test_create_power_factor_sensor(self):
        """Test creating power factor sensor via factory."""
        sensor = create_electrical_sensor(
            sensor_id="pf_001",
            sensor_type=SensorType.POWER_FACTOR,
        )

        assert isinstance(sensor, PowerFactorSensor)
        assert sensor.sensor_type == SensorType.POWER_FACTOR
        assert sensor.unit == ""

    def test_factory_generates_valid_readings(self):
        """Test that factory-created sensors generate valid readings."""
        sensor_types = [
            SensorType.POWER_METER,
            SensorType.VOLTAGE_SENSOR,
            SensorType.CURRENT_SENSOR,
            SensorType.THD_SENSOR,
            SensorType.POWER_FACTOR,
        ]

        timestamp = datetime(2024, 6, 17, 14, 0, 0)

        for sensor_type in sensor_types:
            sensor = create_electrical_sensor(
                sensor_id=f"test_{sensor_type.value}",
                sensor_type=sensor_type,
            )
            value = sensor.read_value(timestamp)

            # All sensors should produce valid numeric values
            assert isinstance(value, float)
            assert sensor._behavior.min_value <= value <= sensor._behavior.max_value
