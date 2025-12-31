from services.synthetic_generator.generator import create_sensor


def test_generator_normal_phase():
    metadata = {"floor": 1, "location": "Test Room"}
    generator = create_sensor("LeakSensor", "TEST_SENSOR", metadata=metadata)
    reading = generator.generate_reading()

    assert reading["sensorId"] == "TEST_SENSOR"
    assert reading["system"] == "plumbing"
    assert reading["metadata"] == metadata
    assert "timestamp" in reading
    assert "value" in reading

    # Check baseline around 0.5
    # Allow some noise, say within 0.3 to 0.7 (3 std devs is 0.15, so 0.35-0.65 mostly)
    assert 0.3 <= reading["value"] <= 0.7


def test_generator_leak_phase():
    generator = create_sensor("LeakSensor", "TEST_SENSOR")
    generator.trigger_anomaly()

    # Immediately after start, it should still be close to normal
    reading = generator.generate_reading()
    assert 0.3 <= reading["value"] <= 0.7

    # Simulate time passing by modifying anomaly_start_time
    # Simulate 60 seconds passed (halfway to 120s ramp up)
    # Baseline should be around 0.5 + (3.0 - 0.5) * 0.5 = 1.75
    generator.anomaly_start_time -= 60

    reading = generator.generate_reading()
    # Value should be around 1.75
    assert 1.5 <= reading["value"] <= 2.0

    # Simulate full ramp up
    generator.anomaly_start_time -= 60  # Total 120s
    reading = generator.generate_reading()
    # Value should be around 3.0
    assert 2.7 <= reading["value"] <= 3.3


def test_generator_reset():
    generator = create_sensor("LeakSensor", "TEST_SENSOR")
    generator.trigger_anomaly()
    generator.anomaly_start_time -= 200  # Fully leaking

    generator.reset()
    reading = generator.generate_reading()
    assert 0.3 <= reading["value"] <= 0.7
    assert generator.is_anomalous is False


def test_hvac_sensor_normal_phase():
    generator = create_sensor("HVACSensor", "HVAC_TEST")
    reading = generator.generate_reading()

    assert reading["sensorId"] == "HVAC_TEST"
    assert reading["system"] == "hvac"
    assert reading["unit"] == "Amps"

    # Baseline 10.0
    assert 9.0 <= reading["value"] <= 11.0


def test_hvac_sensor_overload_phase():
    generator = create_sensor("HVACSensor", "HVAC_TEST")
    generator.trigger_anomaly()

    # Simulate full ramp up (60s ramp duration from YAML)
    generator.anomaly_start_time -= 60.0

    reading = generator.generate_reading()
    # Target 15.0
    assert 14.0 <= reading["value"] <= 16.0
    assert generator.is_anomalous is True


def test_hvac_sensor_reset():
    generator = create_sensor("HVACSensor", "HVAC_TEST")
    generator.trigger_anomaly()
    generator.reset()

    assert generator.is_anomalous is False
    reading = generator.generate_reading()
    assert 9.0 <= reading["value"] <= 11.0
