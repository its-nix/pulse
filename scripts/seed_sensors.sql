-- Seed Sensors Script
-- Inserts initial sensor data into the 'sensors' table (Postgres)

-- 1. Plumbing: Leak Sensor (Required for M1)
INSERT INTO sensors (sensor_id, system, floor, location, metadata)
VALUES (
    'LEAK_SENSOR_01',
    'plumbing',
    1,
    'Restroom North',
    '{"type": "leak_detector", "manufacturer": "AquaSafe", "install_date": "2024-01-15"}'
) ON CONFLICT (sensor_id) DO NOTHING;

-- 2. HVAC: Temperature Sensor (Demonstrating generic design)
INSERT INTO sensors (sensor_id, system, floor, location, metadata)
VALUES (
    'HVAC_SENSOR_01',
    'hvac',
    4,
    'Open Space Zone A',
    '{"type": "temperature", "unit": "celsius", "manufacturer": "ClimateControl", "threshold_max": 26.0}'
) ON CONFLICT (sensor_id) DO NOTHING;

-- 3. Electrical: Power Meter (Demonstrating generic design)
INSERT INTO sensors (sensor_id, system, floor, location, metadata)
VALUES (
    'ELEC_SENSOR_01',
    'electrical',
    -1,
    'Main Switchboard',
    '{"type": "power_meter", "unit": "kWh", "phase": "3-phase"}'
) ON CONFLICT (sensor_id) DO NOTHING;

-- 4. Fire Safety: Smoke Detector (Demonstrating generic design)
INSERT INTO sensors (sensor_id, system, floor, location, metadata)
VALUES (
    'FIRE_SENSOR_01',
    'fire_safety',
    10,
    'Server Room',
    '{"type": "smoke_detector", "sensitivity": "high", "last_test": "2024-06-01"}'
) ON CONFLICT (sensor_id) DO NOTHING;
