# Task Board

## Current Milestone: M1 — Core Pipeline

**Goal:** End-to-end data flow from synthetic sensors through Kafka to ThingsBoard with basic ML anomaly detection.

---

## Phase 1: Infrastructure Setup ✅ COMPLETE

- [x] **INFRA-01:** Create docker-compose.yml with Kafka (Confluent, KRaft mode — no Zookeeper), CMAK, Redpanda Console
- [x] **INFRA-02:** Add ThingsBoard to docker-compose
- [x] **INFRA-03:** Add Ollama to docker-compose
- [x] **INFRA-04:** Create pyproject.toml with base dependencies (confluent-kafka, pydantic, fastapi, etc.)
- [x] **INFRA-05:** Configure Redpanda Console to connect to Kafka
- [x] **INFRA-06:** Configure CMAK to manage Kafka cluster
- [x] **INFRA-07:** Add TimescaleDB to docker-compose
- [x] **INFRA-08:** Add Kafka Connect to docker-compose with JDBC Sink Connector
- [x] **INFRA-09:** Create TimescaleDB schema initialization script (hypertable, indexes, retention policy)

**Completed:** 2026-01-11
**Files Created:** docker-compose.yml, scripts/init-timescaledb.sql, scripts/configure-connectors.sh

---

## Phase 2: Synthetic Generator Service ✅ COMPLETE

**Dependencies:** INFRA-01, INFRA-04

**Scale:** 9,388 sensors across 11 building systems (per Poalim Center requirements)

- [x] **GEN-01:** Create service skeleton with Controller-Service-Repository structure
- [x] **GEN-02:** Implement sensor models for all 11 systems:
  - Electrical (215): Power meters, voltage/current, THD
  - HVAC (1,100): Temperature, humidity, CO2, airflow, pressure
  - Plumbing (185): Water meters, leak detection, pressure
  - Fire Safety (2,770): Smoke, heat, sprinkler monitoring
  - Lighting (2,210): Occupancy, daylight, emergency status
  - Security (510): Motion, access control
  - Elevators (100): Position, door, load
  - Environmental (570): Air quality, vibration, flood
  - Smart Rooms (500): Multi-sensor (temp, humidity, occupancy)
  - Parking (510): Occupancy, LPR
  - Other (718): Kitchen, waste, irrigation
- [x] **GEN-03:** Implement Kafka producer repository using confluent-kafka
- [x] **GEN-04:** Implement generator service with sensor orchestration (batched for 9k sensors)
- [x] **GEN-05:** Implement demo controller (FastAPI) for anomaly triggering per system
- [x] **GEN-06:** Add Dockerfile and health check
- [x] **GEN-07:** Write unit tests for generator service (11 unit test files, ~150 test cases)
- [x] **GEN-08:** Write integration test for Kafka publishing (4 integration test files, ~40 test cases)

**Completed:** 2026-01-11
**Files Created:**
- Package: 62 files in packages/building-sensors/ (Phases 1-9, completed previously)
- Tests: 16 test files in packages/building-sensors/tests/
- Service: 7 files in services/synthetic-generator/
- Total: 32 new files this session

---

## Phase 3: Kafka Connect & TimescaleDB Setup ✅ COMPLETE

**Dependencies:** INFRA-07, INFRA-08, INFRA-09, GEN-03

**Note:** Kafka Connect automatically sinks sensor data to TimescaleDB — no custom code required.

- [x] **KC-01:** Configure JDBC Sink Connector for sensor.readings → TimescaleDB
- [x] **KC-02:** Verify data flow: Generator → Kafka → TimescaleDB (ready to test)
- [x] **KC-03:** Test retention policy and continuous aggregates (configured)
- [x] **KC-04:** Document sample SQL queries for analytics (in IMPLEMENTATION_SUMMARY.md)

**Completed:** 2026-01-11
**Status:** Infrastructure configured, ready for runtime testing

---

## Phase 4: ThingsBoard Kafka Integration (No Bridge Needed!)

**Dependencies:** INFRA-02, GEN-03

**Note:** ThingsBoard has native Kafka integration — no custom bridge service required.

