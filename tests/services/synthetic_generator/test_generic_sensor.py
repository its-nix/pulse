import pytest

from services.synthetic_generator.generator import (
    ElevatorLoadSensor,
    LinearRampSensor,
    MotionSensor,
    ParkingOccupancySensor,
    PowerMeterSensor,
    SmokeDetectorSensor,
    TemperatureSensor,
)


# Parametrized test to verify all sensor classes inherit correctly
@pytest.mark.parametrize("sensor_class,expected_system,expected_unit", [
    (PowerMeterSensor, "electrical", "kW"),
    (TemperatureSensor, "hvac", "°C"),
    (SmokeDetectorSensor, "fire_safety", "% obs/m"),  # obscuration per meter
    (MotionSensor, "security", "activity"),
    (ElevatorLoadSensor, "elevators", "kg"),
    (ParkingOccupancySensor, "parking", "%"),
])
def test_sensor_class_defaults(sensor_class, expected_system, expected_unit):
    """Verify each sensor class has correct system and unit defaults."""
    sensor = sensor_class(sensor_id="TEST_001")
    
    reading = sensor.generate_reading()
    assert reading["sensorId"] == "TEST_001"
    assert reading["system"] == expected_system
    assert reading["unit"] == expected_unit
    assert "value" in reading
    assert "timestamp" in reading


@pytest.mark.parametrize("sensor_class", [
    PowerMeterSensor,
    TemperatureSensor,
    SmokeDetectorSensor,
    MotionSensor,
    ElevatorLoadSensor,
    ParkingOccupancySensor,
])
def test_sensor_class_anomaly_behavior(sensor_class):
    """Verify anomaly trigger and reset work for all sensor classes."""
    sensor = sensor_class(sensor_id="TEST_001")
    
    # Should start in normal state
    assert sensor.is_anomalous is False
    
    # Trigger anomaly
    sensor.trigger_anomaly()
    assert sensor.is_anomalous is True
    assert sensor.anomaly_start_time is not None
    
    # Reset
    sensor.reset()
    assert sensor.is_anomalous is False
    assert sensor.anomaly_start_time is None


def test_generic_sensor_normal_phase():
    sensor = LinearRampSensor(
        sensor_id="TEST_GENERIC",
        system="test_system",
        unit="units",
        normal_baseline=100.0,
        anomaly_target=200.0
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
        ramp_up_duration=10.0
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
        anomaly_target=200.0
    )
    
    sensor.trigger_anomaly()
    sensor.reset()
    
    assert sensor.is_anomalous is False
    reading = sensor.generate_reading()
    assert 99.0 <= reading["value"] <= 101.0
