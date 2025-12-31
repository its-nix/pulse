-- Seed Sensors Script
-- Inserts initial sensor data into the 'sensors' table (Postgres)

-- Electrical
INSERT INTO sensors (sensor_id, system, floor, location, metadata) VALUES
('ELEC_POWER_01', 'electrical', 1, 'Main Switchboard', '{"type": "power_meter"}'),
('ELEC_VOLTAGE_01', 'electrical', 1, 'Main Distribution Panel', '{"type": "voltage_sensor"}'),
('ELEC_THD_01', 'electrical', 1, 'UPS Room', '{"type": "thd_sensor"}')
ON CONFLICT (sensor_id) DO NOTHING;

-- HVAC
INSERT INTO sensors (sensor_id, system, floor, location, metadata) VALUES
('HVAC_MOTOR_01', 'hvac', 42, 'Roof AHU-1', '{"type": "motor_sensor"}'),
('HVAC_TEMP_01', 'hvac', 10, 'Office Zone A', '{"type": "temperature"}'),
('HVAC_HUMID_01', 'hvac', 10, 'Office Zone A', '{"type": "humidity"}'),
('HVAC_CO2_01', 'hvac', 5, 'Conference Room 1', '{"type": "co2_sensor"}'),
('HVAC_AIRFLOW_01', 'hvac', 42, 'Supply Duct AHU-1', '{"type": "airflow_sensor"}'),
('HVAC_PRESSURE_01', 'hvac', 42, 'Filter Bank AHU-1', '{"type": "pressure_sensor"}')
ON CONFLICT (sensor_id) DO NOTHING;

-- Plumbing
INSERT INTO sensors (sensor_id, system, floor, location, metadata) VALUES
('PLUMB_LEAK_01', 'plumbing', -1, 'Pump Room', '{"type": "leak_detector"}')
ON CONFLICT (sensor_id) DO NOTHING;

-- Fire Safety
INSERT INTO sensors (sensor_id, system, floor, location, metadata) VALUES
('FIRE_SMOKE_01', 'fire_safety', 2, 'Server Room', '{"type": "smoke_detector"}'),
('FIRE_HEAT_01', 'fire_safety', 0, 'Kitchen', '{"type": "heat_sensor"}'),
('FIRE_SPRINKLER_01', 'fire_safety', -1, 'Sprinkler Riser Room', '{"type": "sprinkler_sensor"}')
ON CONFLICT (sensor_id) DO NOTHING;

-- Lighting
INSERT INTO sensors (sensor_id, system, floor, location, metadata) VALUES
('LIGHT_OCCUP_01', 'lighting', 15, 'Open Office', '{"type": "occupancy_sensor"}'),
('LIGHT_LUX_01', 'lighting', 15, 'Open Office', '{"type": "light_level_sensor"}'),
('LIGHT_EMERG_01', 'lighting', 10, 'Stairwell A', '{"type": "emergency_light_sensor"}')
ON CONFLICT (sensor_id) DO NOTHING;

-- Security
INSERT INTO sensors (sensor_id, system, floor, location, metadata) VALUES
('SEC_MOTION_01', 'security', 0, 'Lobby', '{"type": "motion_sensor"}'),
('SEC_ACCESS_01', 'security', 0, 'Main Entrance', '{"type": "access_control_sensor"}')
ON CONFLICT (sensor_id) DO NOTHING;

-- Elevators
INSERT INTO sensors (sensor_id, system, floor, location, metadata) VALUES
('ELEV_POS_01', 'elevators', 0, 'Elevator Bank A - Cab 1', '{"type": "position_sensor"}'),
('ELEV_DOOR_01', 'elevators', 0, 'Elevator Bank A - Cab 1', '{"type": "door_sensor"}'),
('ELEV_LOAD_01', 'elevators', 0, 'Elevator Bank A - Cab 1', '{"type": "load_sensor"}')
ON CONFLICT (sensor_id) DO NOTHING;

-- Environmental
INSERT INTO sensors (sensor_id, system, floor, location, metadata) VALUES
('ENV_AQI_01', 'environmental', 20, 'Executive Floor', '{"type": "aqi_sensor"}'),
('ENV_VIBR_01', 'environmental', 42, 'Mechanical Room', '{"type": "vibration_sensor"}'),
('ENV_FLOOD_01', 'environmental', -8, 'Basement Sump', '{"type": "flood_sensor"}')
ON CONFLICT (sensor_id) DO NOTHING;

-- Smart Rooms
INSERT INTO sensors (sensor_id, system, floor, location, metadata) VALUES
('ROOM_COMFORT_01', 'smart_rooms', 30, 'Board Room', '{"type": "comfort_sensor"}')
ON CONFLICT (sensor_id) DO NOTHING;

-- Parking
INSERT INTO sensors (sensor_id, system, floor, location, metadata) VALUES
('PARK_OCCUP_01', 'parking', -2, 'Zone A', '{"type": "parking_occupancy_sensor"}')
ON CONFLICT (sensor_id) DO NOTHING;

-- Other Systems
INSERT INTO sensors (sensor_id, system, floor, location, metadata) VALUES
('WASTE_BIN_01', 'other', 0, 'Cafeteria', '{"type": "waste_bin_sensor"}'),
('IRRIG_SOIL_01', 'other', 42, 'Rooftop Garden', '{"type": "soil_moisture_sensor"}'),
('KITCHEN_FRIDGE_01', 'other', 0, 'Staff Kitchen', '{"type": "fridge_sensor"}')
ON CONFLICT (sensor_id) DO NOTHING;
