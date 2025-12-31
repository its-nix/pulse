-- Database Initialization Script (Postgres 16 with TimescaleDB Extension)
-- Consolidated script for metadata + time-series tables
-- Mounted to /docker-entrypoint-initdb.d/ in Postgres container

-- Enable TimescaleDB extension
CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE;

-- ====================================
-- METADATA TABLES (Regular Postgres)
-- ====================================

-- Table: sensors
-- Sensor metadata and configuration
CREATE TABLE IF NOT EXISTS sensors (
    sensor_id TEXT PRIMARY KEY,
    system TEXT NOT NULL,
    floor INT,
    location TEXT,
    metadata JSONB
);

CREATE INDEX IF NOT EXISTS idx_sensors_system ON sensors(system);
CREATE INDEX IF NOT EXISTS idx_sensors_floor ON sensors(floor);

-- Table: alerts
-- Alert lifecycle management
CREATE TABLE IF NOT EXISTS alerts (
    alert_id UUID PRIMARY KEY,
    sensor_id TEXT REFERENCES sensors(sensor_id),
    system TEXT,
    floor INT,
    location TEXT,
    severity TEXT NOT NULL, -- enum: CRITICAL, HIGH, MEDIUM, LOW
    priority_score DOUBLE PRECISION NOT NULL,
    message TEXT NOT NULL,
    recommended_action TEXT,
    status TEXT NOT NULL DEFAULT 'NEW', -- enum: NEW, ACKNOWLEDGED, RESOLVED
    detection_method TEXT,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_updated TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_alerts_sensor_id ON alerts(sensor_id);
CREATE INDEX IF NOT EXISTS idx_alerts_status ON alerts(status);
CREATE INDEX IF NOT EXISTS idx_alerts_severity ON alerts(severity);
CREATE INDEX IF NOT EXISTS idx_alerts_timestamp ON alerts(timestamp DESC);

-- Table: alert_insights
-- AI-generated insights for alerts (template-based in M1, LLM in M5)
CREATE TABLE IF NOT EXISTS alert_insights (
    alert_id UUID PRIMARY KEY REFERENCES alerts(alert_id) ON DELETE CASCADE,
    summary TEXT,
    likely_cause TEXT,
    recommended_action TEXT,
    severity_rationale TEXT,
    confidence_explanation TEXT,
    generated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- REMOVED: users table (unused - YAGNI)
-- REMOVED: config table (unused - YAGNI)

-- ====================================
-- TIME-SERIES TABLES (TimescaleDB Hypertables)
-- ====================================

-- Table: raw_readings
-- All sensor telemetry with 5-year retention (BMS requirement)
CREATE TABLE IF NOT EXISTS raw_readings (
    timestamp TIMESTAMPTZ NOT NULL,
    sensor_id TEXT NOT NULL,
    system TEXT NOT NULL,
    value DOUBLE PRECISION NOT NULL,
    metadata JSONB
);

-- Convert to hypertable (partitioned by time for efficient time-series queries)
SELECT create_hypertable('raw_readings', 'timestamp', if_not_exists => TRUE);

-- Indexes for common query patterns
CREATE INDEX IF NOT EXISTS idx_raw_readings_sensor_id_timestamp
    ON raw_readings(sensor_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_raw_readings_system_timestamp
    ON raw_readings(system, timestamp DESC);

-- Retention policy: 5 years (as per Poalim Center requirements)
-- SELECT add_retention_policy('raw_readings', INTERVAL '5 years', if_not_exists => TRUE);

-- Table: anomalies
-- Detected anomalies from ML algorithms
CREATE TABLE IF NOT EXISTS anomalies (
    timestamp TIMESTAMPTZ NOT NULL,
    sensor_id TEXT NOT NULL,
    system TEXT NOT NULL,
    detection_method TEXT NOT NULL, -- EWMA, IsolationForest, ThresholdExceeded, etc.
    confidence DOUBLE PRECISION NOT NULL,
    metric TEXT,
    extra JSONB
);

-- Convert to hypertable
SELECT create_hypertable('anomalies', 'timestamp', if_not_exists => TRUE);

-- Indexes for anomaly queries
CREATE INDEX IF NOT EXISTS idx_anomalies_sensor_id_timestamp
    ON anomalies(sensor_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_anomalies_detection_method
    ON anomalies(detection_method);

-- Table: detector_states
-- Stateful ML algorithm state (EWMA parameters, model weights, etc.)
CREATE TABLE IF NOT EXISTS detector_states (
    sensor_id TEXT NOT NULL,
    detection_method TEXT NOT NULL,
    state JSONB NOT NULL, -- Flexible state storage for different algorithms
    last_updated TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (sensor_id, detection_method)
);

-- EWMA-specific columns (backward compatibility - will be migrated to state JSONB)
-- TODO: Migrate existing EWMA code to use state JSONB
ALTER TABLE detector_states
    ADD COLUMN IF NOT EXISTS ewma DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS baseline DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS consecutive_drift_count INT,
    ADD COLUMN IF NOT EXISTS initialized BOOLEAN;

CREATE INDEX IF NOT EXISTS idx_detector_states_updated
    ON detector_states(last_updated DESC);

-- ====================================
-- COMMENTS
-- ====================================

COMMENT ON TABLE sensors IS 'Sensor metadata and configuration';
COMMENT ON TABLE alerts IS 'Alert lifecycle management';
COMMENT ON TABLE alert_insights IS 'AI-generated insights (template-based M1, LLM M5+)';
COMMENT ON TABLE raw_readings IS 'Time-series sensor telemetry (5-year retention)';
COMMENT ON TABLE anomalies IS 'Detected anomalies from ML algorithms';
COMMENT ON TABLE detector_states IS 'Stateful ML algorithm parameters';

-- ====================================
-- COMPLETION MESSAGE
-- ====================================

DO $$
BEGIN
    RAISE NOTICE 'PdM PoC Database Initialized Successfully';
    RAISE NOTICE 'TimescaleDB Extension: %', (SELECT extversion FROM pg_extension WHERE extname = 'timescaledb');
    RAISE NOTICE 'Tables Created: sensors, alerts, alert_insights, raw_readings, anomalies, detector_states';
    RAISE NOTICE 'Hypertables: raw_readings, anomalies';
END $$;
