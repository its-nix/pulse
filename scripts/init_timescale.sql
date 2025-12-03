-- Database Initialization Script (TimescaleDB - Time-series)
-- Mounted to /docker-entrypoint-initdb.d/ in Timescale container

-- Table: raw_readings
CREATE TABLE IF NOT EXISTS raw_readings (
    timestamp TIMESTAMPTZ NOT NULL,
    sensor_id TEXT NOT NULL,
    system TEXT,
    value DOUBLE PRECISION,
    metadata JSONB
);

-- Convert to hypertable
SELECT create_hypertable('raw_readings', 'timestamp', if_not_exists => TRUE);

-- Table: anomalies
CREATE TABLE IF NOT EXISTS anomalies (
    timestamp TIMESTAMPTZ NOT NULL,
    sensor_id TEXT NOT NULL,
    system TEXT,
    detection_method TEXT,
    confidence DOUBLE PRECISION,
    metric TEXT,
    extra JSONB
);

-- Convert to hypertable
SELECT create_hypertable('anomalies', 'timestamp', if_not_exists => TRUE);
