# Task Board

Legend:
- [ ] TODO
- [~] IN PROGRESS
- [x] DONE

Current active milestone: **M1 — Vertical Slice (EWMA Slow Leak)**  
Agents: work only on M1 tasks unless explicitly instructed.

Each task has:
- ID
- Service
- Description
- Dependencies
- Acceptance criteria

---

## Milestone M1 — Vertical Slice (EWMA Slow Leak)

Goal: full pipeline for `LEAK_SENSOR_01` using EWMA drift.

### infrastructure

- [x] S1: Database Setup
  - Service: infrastructure
  - Dependencies: none
  - Files: `scripts/init_db.sql`, `scripts/seed_sensors.sql`
  - Acceptance:
    - TimescaleDB and Postgres tables created according to SCHEMA.md.
    - `LEAK_SENSOR_01` inserted into `sensors` table.

- [x] S2: Shared Library Setup
  - Service: shared
  - Dependencies: none
  - Files: `common/`
  - Acceptance:
    - `common` package created.
    - Basic Kafka producer/consumer wrappers implemented.
    - Database connection utilities implemented.

### synthetic-generator

- [x] A1: Implement basic leak sensor stream
  - Service: synthetic-generator
  - Dependencies: none
  - Files: `services/synthetic_generator/` (to be created)
  - Acceptance:
    - Emits `LEAK_SENSOR_01` readings every 5 seconds.
    - Normal phase baseline ~0.5 (with small noise).
    - Leak phase baseline ~3.0 (with small noise).
    - **Refactored to OOP (BaseSensor, LeakSensor) with metadata and config support.**

- [x] A2: Implement demo start endpoint
  - Service: synthetic-generator
  - Dependencies: A1
  - Files: `services/synthetic_generator/http.py`
  - Acceptance:
    - POST `/demo/start` resets state and schedules leak phase to begin shortly.

- [ ] A3: Improve sensor data realism for demo fidelity
  - Service: synthetic-generator
  - Dependencies: A2
  - Files: `services/synthetic_generator/generator.py`
  - Acceptance:
    - Each sensor class generates realistic patterns for its type (e.g., sinusoidal temperature cycles, discrete occupancy states, correlated humidity/temperature).
    - Noise profiles match real-world sensor characteristics.
    - Anomaly patterns are realistic (gradual drift, sudden spikes, intermittent faults as appropriate per sensor type).
    - Demo presentation is visually impressive with believable data.

### ingestion-service

- [x] B1: Consume sensor.readings and write to TimescaleDB.raw_readings
  - Service: ingestion-service
  - Dependencies: A1
  - Files: `services/ingestion/`, `common/events.py`
  - Acceptance:
    - Messages on Kafka topic `sensor.readings` are validated and stored in `raw_readings`.
    - Invalid messages are logged and skipped.
  - Implementation Notes:
    - Define `SensorReadingEvent` Pydantic model in `common/events.py` (see Decision 006).
    - Validate incoming messages using Pydantic before processing.

- [ ] B2: Publish sensor.normalized events
  - Service: ingestion-service
  - Dependencies: B1
  - Files: `services/ingestion/`
  - Acceptance:
    - For each valid input, a normalized message is published to Kafka topic `sensor.normalized`.
    - Note: Ingestion is "dumb" — no DB enrichment. Payload contains ID, value, timestamp.

### anomaly-service

- [ ] C1: Implement EWMA drift detector
  - Service: anomaly-service
  - Dependencies: B2
  - Files: `services/anomaly/`
  - Acceptance:
    - EWMA is maintained per sensor.
    - For M1:
      - alpha (λ) = 0.3
      - Drift threshold: `ewma - baseline > 1.0`
      - Condition: threshold exceeded for at least 3 consecutive samples.
    - When above condition is met for `LEAK_SENSOR_01`, anomaly is flagged.

- [ ] C2: Consume sensor.normalized and emit anomalies.detected
  - Service: anomaly-service
  - Dependencies: C1
  - Files: `services/anomaly/`
  - Acceptance:
    - On detected drift for `LEAK_SENSOR_01`, an `anomalies.detected` event is published to Kafka.
    - Anomaly is stored in TimescaleDB `anomalies`.

