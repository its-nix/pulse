import pytest

from services.synthetic_generator.generator import (
    LinearRampSensor,
    SinusoidalSensor,
    DiscreteSensor,
    create_sensor,
)


# Parametrized test to verify all sensor classes inherit correctly
@pytest.mark.parametrize(
    "sensor_type,expected_system,expected_unit",
    [
        ("PowerMeterSensor", "electrical", "kW"),
        ("TemperatureSensor", "hvac", "°C"),
        ("SmokeDetectorSensor", "fire_safety", "% obs/m"),  # obscuration per meter
        ("MotionSensor", "security", "activity"),
        ("ElevatorLoadSensor", "elevators", "kg"),
        ("ParkingOccupancySensor", "parking", "%"),
    ],
)
def test_sensor_class_defaults(sensor_type, expected_system, expected_unit):
    """Verify each sensor type has correct system and unit defaults."""
    sensor = create_sensor(sensor_type, sensor_id="TEST_001")

    reading = sensor.generate_reading()
    assert reading["sensorId"] == "TEST_001"
    assert reading["system"] == expected_system
    assert reading["unit"] == expected_unit
    assert "value" in reading
    assert "timestamp" in reading


@pytest.mark.parametrize(
    "sensor_type",
    [
        "PowerMeterSensor",
        "TemperatureSensor",
        "SmokeDetectorSensor",
        "MotionSensor",
        "ElevatorLoadSensor",
        "ParkingOccupancySensor",
    ],
)
def test_sensor_class_anomaly_behavior(sensor_type):
    """Verify anomaly trigger and reset work for all sensor types."""
    sensor = create_sensor(sensor_type, sensor_id="TEST_001")

    # Should start in normal state
    assert sensor.is_anomalous is False

    # Trigger anomaly
    sensor.trigger_anomaly()
    assert sensor.is_anomalous is True

    # Reset
    sensor.reset()
    assert sensor.is_anomalous is False


def test_generic_sensor_normal_phase():
    sensor = LinearRampSensor(
        sensor_id="TEST_GENERIC",
        system="test_system",
        unit="units",
        normal_baseline=100.0,
        anomaly_target=200.0,
    )

    reading = sensor.generate_reading()
    assert reading["sensorId"] == "TEST_GENERIC"
    assert reading["system"] == "test_system"
    assert reading["unit"] == "units"

    # Baseline 100.0
    assert 99.0 <= reading["value"] <= 101.0


def test_generic_sensor_anomaly_phase():
    sensor = LinearRampSensor(
        sensor_id="TEST_GENERIC",
        system="test_system",
        unit="units",
        normal_baseline=100.0,
        anomaly_target=200.0,
        ramp_up_duration=10.0,
    )

    sensor.trigger_anomaly()

    # Simulate full ramp up
    sensor.anomaly_start_time -= 10.0

    reading = sensor.generate_reading()
    # Target 200.0
    assert 199.0 <= reading["value"] <= 201.0
    assert sensor.is_anomalous is True


def test_generic_sensor_reset():
    sensor = LinearRampSensor(
        sensor_id="TEST_GENERIC",
        system="test_system",
        unit="units",
        normal_baseline=100.0,
        anomaly_target=200.0,
    )

    sensor.trigger_anomaly()
    sensor.reset()

    assert sensor.is_anomalous is False
    reading = sensor.generate_reading()
    assert 99.0 <= reading["value"] <= 101.0


def test_sinusoidal_sensor():
    """Test sinusoidal pattern sensor (e.g., TemperatureSensor)."""
    sensor = create_sensor("TemperatureSensor", "TEMP_TEST")

    # Verify it's a sinusoidal sensor
    assert isinstance(sensor, SinusoidalSensor)

    reading = sensor.generate_reading()
    assert reading["system"] == "hvac"
    assert reading["unit"] == "°C"

    # Baseline 22.0 with amplitude 2.0
    # Value should be in reasonable range accounting for sine wave
    assert 18.0 <= reading["value"] <= 26.0


def test_discrete_sensor():
    """Test discrete pattern sensor (e.g., OccupancySensor)."""
    sensor = create_sensor("OccupancySensor", "OCCUP_TEST")

    # Verify it's a discrete sensor
    assert isinstance(sensor, DiscreteSensor)

    reading = sensor.generate_reading()
    assert reading["system"] == "lighting"
    assert reading["unit"] == "presence"

    # Value should be 0 or 1
    assert reading["value"] in [0, 1]

    # Trigger anomaly - should force anomaly_state (1)
    sensor.trigger_anomaly()
    reading = sensor.generate_reading()
    assert reading["value"] == 1


def test_factory_invalid_sensor_type():
    """Test that factory raises error for invalid sensor type."""
    with pytest.raises(ValueError, match="Unknown sensor type"):
        create_sensor("NonExistentSensor", "TEST_001")


def test_factory_metadata():
    """Test that factory properly passes metadata."""
    metadata = {"floor": 5, "location": "Office A", "zone": "North"}
    sensor = create_sensor("LeakSensor", "LEAK_01", metadata=metadata)

    reading = sensor.generate_reading()
    assert reading["metadata"] == metadata
