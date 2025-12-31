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

- [x] A3: Improve sensor data realism for demo fidelity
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

- [x] B2: Publish sensor.normalized events
  - Service: ingestion-service
  - Dependencies: B1
  - Files: `services/ingestion/`
  - Acceptance:
    - For each valid input, a normalized message is published to Kafka topic `sensor.normalized`.
    - Note: Ingestion is "dumb" — no DB enrichment. Payload contains ID, value, timestamp.

### anomaly-service

- [x] C1: Implement EWMA drift detector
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

- [x] C2: Consume sensor.normalized and emit anomalies.detected
  - Service: anomaly-service
  - Dependencies: C1
  - Files: `services/anomaly/`
  - Acceptance:
    - On detected drift for `LEAK_SENSOR_01`, an `anomalies.detected` event is published to Kafka.
    - Anomaly is stored in TimescaleDB `anomalies`.

- [x] C3: Dockerize anomaly-service
  - Service: anomaly-service
  - Dependencies: C2
  - Files: `Dockerfile`, `docker-compose.yml`
  - Acceptance:
    - Service runs in Docker.
    - Connects to Kafka and DB within the container network.

- [x] C4: Implement State Persistence for EWMA
  - Service: anomaly-service
  - Dependencies: C1
  - Files: `services/anomaly/`
  - Acceptance:
    - EWMA state is persisted (Redis or DB) so it survives service restarts.

### alert-service

- [x] D1: Consume anomalies.detected and create alerts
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

- [x] D2: Publish alerts.created events
  - Service: alert-service
  - Dependencies: D1
  - Files: `services/alert/`
  - Acceptance:
    - For each new alert, `alerts.created` is published to Kafka with matching fields.

### infrastructure

- [x] I1: Dockerize all M1 services
  - Service: infrastructure
  - Dependencies: D2
  - Files: `Dockerfile`s, `docker-compose.yml`
  - Acceptance:
    - `synthetic-generator`, `ingestion-service`, `alert-service` have Dockerfiles.
    - `docker-compose.yml` includes all services.
    - Full pipeline runs via `docker-compose up`.
    - Tests added to verify Docker configuration.

### ai-insight-service

- [x] E1: Consume alerts.created and generate template-based insights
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

### thingsboard-bridge

- [x] T1: Implement thingsboard-bridge service core
  - Service: thingsboard-bridge
  - Dependencies: B2
  - Files: `services/thingsboard_bridge/`
  - Acceptance:
    - Consumes `sensor.normalized` from Kafka.
    - Forwards telemetry to ThingsBoard via REST API.
    - Each sensor is registered as a ThingsBoard device.
    - Telemetry payload includes timestamp and value.

- [x] T2: Implement alarm creation from alerts
  - Service: thingsboard-bridge
  - Dependencies: D2, E1
  - Files: `services/thingsboard_bridge/`
  - Acceptance:
    - Consumes `alerts.created` from Kafka.
    - Creates ThingsBoard alarms via REST API.
    - Maps `priorityScore` to severity (0.8+ CRITICAL, 0.6–0.8 MAJOR, 0.4–0.6 MINOR, <0.4 WARNING).
    - Maps alert status to alarm status (NEW→ACTIVE_UNACK, ACKNOWLEDGED→ACTIVE_ACK, RESOLVED→CLEARED_ACK).
    - Alarm type derived from `detectionMethod` (e.g., `LEAK_DETECTED`).

- [x] T3: Sync AI insight attributes
  - Service: thingsboard-bridge
  - Dependencies: E1, T1
  - Files: `services/thingsboard_bridge/`
  - Acceptance:
    - Writes AI insight fields (summary, likelyCause, recommendedAction, confidence, severityRationale) as device attributes.
    - Uses ThingsBoard server-side attributes API.

- [x] T4: Dockerize thingsboard-bridge
  - Service: thingsboard-bridge
  - Dependencies: T3
  - Files: `services/thingsboard_bridge/Dockerfile`, `docker-compose.yml`
  - Acceptance:
    - Service runs in Docker alongside existing stack.
    - Connects to Kafka, Postgres, and ThingsBoard within compose network.

- [x] T5: Sync alert status updates to ThingsBoard
  - Service: thingsboard-bridge
  - Dependencies: D2, T2
  - Files: `services/thingsboard_bridge/`
  - Acceptance:
    - Service consumes `alerts.updated` events.
    - Status transitions map NEW→ACTIVE_UNACK, ACKNOWLEDGED→ACTIVE_ACK, RESOLVED→CLEARED_ACK.
    - Existing ThingsBoard alarms are updated instead of recreated.

### ThingsBoard setup

- [x] TB1: Add ThingsBoard to docker-compose
  - Service: infrastructure
  - Dependencies: none
  - Files: `docker-compose.yml`
  - Acceptance:
    - ThingsBoard CE container added with Postgres backend.
    - Accessible at http://localhost:9090.
    - Credentials documented in README or `.env`.

- [x] TB2: Configure device profiles
  - Service: infrastructure
  - Dependencies: TB1
  - Files: `scripts/setup_thingsboard.py`
  - Acceptance:
    - Device profiles per system (plumbing, hvac, electrical).
    - Attributes schema includes floor, location, system.
    - Alarm types defined (LEAK_DETECTED, EWMA_DRIFT, etc.).

- [x] TB3: Build alarm triage dashboard
  - Service: infrastructure
  - Dependencies: TB2, T2
  - Files: `scripts/setup_thingsboard.py`
  - Acceptance:
    - Dashboard lists alarms with filters for severity, system, status.
    - Operators can acknowledge/clear alarms from the table view.
    - *Note: Created basic dashboard shell. Widgets to be configured in UI.*

- [x] TB4: Build alert detail dashboard
  - Service: infrastructure
  - Dependencies: TB3, T3
  - Files: `scripts/setup_thingsboard.py`
  - Acceptance:
    - Detail view shows alarm metadata, AI insight attributes, sensor trend chart, and anomalies overlay.
    - Linked from triage dashboard rows.
    - *Note: Created basic dashboard shell. Widgets to be configured in UI.*

- [x] TB5: Configure demo mode trigger
  - Service: infrastructure
  - Dependencies: A2, TB1
  - Files: `scripts/setup_thingsboard.py`
  - Acceptance:
    - Button or widget triggers synthetic-generator `/demo/start` endpoint.
    - Provides operator feedback (success/failure) within ThingsBoard UI.
    - *Note: Configured "PDM Root Rule Chain" to intercept `startDemo` RPC and call generator API.*

- [x] TB6: Configure Notification Rule Chains
  - Service: infrastructure
  - Dependencies: TB1
  - Files: `scripts/setup_thingsboard.py`
  - Acceptance:
    - Rule Chain configured to send notifications for CRITICAL alarms.
    - Notifications sent to ThingsBoard Mobile App (replacing Telegram/Email).
    - Operators can scan QR code to login (standard TB feature).

- [ ] TB7: Build General Monitoring Dashboard
  - Service: infrastructure
  - Dependencies: TB2
  - Acceptance:
    - Dashboard created in ThingsBoard.
    - Contains real-time line charts for key sensors (Leak, HVAC, Electrical).
    - Allows filtering by System (Plumbing, HVAC, etc.).
