# PdM PoC — Architecture

## 1. System Overview

This PoC demonstrates an **AI/ML platform layer** for Building Management Systems (BMS), designed to provide predictive maintenance capabilities for smart buildings at scale.

**Business Context:**
- **Target Deployment:** Poalim Center, Tel Aviv (42 floors, ~65,000 m²)
- **Scale:** 9,388 sensors across 11 building systems
- **Purpose:** Fill BMS gap with ML-driven anomaly detection, failure prediction, and AI insights

**Architecture Style:** Event-driven microservices with Kafka message bus

**Core Components:**
- **5 Backend Microservices:** Data processing and ML pipeline
- **Kafka Event Bus:** Scalable message backbone for ML algorithms
- **Postgres + TimescaleDB:** Unified database for metadata and time-series data
- **ThingsBoard + Ollama:** IoT platform with native AI-powered insights (local LLM)

---

## 2. Service Architecture

### 2.1 synthetic-generator (PoC Only)

**Purpose:** Simulates realistic building sensor data for testing

**Responsibilities:**
- Generates sensor readings for 26+ sensor types across 11 building systems
- Supports demo mode with scripted anomaly scenarios
- Publishes to Kafka topic: `sensor.readings`

**Production Replacement:** MQTT/Modbus/BACnet bridge services from real BMS

---

### 2.2 ingestion-service

**Purpose:** Data validation and persistence layer

**Responsibilities:**
- Consumes raw sensor data from `sensor.readings`
- Validates message structure using Pydantic schemas
- Persists to TimescaleDB `raw_readings` table (5-year retention)
- ~~Publishes to `sensor.normalized`~~ (DEPRECATED - will be removed in cleanup)

**Design Note:** Currently publishes normalized topic, but this will be eliminated as it's redundant. Anomaly service will consume directly from `sensor.readings`.

---

### 2.3 anomaly-service

**Purpose:** ML algorithm execution engine

**Responsibilities:**
- Consumes sensor data from `sensor.normalized` (soon: `sensor.readings`)
- Applies custom ML algorithms:
  - **M1:** EWMA drift detection for slow leaks
  - **M2-M5:** Isolation Forest, vibration analysis, THD monitoring, RUL estimation
- Maintains stateful detection state in `detector_states` table
- Writes anomalies to TimescaleDB `anomalies` table
- Publishes anomaly events to `anomalies.detected`

**Extensibility:** New ML models can be added as pluggable detectors

---

### 2.4 alert-service

**Purpose:** Convert anomalies to prioritized, actionable alerts

**Responsibilities:**
- Consumes `anomalies.detected`
- Calculates priority score (0-1) from detection confidence
- Maps to severity levels (CRITICAL, HIGH, MEDIUM, LOW)
- Generates human-readable alert messages
- Persists alerts to Postgres `alerts` table
- Publishes to `alerts.created` and `alerts.updated`

**Design Principle:** Fast path - no blocking on slow operations (LLM inference)

---

### 2.5 thingsboard-bridge

**Purpose:** Integration layer between ML platform and operator dashboards

**Responsibilities:**
- **3 Parallel Kafka Consumers:**
  1. Telemetry: `sensor.readings` → ThingsBoard time-series telemetry
  2. Alarms: `alerts.created` → ThingsBoard alarms with severity mapping
  3. Status Sync: `alerts.updated` → ThingsBoard alarm status updates

- **Device Management:**
  - Creates ThingsBoard devices for each sensor
  - Caches device tokens for performance
  - Updates device attributes with metadata

- **Severity Mapping:**
  - priority_score 0.8-1.0 → CRITICAL
  - priority_score 0.6-0.8 → MAJOR
  - priority_score 0.4-0.6 → MINOR
  - priority_score 0.0-0.4 → WARNING

- **Status Mapping:**
  - NEW → ACTIVE_UNACK
  - ACKNOWLEDGED → ACTIVE_ACK
  - RESOLVED → CLEARED_ACK

---

### 2.6 ThingsBoard IoT Platform + AI

**Purpose:** Operator dashboards, alarm management, and AI-powered insights

**Capabilities:**
- Real-time telemetry visualization (time-series charts)
- Alarm triage dashboard (filtering, status updates, assignment)
- Alert detail views (AI insights, sensor trends, metadata)
- **Native AI Rule Chains:** LLM-powered insight generation via Ollama
- Mobile app notifications for critical alarms
- Rule engine for automated responses

**AI Integration:**
- **Ollama LLM:** Local AI model (llama3.2:3b) running alongside ThingsBoard
- **AI Rule Chain:** Automatically triggers on alarm creation
  1. Fetches recent telemetry (last 20 readings)
  2. Gets device metadata (floor, location, system)
  3. Sends context to Ollama with structured prompt
  4. Saves AI-generated insights as device attributes
- **No External APIs:** All processing local, zero API costs, data stays private

**Data Model:**
- **Devices:** One per sensor (sensor_id as device name)
- **Server Attributes:**
  - Static: floor, location, system
  - AI-generated: ai_summary, ai_likely_cause, ai_recommended_action, ai_severity_rationale, ai_confidence_explanation
- **Telemetry:** Sensor value time-series
- **Alarms:** Mapped from alerts with severity and status

**Access:**
- URL: http://localhost:9090
- Credentials: tenant@thingsboard.org / tenant

---

## 3. Data Flow