### alert-service

- [ ] D1: Consume anomalies.detected and create alerts
  - Service: alert-service
  - Dependencies: C2
  - Files: `services/alert/`
  - Acceptance:
    - For each anomaly:
      - Fetch sensor details (floor, location) from Postgres `sensors` table.
      - priorityScore = confidence.
      - severity:
        - confidence >= 0.8 → HIGH.
        - For M1, anomalies below 0.8 may be ignored or logged only.
      - An alert row is inserted into Postgres `alerts` with status NEW.
      - Message describes possible slow leak; recommendedAction describes inspection.

- [ ] D2: Publish alerts.created events
  - Service: alert-service
  - Dependencies: D1
  - Files: `services/alert/`
  - Acceptance:
    - For each new alert, `alerts.created` is published to Kafka with matching fields.

### ai-insight-service

- [ ] E1: Consume alerts.created and generate template-based insights
  - Service: ai-insight-service
  - Dependencies: D2
  - Files: `services/ai_insight/`
  - Acceptance:
    - For each leak alert:
      - summary mentions `sensorId`, `system=plumbing`, and that flow is above normal baseline.
      - likelyCause: “Possible slow water leak or valve left partially open.”
      - recommendedAction: copied from alert.
      - severityRationale: explains HIGH severity due to damage/waste risk.
      - confidenceExplanation: includes confidence value and mentions EWMA drift.
    - Insights are stored in Postgres `alert_insights`.

### telegram-service

- [ ] F1: Send Telegram messages for HIGH alerts
  - Service: telegram-service
  - Dependencies: D2
  - Files: `services/telegram/`
  - Acceptance:
    - For each HIGH leak alert:
      - A Telegram message is sent to a configured test chat ID.
      - Message includes severity, short message, and sensor location.
    - Failures are logged.

### dashboard-api

- [ ] G1: Implement GET /alerts (triage view)
  - Service: dashboard-api
  - Dependencies: D1
  - Files: `services/dashboard_api/`
  - Acceptance:
    - Returns sorted list of alerts (NEW first, highest `priorityScore` first).
    - Shape matches `docs/API.md`.

- [ ] G2: Implement GET /alerts/{alertId} (detail view)
  - Service: dashboard-api
  - Dependencies: E1
  - Files: `services/dashboard_api/`
  - Acceptance:
    - Returns joined data for alert, insight, sensor, recent trend, and anomalies.
    - Shape matches `docs/API.md`.

- [ ] G3: Implement PATCH /alerts/{alertId} (status update)
  - Service: dashboard-api
  - Dependencies: G1
  - Files: `services/dashboard_api/`
  - Acceptance:
    - Allows transitions NEW→ACKNOWLEDGED→RESOLVED.
    - Validates transitions and updates Postgres.

- [ ] G4: Implement POST /demo/start proxy
  - Service: dashboard-api
  - Dependencies: A2
  - Files: `services/dashboard_api/`
  - Acceptance:
    - POST `/demo/start` triggers synthetic-generator demo endpoint (or writes a command for it).

### Web UI (React/TypeScript)

- [ ] H1: Implement triage view page
  - Service: web-ui
  - Dependencies: G1
  - Files: `web-ui/src/pages/Triage.tsx`
  - Acceptance:
    - Fetches `/alerts` from `dashboard-api`.
    - Renders table with severity, message, system, location, timestamp.

- [ ] H2: Implement alert detail page
  - Service: web-ui
  - Dependencies: G2
  - Files: `web-ui/src/pages/AlertDetail.tsx`
  - Acceptance:
    - Fetches `/alerts/{alertId}`.
    - Displays insight summary, recommended action, and a simple trend chart.

- [ ] H3: Implement Start Demo button
  - Service: web-ui
  - Dependencies: G4
  - Files: `web-ui/src/components/Header.tsx`
  - Acceptance:
    - Clicking "Start Demo" calls `/demo/start`.
    - Shows user feedback (e.g., toast “Demo started”).