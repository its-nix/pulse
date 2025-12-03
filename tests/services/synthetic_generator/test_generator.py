from services.synthetic_generator.generator import HVACSensor, LeakSensor


def test_generator_normal_phase():
    metadata = {"floor": 1, "location": "Test Room"}
    generator = LeakSensor("TEST_SENSOR", metadata=metadata)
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
    generator = LeakSensor("TEST_SENSOR")
    generator.trigger_anomaly()
    
    # Immediately after start, it should still be close to normal
    reading = generator.generate_reading()
    assert 0.3 <= reading["value"] <= 0.7
    
    # Simulate time passing by modifying leak_start_time
    # Simulate 60 seconds passed (halfway to 120s ramp up)
    # Baseline should be around 0.5 + (3.0 - 0.5) * 0.5 = 1.75
    generator.leak_start_time -= 60 
    
    reading = generator.generate_reading()
    # Value should be around 1.75
    assert 1.5 <= reading["value"] <= 2.0
    
    # Simulate full ramp up
    generator.leak_start_time -= 60 # Total 120s
    reading = generator.generate_reading()
    # Value should be around 3.0
    assert 2.7 <= reading["value"] <= 3.3

def test_generator_reset():
    generator = LeakSensor("TEST_SENSOR")
    generator.trigger_anomaly()
    generator.leak_start_time -= 200 # Fully leaking
    
    generator.reset()
    reading = generator.generate_reading()
    assert 0.3 <= reading["value"] <= 0.7
    assert generator.is_leaking is False

def test_custom_configuration():
    generator = LeakSensor(
        "TEST_SENSOR", 
        normal_baseline=10.0, 
        leak_target=20.0,
        ramp_up_duration=10.0,
        unit="m3/h"
    )
    
    # Normal phase
    reading = generator.generate_reading()
    assert 9.5 <= reading["value"] <= 10.5
    assert reading["unit"] == "m3/h"
    
    # Leak phase
    generator.trigger_anomaly()
    generator.leak_start_time -= 10.0 # Full ramp up
    
    reading = generator.generate_reading()
    assert 19.5 <= reading["value"] <= 20.5


def test_hvac_sensor_normal_phase():
    generator = HVACSensor("HVAC_TEST")
    reading = generator.generate_reading()
    
    assert reading["sensorId"] == "HVAC_TEST"
    assert reading["system"] == "hvac"
    assert reading["unit"] == "Amps"
    
    # Baseline 10.0
    assert 9.0 <= reading["value"] <= 11.0

def test_hvac_sensor_overload_phase():
    generator = HVACSensor("HVAC_TEST", ramp_up_duration=10.0)
    generator.trigger_anomaly()
    
    # Simulate full ramp up
    generator.overload_start_time -= 10.0
    
    reading = generator.generate_reading()
    # Target 15.0
    assert 14.0 <= reading["value"] <= 16.0
    assert generator.is_overloaded is True

def test_hvac_sensor_reset():
    generator = HVACSensor("HVAC_TEST")
    generator.trigger_anomaly()
    generator.reset()
    
    assert generator.is_overloaded is False
    reading = generator.generate_reading()
    assert 9.0 <= reading["value"] <= 11.0
