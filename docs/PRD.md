# PdM PoC — Product Requirements Document (PRD)

## 1. Summary

Build an end-to-end Predictive Maintenance (PdM) Proof of Concept for a large smart building with ~10k–15k sensors.

The PoC must:

- Simulate realistic building sensor data (HVAC, electrical, plumbing, environment).
- Detect anomalies using simple, interpretable models (EWMA, later Isolation Forest).
- Convert anomalies into prioritized alerts with human-readable messages.
- Provide AI-style insights per alert (summary, likely cause, recommended action).
- Notify operators via Telegram for high/critical alerts.
- Expose a triage-first dashboard API and Web UI.
- Support a deterministic demo mode with scripted scenarios.

Non-goals: full BMS protocol integration, multi-building support, advanced RUL models, complex RBAC, or edge deployment.

---

## 2. Personas

### Building Operator

- Monitors building systems.
- Needs a prioritized view of active issues.
- Needs clear, actionable recommendations.
- Receives urgent alerts on Telegram.

### Facility Manager / Investor

- Evaluates the value of PdM and ML capabilities.
- Observes demo scenarios end-to-end.
- Needs to understand how alerts are generated and why they matter.

---

## 3. Core Functional Requirements

### 3.1 Synthetic Data Generator (synthetic-generator)

- Generate sensor readings for multiple systems (start with plumbing; later HVAC and electrical).
- Support deterministic scripted scenarios:

  - **Slow leak** (plumbing): water flow gradually increases above normal off-hours baseline.
  - **HVAC failure** (later milestone): electrical current increases while airflow decreases.
  - **Electrical THD drift** (later milestone): THD rises slowly toward a threshold.
  - **Stuck sensor** (later milestone): constant reading with no variance.

- Publish events to Kafka topic `sensor.readings`.

Payload (JSON):

- `timestamp` (ISO 8601 string)
- `sensorId` (string)
- `system` (string: `plumbing`, `hvac`, `electrical`, etc.)
- `value` (float)
- Optional `metadata` (object)

### 3.2 Ingestion Service (ingestion-service)

- Consume `sensor.readings` from Kafka.
- Validate and normalize incoming messages.
- Write time-series data to TimescaleDB table `raw_readings`.
- Publish normalized messages to Kafka topic `sensor.normalized`.

### 3.3 Anomaly Service (anomaly-service)

- Consume `sensor.normalized` from Kafka.
- Apply:

  - **M1**: EWMA drift detection for simple univariate drift (slow leak).
  - **Later**: Isolation Forest for multivariate anomalies (HVAC).
  - **Later**: Rule-based stuck-sensor detection.

- For each anomaly:

  - Persist to TimescaleDB `anomalies`.
  - Publish an `anomalies.detected` event to Kafka.

### 3.4 Alert Service (alert-service)

- Consume `anomalies.detected` events.
- Derive:

  - `priorityScore` (0–1) from model confidence.
  - `severity` ∈ {CRITICAL, HIGH, MEDIUM, LOW}.

- Generate:

  - `message` (short description).
  - `recommendedAction` (clear next step for operator).

- Persist alerts to Postgres `alerts` with lifecycle status {NEW, ACKNOWLEDGED, RESOLVED}.
- Publish `alerts.created` (and `alerts.updated` on state changes) to Kafka.

### 3.5 AI Insight Service (ai-insight-service)

- Consume `alerts.created` events.
- Retrieve context:

  - Alert.
  - Sensor metadata.
  - Recent time-series from `raw_readings`.
  - Recent anomalies from `anomalies`.

- Generate insight:

  - `summary`
  - `likelyCause`
  - `recommendedAction`
  - `severityRationale`
  - `confidenceExplanation`

- Persist insights to Postgres `alert_insights`.

### 3.6 Telegram Service (telegram-service)

- Consume `alerts.created` from Kafka.
- For `severity` ∈ {HIGH, CRITICAL}:

  - Look up subscribed operators from Postgres `users`.
  - Send Telegram messages via Bot API.

- Handle basic retry and logging.

### 3.7 Dashboard API (dashboard-api) and Web UI

Dashboard API endpoints (see `docs/API.md` for details):

- `GET /alerts` — triage list of alerts.
- `GET /alerts/{alertId}` — alert detail (alert + insight + sensor + trend + anomalies).
- `PATCH /alerts/{alertId}` — update status (ACKNOWLEDGED, RESOLVED).
- `GET /trends/{sensorId}` — time-series data.
- `GET /overview` — system-level stats.
- `POST /demo/start`, `POST /demo/reset` — control demo mode.

Web UI (React/TypeScript under `web-ui/`):

- Triage view:

  - List of alerts with severity, message, system, location, timestamp.
  - Filters by severity and system.

- Alert detail view:

  - AI insight.
  - Trend chart(s).
  - Sensor metadata.
  - Anomalies overlay.
  - Actions: acknowledge, resolve.

- Demo controls:

  - Start / reset demo mode.

---

## 4. Non-Functional Requirements

- **Throughput**: PoC should handle at least 5k sensor messages/sec in a dev environment.
- **Latency**:
  - Ingestion → anomaly detection → alert creation end-to-end < 5 seconds.
  - `GET /alerts` p95 latency < 200 ms under typical PoC load.
- **Scalability**:
  - All services stateless; scale horizontally.
  - Kafka as the shared event bus.
- **Reliability**:
  - Target 99.9% uptime for PoC environment.
- **Security**:
  - API-key-based auth for `dashboard-api` in non-local environment.
  - HTTPS outside localhost.
- **Observability**:
  - Structured logging in each service.
  - Basic metrics (alert counts, anomaly counts, Telegram error counts).

---

## 5. Demo Mode Requirements

- `POST /demo/start` triggers a deterministic sequence of anomalies for M1.
- M1 sequence (slow leak only):

  - T+0s: normal data.
  - T+30s: start leak drift for `LEAK_SENSOR_01`.
  - After enough drift (based on EWMA configuration), an anomaly and alert must appear.

- Operators should be able to:

  - Start demo.
  - Watch triage view populate with leak alerts.
  - Open alert detail, see AI insight and chart.
  - Receive a Telegram notification.

---

## 6. Out of Scope (Hard Non-Goals)

- Full BMS protocol integration (BACnet, Modbus, OPC UA).
- Multi-building or tenant-aware architecture.
- Detailed RUL prediction or deep learning models in the PoC.
- Advanced user and permission management.
- Edge deployment on physical controllers.