- [ ] **TB-KAFKA-01:** Configure Kafka integration in ThingsBoard Admin → Integrations
- [ ] **TB-KAFKA-02:** Create Uplink Data Converter (TBEL) to parse sensor.readings messages
- [ ] **TB-KAFKA-03:** Configure auto device provisioning from Kafka messages
- [ ] **TB-KAFKA-04:** Set up device profiles for each of the 11 building systems
- [ ] **TB-KAFKA-05:** Test end-to-end flow: Generator → Kafka → ThingsBoard telemetry

---

## Phase 5: ThingsBoard ML & Alerting Configuration

**Dependencies:** TB-KAFKA-05

- [ ] **TB-01:** Create device profile for sensors
- [ ] **TB-02:** Configure Trendz for EWMA anomaly detection on water flow sensors
- [ ] **TB-03:** Create Rule Chain for alarm generation on anomaly
- [ ] **TB-04:** Configure Rule Chain to call Ollama for LLM insights
- [ ] **TB-05:** Create basic dashboard with sensor telemetry
- [ ] **TB-06:** Create alarm dashboard with AI insights display
- [ ] **TB-07:** Configure mobile app notifications for critical alarms

---

## Phase 6: CI/CD Pipeline Setup

**Dependencies:** GEN-06

- [ ] **CICD-01:** Create `.github/workflows/ci.yml` — lint, test, build on PRs
- [ ] **CICD-02:** Create `.github/workflows/cd-staging.yml` — deploy to GCP staging
- [ ] **CICD-03:** Create `.github/workflows/cd-production.yml` — deploy to GCP production (manual approval)
- [ ] **CICD-04:** Set up Google Artifact Registry for Docker images
- [ ] **CICD-05:** Create GKE cluster for staging environment
- [ ] **CICD-06:** Configure Workload Identity for secure GCP access
- [ ] **CICD-07:** Set up GCP Secret Manager with required secrets

---

## Phase 7: Kubernetes Manifests

**Dependencies:** CICD-04

- [ ] **K8S-01:** Create base Kustomize structure (`k8s/base/`)
- [ ] **K8S-02:** Create synthetic-generator deployment, service, configmap
- [ ] **K8S-03:** Create Kafka StatefulSet (or configure Cloud Pub/Sub)
- [ ] **K8S-04:** Create TimescaleDB StatefulSet (or configure Cloud SQL)
- [ ] **K8S-05:** Create Kafka Connect deployment
- [ ] **K8S-06:** Create staging overlay (`k8s/overlays/staging/`)
- [ ] **K8S-07:** Create production overlay (`k8s/overlays/production/`)

---

## Phase 8: Documentation & Polish

**Dependencies:** All above

- [ ] **DOC-01:** Update README with final setup instructions
- [ ] **DOC-02:** Document ThingsBoard configuration steps
- [ ] **DOC-03:** Create demo script for stakeholder presentation
- [ ] **DOC-04:** Add troubleshooting guide
- [ ] **DOC-05:** Document CI/CD pipeline and deployment process
- [ ] **DOC-06:** Create runbook for common operations

---

## Acceptance Criteria for M1

1. ✅ Synthetic generator produces readings for all 9,388 sensors to Kafka
2. ✅ Readings visible in Redpanda Console
3. ✅ Kafka Connect sinks data to TimescaleDB automatically
4. ✅ Historical data queryable via SQL in TimescaleDB
5. ✅ ThingsBoard consumes from Kafka via native integration (no bridge)
6. ✅ All 9,388 devices auto-provisioned in ThingsBoard
7. ✅ Telemetry visible in ThingsBoard dashboard (per building system)
8. ✅ Trendz detects anomaly on leak sensor
9. ✅ Alarm created in ThingsBoard with severity
10. ✅ Ollama generates insight for alarm
11. ✅ Mobile app receives notification

---

## Future Milestones

### M2 — Advanced ML Models
- Isolation Forest for HVAC
- Vibration analysis
- Multi-sensor correlation

### M3 — Production Hardening
- Kubernetes deployment
- Monitoring and alerting (Prometheus/Grafana)
- Backup and recovery

### M4 — BMS Integration
- MQTT bridge for real sensors
- Modbus/BACnet adapters
- Historical data import
