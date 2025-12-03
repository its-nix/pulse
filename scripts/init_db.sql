-- Database Initialization Script (Postgres - Metadata)
-- Mounted to /docker-entrypoint-initdb.d/ in Postgres container

-- Table: sensors
CREATE TABLE IF NOT EXISTS sensors (
    sensor_id TEXT PRIMARY KEY,
    system TEXT,
    floor INT,
    location TEXT,
    metadata JSONB
);

-- Table: alerts
CREATE TABLE IF NOT EXISTS alerts (
    alert_id UUID PRIMARY KEY,
    sensor_id TEXT REFERENCES sensors(sensor_id),
    system TEXT,
    floor INT,
    location TEXT,
    severity TEXT, -- enum: CRITICAL, HIGH, MEDIUM, LOW
    priority_score DOUBLE PRECISION,
    message TEXT,
    recommended_action TEXT,
    status TEXT, -- enum: NEW, ACKNOWLEDGED, RESOLVED
    detection_method TEXT,
    timestamp TIMESTAMPTZ,
    last_updated TIMESTAMPTZ
);

-- Table: alert_insights
CREATE TABLE IF NOT EXISTS alert_insights (
    alert_id UUID PRIMARY KEY REFERENCES alerts(alert_id),
    summary TEXT,
    likely_cause TEXT,
    recommended_action TEXT,
    severity_rationale TEXT,
    confidence_explanation TEXT,
    generated_at TIMESTAMPTZ
);

-- Table: users
CREATE TABLE IF NOT EXISTS users (
    user_id UUID PRIMARY KEY,
    telegram_chat_id TEXT,
    active BOOLEAN DEFAULT TRUE
);

-- Table: config
CREATE TABLE IF NOT EXISTS config (
    key TEXT PRIMARY KEY,
    value JSONB
);