```
┌──────────────────────┐
│ Synthetic Generator  │ (PoC) / BMS Sensors (Production)
└──────────┬───────────┘
           │ sensor.readings (Kafka)
           ↓
┌──────────────────────┐
│ Ingestion Service    │ → TimescaleDB (raw_readings)
└──────────┬───────────┘
           │ sensor.normalized (Kafka) [TO BE REMOVED]
           ↓
┌──────────────────────┐
│ Anomaly Service      │ → TimescaleDB (anomalies, detector_states)
│  (ML Algorithms)     │
└──────────┬───────────┘
           │ anomalies.detected (Kafka)
           ↓
┌──────────────────────┐
│ Alert Service        │ → Postgres (alerts)
└──────────┬───────────┘
           │ alerts.created (Kafka)
           ├────────────────────────────┐
           ↓                            ↓
┌──────────────────────┐    ┌──────────────────────┐
│ AI Insight Service   │    │ ThingsBoard Bridge   │
│  (LLM Integration)   │    │                      │
└──────────┬───────────┘    └──────────┬───────────┘
           │ insights.generated         │
           └────────────────────────────┤
                                        ↓
                            ┌──────────────────────┐
                            │  ThingsBoard UI      │
                            │  - Dashboards        │
                            │  - Alarms            │
                            │  - Mobile App        │
                            └──────────────────────┘
```

---

## 4. Datastores

### 4.1 TimescaleDB (Time-Series Data)

**Tables:**
- `raw_readings` (hypertable) - Sensor telemetry with 5-year retention
  - timestamp, sensor_id, system, value, unit, metadata
- `anomalies` (hypertable) - Detected anomalies
  - timestamp, sensor_id, detection_method, confidence, metric, details
- `detector_states` - Stateful ML algorithm state
  - sensor_id, detection_method, state (JSON), updated_at

**Configuration:** Postgres 16 with TimescaleDB extension (will be consolidated in cleanup)

---

### 4.2 Postgres (Metadata & Alerts)

**Tables:**
- `sensors` - Sensor metadata
  - sensor_id (PK), system, floor, location, unit, metadata
- `alerts` - Alert lifecycle management
  - alert_id (PK), sensor_id, severity, priority_score, message, recommended_action, status, timestamp, last_updated
- `alert_insights` - AI-generated insights
  - alert_id (FK), summary, likely_cause, recommended_action, severity_rationale, confidence_explanation, generated_at
- ~~`users`~~ - UNUSED (will be removed in cleanup)
- ~~`config`~~ - UNUSED (will be removed in cleanup)

---

## 5. Kafka Topics

**Current Topics (6):**
1. `sensor.readings` - Raw sensor data from generator
2. `sensor.normalized` - Validated, normalized readings [DEPRECATED - TO BE REMOVED]
3. `anomalies.detected` - ML algorithm outputs
4. `alerts.created` - New alerts from alert service
5. `alerts.updated` - Alert status changes
6. `insights.generated` - AI insights from insight service

**Target Topics (4):** After cleanup, eliminate `sensor.normalized` (redundant)

**Event Schemas:** See [docs/EVENTS.md](EVENTS.md) for Pydantic model definitions

---

## 6. Architectural Principles

### 6.1 Event-Driven Architecture
- **Kafka as ML Bus:** Enables multiple ML algorithms to process same data stream in parallel
- **Horizontal Scalability:** Consumer groups allow independent scaling of each service
- **Replay Capability:** Historical data replay for ML model training and A/B testing

### 6.2 Separation of Concerns
- **ThingsBoard = Visualization Only:** No business logic, pure presentation layer
- **thingsboard-bridge = Integration Layer:** One-way data push to ThingsBoard
- **ML Platform = Backend Services:** All anomaly detection, alerting, and AI logic

### 6.3 Single Responsibility
- Each service has one clear purpose
- No direct database access across service boundaries
- Communication via Kafka topics or HTTP APIs only

### 6.4 Stateless Services
- All persistent state in databases (Postgres, TimescaleDB) or Kafka
- Services can be restarted without losing state
- Enables horizontal scaling and failover

### 6.5 Production-Ready Design
- **Scalability:** Architecture supports 9,388 sensors (Poalim Center scale)
- **Extensibility:** New ML models plug into anomaly service
- **Data Retention:** 5-year time-series storage per BMS requirements
- **LLM Integration:** AI insight service ready for language model integration

---

## 7. Future Enhancements

### M2-M5 Milestones
- **Isolation Forest** for HVAC failure detection
- **THD Monitoring** for electrical anomalies
- **Vibration Analysis** for rotating equipment
- **RUL Estimation** (Remaining Useful Life models)
- **Multi-Alert Correlation** across systems

### Production Deployment
- Replace synthetic-generator with BMS bridge services (MQTT, Modbus, BACnet)
- Add authentication and authorization (OAuth2, RBAC)
- Deploy to cloud infrastructure (Kubernetes)
- Implement monitoring and observability (Prometheus, Grafana)
- Add backup and disaster recovery

---

## 8. References

- **PRD:** [docs/PRD.md](PRD.md) - Product requirements and business context
- **Events:** [docs/EVENTS.md](EVENTS.md) - Kafka message schemas
- **Decisions:** [docs/DECISIONS.md](DECISIONS.md) - Architecture decision log
- **Guidelines:** [docs/ENGINEERING_GUIDELINES.md](ENGINEERING_GUIDELINES.md) - Code standards
- **Service Docs:** Individual service specifications in `services/<service-name>.md`
