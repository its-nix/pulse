# PdM PoC — Database Schema (High-Level)

This document describes the main tables for TimescaleDB and Postgres.

Types are indicative; adapt to your SQL dialect.

---

## TimescaleDB

### Table: raw_readings

- `timestamp` TIMESTAMPTZ (time)
- `sensor_id` TEXT
- `system` TEXT
- `value` DOUBLE PRECISION
- `metadata` JSONB (optional)

Hypertable partitioned by `timestamp`.

### Table: anomalies

- `timestamp` TIMESTAMPTZ
- `sensor_id` TEXT
- `system` TEXT
- `detection_method` TEXT
- `confidence` DOUBLE PRECISION
- `metric` TEXT
- `extra` JSONB (optional)

Hypertable partitioned by `timestamp`.

---

## Postgres

### Table: sensors

- `sensor_id` TEXT PRIMARY KEY
- `system` TEXT
- `floor` INT
- `location` TEXT
- `metadata` JSONB

### Table: alerts

- `alert_id` UUID PRIMARY KEY
- `sensor_id` TEXT REFERENCES sensors(sensor_id)
- `system` TEXT
- `floor` INT
- `location` TEXT
- `severity` TEXT  -- enum: CRITICAL, HIGH, MEDIUM, LOW
- `priority_score` DOUBLE PRECISION
- `message` TEXT
- `recommended_action` TEXT
- `status` TEXT     -- enum: NEW, ACKNOWLEDGED, RESOLVED
- `detection_method` TEXT
- `timestamp` TIMESTAMPTZ
- `last_updated` TIMESTAMPTZ

### Table: alert_insights

- `alert_id` UUID PRIMARY KEY REFERENCES alerts(alert_id)
- `summary` TEXT
- `likely_cause` TEXT
- `recommended_action` TEXT
- `severity_rationale` TEXT
- `confidence_explanation` TEXT
- `generated_at` TIMESTAMPTZ

### Table: users

- `user_id` UUID PRIMARY KEY
- `telegram_chat_id` TEXT
- `active` BOOLEAN DEFAULT TRUE

### Table: config

- `key` TEXT PRIMARY KEY
- `value` JSONB