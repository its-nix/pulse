# PdM PoC — Architecture

## 1. Overview

The system is composed of several microservices, a Kafka event bus, and two databases (TimescaleDB + Postgres). A Web UI interacts only with the `dashboard-api`.

Backend services:

- `synthetic-generator`
- `ingestion-service`
- `anomaly-service`
- `alert-service`
- `ai-insight-service`
- `telegram-service`
- `dashboard-api`
- Optional: `thingsboard-bridge` (later milestone)

Datastores:

- **TimescaleDB** for time-series data.
- **Postgres** for metadata, alerts, insights, users.
- **Kafka** as the event bus.

Web/UI:

- React/TypeScript SPA under `web-ui/`.
- External platform: ThingsBoard (for later milestones; not in M1).

## 2. Services and Responsibilities

### synthetic-generator

- Generates synthetic sensor readings for different systems.
- Publishes JSON messages to Kafka topic `sensor.readings`.

### ingestion-service

- Consumes `sensor.readings`.
- Validates and normalizes messages.
- Writes to `raw_readings` (TimescaleDB).
- Publishes normalized messages to Kafka topic `sensor.normalized`.

### anomaly-service

- Consumes `sensor.normalized`.
- Applies anomaly detection (EWMA in M1).
- Writes anomalies to TimescaleDB `anomalies`.
- Publishes anomaly events to Kafka topic `anomalies.detected`.

### alert-service

- Consumes `anomalies.detected`.
- Computes `priorityScore` and `severity`.
- Generates alert messages and recommendations.
- Writes alerts to Postgres `alerts`.
- Publishes `alerts.created` and `alerts.updated` to Kafka.

### ai-insight-service

- Consumes `alerts.created`.
- Queries Postgres (`alerts`, `sensors`) and TimescaleDB (`raw_readings`, `anomalies`).
- Generates insight objects for each alert.
- Writes to Postgres `alert_insights`.

### telegram-service

- Consumes `alerts.created`.
- For HIGH/CRITICAL alerts:
  - Queries Postgres `users`.
  - Sends Telegram messages via Bot API.
- Logs successes/failures.

### dashboard-api

- REST + optional WebSocket API for the Web UI.
- Reads from Postgres and TimescaleDB.
- Exposes endpoints described in `docs/API.md`.
- Optionally proxies demo control commands to `synthetic-generator` (e.g. `/demo/start`).

### thingsboard-bridge (later milestone)

- Optional service that forwards telemetry and/or alerts to ThingsBoard.

For M1, ThingsBoard integration is **out of scope**.

## 3. Datastores

### TimescaleDB

Tables:

- `raw_readings(timestamp, sensor_id, system, value, metadata)`
- `anomalies(timestamp, sensor_id, detection_method, confidence, metric, extra)`

### Postgres

Tables:

- `sensors(sensor_id, system, floor, location, metadata)`
- `alerts(alert_id, sensor_id, severity, priority_score, message, recommended_action, status, timestamp, last_updated)`
- `alert_insights(alert_id, summary, likely_cause, recommended_action, severity_rationale, confidence_explanation, generated_at)`
- `users(user_id, telegram_chat_id, active)`
- `config(key, value)`

See `docs/SCHEMA.md` for detailed columns and types.

## 4. Kafka Topics

See `docs/EVENTS.md` for detailed schemas.

Canonical topics:

- `sensor.readings` — raw synthetic readings (synthetic-generator → ingestion-service).
- `sensor.normalized` — normalized readings (ingestion-service → anomaly-service, thingsboard-bridge).
- `anomalies.detected` — anomaly events (anomaly-service → alert-service).
- `alerts.created` — new alerts (alert-service → ai-insight-service, telegram-service, dashboard-api).
- `alerts.updated` — alert updates (alert-service → dashboard-api, optional).

## 5. Architectural Rules

- Web UI talks only to `dashboard-api`.
- Services never access each other’s private tables directly.
- All cross-service communication is via Kafka or HTTP APIs.
- Services are stateless; persistent state is in TimescaleDB/Postgres and Kafka.