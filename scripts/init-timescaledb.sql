-- Initialize TimescaleDB extension
CREATE EXTENSION IF NOT EXISTS timescaledb;

-- Create sensor readings table
CREATE TABLE IF NOT EXISTS sensor_readings (
    timestamp TIMESTAMPTZ NOT NULL,
    sensor_id VARCHAR(255) NOT NULL,
    value DOUBLE PRECISION NOT NULL,
    system VARCHAR(50) NOT NULL,
    sensor_type VARCHAR(50) NOT NULL,
    floor INTEGER,
    zone VARCHAR(50),
    location TEXT,
    unit VARCHAR(20),
    metadata JSONB
);

-- Convert to hypertable (time-series optimized)
SELECT create_hypertable('sensor_readings', 'timestamp', if_not_exists => TRUE);

-- Create indexes for common query patterns
CREATE INDEX IF NOT EXISTS idx_sensor_id_time
    ON sensor_readings (sensor_id, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_system_time
    ON sensor_readings (system, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_sensor_type_time
    ON sensor_readings (sensor_type, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_floor_time
    ON sensor_readings (floor, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_zone_time
    ON sensor_readings (zone, timestamp DESC);

-- Add retention policy (automatically delete data older than 90 days)
SELECT add_retention_policy('sensor_readings', INTERVAL '90 days', if_not_exists => TRUE);

-- Create continuous aggregate for hourly averages
CREATE MATERIALIZED VIEW IF NOT EXISTS sensor_readings_hourly
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 hour', timestamp) AS hour,
    sensor_id,
    system,
    sensor_type,
    floor,
    zone,
    AVG(value) AS avg_value,
    MIN(value) AS min_value,
    MAX(value) AS max_value,
    STDDEV(value) AS stddev_value,
    COUNT(*) AS reading_count
FROM sensor_readings
GROUP BY hour, sensor_id, system, sensor_type, floor, zone;

-- Add continuous aggregate refresh policy
-- (Refresh hourly aggregates automatically)
SELECT add_continuous_aggregate_policy('sensor_readings_hourly',
    start_offset => INTERVAL '3 hours',
    end_offset => INTERVAL '1 hour',
    schedule_interval => INTERVAL '1 hour',
    if_not_exists => TRUE
);

-- Create continuous aggregate for daily averages
CREATE MATERIALIZED VIEW IF NOT EXISTS sensor_readings_daily
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 day', timestamp) AS day,
    sensor_id,
    system,
    sensor_type,
    floor,
    zone,
    AVG(value) AS avg_value,
    MIN(value) AS min_value,
    MAX(value) AS max_value,
    STDDEV(value) AS stddev_value,
    COUNT(*) AS reading_count
FROM sensor_readings
GROUP BY day, sensor_id, system, sensor_type, floor, zone;

-- Add daily aggregate refresh policy
SELECT add_continuous_aggregate_policy('sensor_readings_daily',
    start_offset => INTERVAL '3 days',
    end_offset => INTERVAL '1 day',
    schedule_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

-- Create system summary table for quick dashboard queries
CREATE TABLE IF NOT EXISTS system_summary (
    system VARCHAR(50) PRIMARY KEY,
    sensor_count INTEGER NOT NULL,
    description TEXT,
    last_updated TIMESTAMPTZ DEFAULT NOW()
);

-- Insert initial system summary data
INSERT INTO system_summary (system, sensor_count, description) VALUES
    ('electrical', 215, 'Power meters, voltage, current, THD, power factor'),
    ('hvac', 1100, 'Temperature, humidity, CO2, airflow, pressure, VAV'),
    ('plumbing', 185, 'Water meters, leak detectors, pressure, tank level'),
    ('fire_safety', 2770, 'Smoke detectors, heat sensors, sprinklers, fire doors'),
    ('lighting', 2210, 'Occupancy, daylight, light levels, switches, emergency'),
    ('security', 510, 'Motion, access control, door contacts, CCTV, glass break'),
    ('elevators', 100, 'Position, door status, load, speed, operational status'),
    ('environmental', 570, 'Air quality, VOC, PM2.5, vibration, flood, noise'),
    ('smart_rooms', 500, 'Multi-sensors, room controllers'),
    ('parking', 510, 'Occupancy, LPR cameras, barriers, guidance'),
    ('other', 718, 'Kitchen, waste, irrigation, solar, battery, generator')
ON CONFLICT (system) DO NOTHING;

-- Create function to update system statistics
CREATE OR REPLACE FUNCTION update_system_statistics()
RETURNS TRIGGER AS $$
BEGIN
    -- Update last_updated timestamp for affected system
    UPDATE system_summary
    SET last_updated = NEW.timestamp
    WHERE system = NEW.system;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Create trigger to auto-update system statistics
DROP TRIGGER IF EXISTS trigger_update_system_stats ON sensor_readings;
CREATE TRIGGER trigger_update_system_stats
    AFTER INSERT ON sensor_readings
    FOR EACH ROW
    EXECUTE FUNCTION update_system_statistics();

-- Create anomaly detection helper view
CREATE OR REPLACE VIEW sensor_anomalies AS
SELECT
    sensor_id,
    system,
    sensor_type,
    timestamp,
    value,
    avg_value,
    stddev_value,
    (value - avg_value) / NULLIF(stddev_value, 0) AS z_score,
    CASE
        WHEN ABS((value - avg_value) / NULLIF(stddev_value, 0)) > 3 THEN 'anomaly'
        WHEN ABS((value - avg_value) / NULLIF(stddev_value, 0)) > 2 THEN 'warning'
        ELSE 'normal'
    END AS status
FROM (
    SELECT
        sr.sensor_id,
        sr.system,
        sr.sensor_type,
        sr.timestamp,
        sr.value,
        srh.avg_value,
        srh.stddev_value
    FROM sensor_readings sr
    LEFT JOIN sensor_readings_hourly srh
        ON time_bucket('1 hour', sr.timestamp) = srh.hour
        AND sr.sensor_id = srh.sensor_id
) subquery
WHERE stddev_value IS NOT NULL AND stddev_value > 0;

-- Create database user for ThingsBoard
CREATE DATABASE IF NOT EXISTS thingsboard;
GRANT ALL PRIVILEGES ON DATABASE thingsboard TO pdm_user;

-- Log initialization completion
DO $$
BEGIN
    RAISE NOTICE 'TimescaleDB initialization complete';
    RAISE NOTICE 'Database: pdm';
    RAISE NOTICE 'User: pdm_user';
    RAISE NOTICE 'Tables: sensor_readings (hypertable), system_summary';
    RAISE NOTICE 'Views: sensor_readings_hourly, sensor_readings_daily, sensor_anomalies';
    RAISE NOTICE 'Retention policy: 90 days';
END $$;
