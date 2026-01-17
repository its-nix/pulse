# PdM PoC — Architecture

## 1. System Overview

This PoC demonstrates an **AI/ML platform layer** for Building Management Systems (BMS), designed to provide predictive maintenance capabilities for smart buildings at scale.

**Business Context:**
- **Target Deployment:** Poalim Center, Tel Aviv (42 floors, ~65,000 m²)
- **Scale:** 9,388 sensors across 11 building systems
- **Purpose:** Fill BMS gap with ML-driven anomaly detection, failure prediction, and AI insights

**Architecture Style:** Event-driven with ThingsBoard as the analytics and presentation layer

**Core Components:**
- **1 Backend Service:** Synthetic data generation (produces to Kafka)
- **Kafka Event Bus:** Confluent Kafka with CMAK and Redpanda Console
- **Kafka Connect:** JDBC Sink Connector for automatic data persistence (no custom code)
- **TimescaleDB:** Time-series database for historical sensor data and custom analytics
- **ThingsBoard:** Complete IoT platform with **native Kafka integration** — handles ingestion, ML, alerts, dashboards, and LLM insights
- **ThingsBoard Trendz:** Built-in ML and anomaly detection
- **Ollama:** Local LLM for AI-powered insights (integrated via ThingsBoard)

---

## 2. Service Architecture

### 2.1 synthetic-generator

**Purpose:** Simulates realistic building sensor data for testing at Poalim Center scale

**Scale:** 9,388 sensors across 11 building systems (as per requirements):

| System | Sensors | Key Types |
|--------|---------|-----------|
| Electrical | 215 | Power meters, voltage/current, THD |
| HVAC | 1,100 | Temperature, humidity, CO2, airflow, pressure |
| Plumbing | 185 | Water meters, leak detection, pressure |
| Fire Safety | 2,770 | Smoke, heat, sprinkler monitoring |
| Lighting | 2,210 | Occupancy, daylight, emergency status |
| Security | 510 | Motion, access control |
| Elevators | 100 | Position, door, load |
| Environmental | 570 | Air quality, vibration, flood |
| Smart Rooms | 500 | Multi-sensor (temp, humidity, occupancy) |
| Parking | 510 | Occupancy, LPR |
| Other | 718 | Kitchen, waste, irrigation |

**Responsibilities:**
- Generates sensor readings for all 9,388 sensors
- Supports demo mode with scripted anomaly scenarios per system
- Publishes directly to Kafka topic: `sensor.readings`

**Production Replacement:** Kafka Connect MQTT Source Connector (see D013 in DECISIONS.md)

**Layered Structure:**
```
synthetic_generator/
├── controllers/
│   └── demo_controller.py      # FastAPI endpoints for demo control
├── services/
│   └── generator_service.py    # Orchestrates sensor generation
├── repositories/
│   └── kafka_repository.py     # Produces to Kafka (confluent-kafka)
├── models/
│   ├── entities.py             # Sensor domain models (all 11 systems)
│   └── schemas.py              # API request/response schemas
├── config/
│   └── settings.py             # Pydantic settings
├── main.py
└── Dockerfile
```

---

### 2.2 ThingsBoard Platform (with Native Kafka Integration)

**Purpose:** Complete IoT platform handling ALL downstream processing

**Why No Bridge Service is Needed:**
ThingsBoard has **native Kafka integration** via its Rule Engine. The platform can:
- Consume directly from Kafka topics using the Kafka integration node
- Auto-provision devices based on incoming messages
- Transform message payloads using TBEL (ThingsBoard Expression Language)
- No custom Python bridge code required

**Kafka Integration Setup:**
1. Configure Kafka integration in ThingsBoard Admin → Integrations
2. Create "Uplink Data Converter" to parse sensor.readings messages
3. Rule Chain handles device provisioning and telemetry storage

**Built-in Capabilities (No Custom Code Required):**

#### Trendz Analytics (ML & Anomaly Detection)
- **Anomaly Detection:** Built-in EWMA, Isolation Forest, and custom ML models
- **Trend Analysis:** Automatic pattern recognition
- **Predictive Models:** RUL estimation, failure prediction
- **Visualization:** Charts, heatmaps, forecasts

#### Rule Engine (Alerting)
- **Alert Generation:** Threshold-based and ML-based triggers
- **Severity Mapping:** Automatic priority classification
- **Notifications:** Push, email, SMS, webhook
- **Alarm Lifecycle:** NEW → ACKNOWLEDGED → RESOLVED

#### Dashboards (Visualization)
- **Real-time Telemetry:** Time-series charts, gauges, maps
- **Alarm Management:** Triage views, filtering, bulk actions
- **Custom Widgets:** AI insight display, system overviews
- **Mobile App:** Native iOS/Android with push notifications

#### Ollama Integration (LLM Insights)
- **Rule Chain Integration:** Automatic insight generation on alarm creation
- **Local Processing:** No external API calls, data stays private
- **Structured Prompts:** Context-aware analysis with sensor history
- **Device Attributes:** Insights stored and displayed per device

**Configuration:**
- URL: http://localhost:9090
- Credentials: tenant@thingsboard.org / tenant
- Ollama endpoint configured in Rule Chain

---

## 3. Data Flow

```
┌───────────────────────────────────────────────────────┐
│                    Data Ingestion                      │
│  PoC:  Synthetic Generator (Python)                   │
│  Prod: BMS Sensors → MQTT Broker → Kafka Connect      │
│        (MQTT Source Connector)                        │
└──────────────────────┬────────────────────────────────┘
                       │
                       │ sensor.readings (Kafka - Confluent KRaft)
                       ▼
┌───────────────────────────────────────────────────────┐
│                     Kafka                              │
│  (Confluent Kafka - KRaft mode, no Zookeeper)         │
│  Monitored via CMAK + Redpanda Console                │
└───────────┬───────────────────────────┬───────────────┘
            │                           │
            │ Native Kafka Integration  │ Kafka Connect (JDBC Sink)
            ▼                           ▼
┌─────────────────────────┐   ┌─────────────────────────┐
│      ThingsBoard        │   │      TimescaleDB        │
│  (Real-time Operations) │   │  (Historical Archive)   │
│  - ML & Anomaly Det.    │   │  - Long-term retention  │
│  - Alerting             │   │  - Custom SQL queries   │
│  - Dashboards           │   │  - Data export/reports  │
│  - LLM Insights         │   │  - Analytics workloads  │
└─────────────────────────┘   └─────────────────────────┘

┌───────────────────────────────────────────────────────┐
│                    ThingsBoard                         │
│  ┌─────────────────────────────────────────────────┐  │
│  │         Kafka Integration (Built-in)             │  │
│  │  - Uplink Data Converter (TBEL)                 │  │
│  │  - Auto device provisioning                     │  │
│  │  - Message transformation                       │  │
│  └──────────────────┬──────────────────────────────┘  │
│                     │                                  │
│  ┌──────────────────▼──────────────────────────────┐  │
│  │              Device Telemetry                    │  │
│  │         (time-series data storage)              │  │
│  │         9,388 devices across 11 systems         │  │
│  └──────────────────┬──────────────────────────────┘  │
│                     │                                  │
│  ┌──────────────────▼──────────────────────────────┐  │
│  │            Trendz Analytics                      │  │
│  │  - EWMA drift detection                         │  │
│  │  - Isolation Forest                             │  │
│  │  - Vibration analysis                           │  │
│  │  - RUL estimation                               │  │
│  │  - Custom ML models                             │  │
│  └──────────────────┬──────────────────────────────┘  │
│                     │ anomaly detected                │
│  ┌──────────────────▼──────────────────────────────┐  │
│  │              Rule Engine                         │  │
│  │  - Severity mapping                             │  │
│  │  - Alarm creation                               │  │
│  │  - Notification routing                         │  │
│  │  - LLM insight trigger                          │  │
│  └──────────────────┬──────────────────────────────┘  │
│                     │                                  │
│  ┌──────────────────▼──────────────────────────────┐  │
│  │           Ollama Integration                     │  │
│  │  - Contextual insight generation                │  │
│  │  - Cause analysis                               │  │
│  │  - Recommended actions                          │  │
│  └──────────────────┬──────────────────────────────┘  │
│                     │                                  │
│  ┌──────────────────▼──────────────────────────────┐  │
│  │         Dashboards & Mobile App                  │  │
│  │  - Real-time monitoring (9,388 sensors)         │  │
│  │  - Alarm triage                                 │  │
│  │  - AI insight display                           │  │
│  │  - Push notifications                           │  │
│  └─────────────────────────────────────────────────┘  │
└───────────────────────────────────────────────────────┘
```

---

## 4. Kafka Configuration

### Kafka Stack
- **Broker:** Confluent Kafka (KRaft mode — no Zookeeper required)
- **Management:** CMAK (Cluster Manager for Apache Kafka)
- **UI:** Redpanda Console (for development/debugging)

**Note:** Using KRaft mode eliminates the need for Zookeeper, simplifying the infrastructure.

### Topics

| Topic | Producer | Consumers | Purpose |
|-------|----------|-----------|---------|
| `sensor.readings` | synthetic-generator | ThingsBoard (native), Kafka Connect | Raw sensor telemetry |

**Note:** All downstream event processing (anomalies, alerts, insights) happens within ThingsBoard. Kafka Connect sinks data to TimescaleDB for historical storage.

### Consumer Groups

| Service | Group ID | Purpose |
|---------|----------|---------|
| ThingsBoard | `thingsboard-integration` | Real-time processing |
| Kafka Connect | `connect-timescaledb-sink` | Historical data persistence |

---

## 5. TimescaleDB Data Model

### Schema

```sql
-- Enable TimescaleDB extension
CREATE EXTENSION IF NOT EXISTS timescaledb;

-- Sensor readings hypertable
CREATE TABLE sensor_readings (
    time        TIMESTAMPTZ NOT NULL,
    sensor_id   TEXT NOT NULL,
    value       DOUBLE PRECISION NOT NULL,
    system      TEXT NOT NULL,
    floor       INTEGER,
    location    TEXT,
    unit        TEXT,
    metadata    JSONB
);

-- Convert to hypertable (auto-partitioned by time)
SELECT create_hypertable('sensor_readings', 'time');

-- Indexes for common queries
CREATE INDEX idx_sensor_readings_sensor_id ON sensor_readings (sensor_id, time DESC);
CREATE INDEX idx_sensor_readings_system ON sensor_readings (system, time DESC);
```

### Retention Policy

```sql
-- Keep raw data for 90 days, then auto-drop
SELECT add_retention_policy('sensor_readings', INTERVAL '90 days');

-- Optional: Continuous aggregates for long-term trends
CREATE MATERIALIZED VIEW sensor_hourly_avg
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 hour', time) AS bucket,
    sensor_id,
    system,
    AVG(value) as avg_value,
    MIN(value) as min_value,
    MAX(value) as max_value,
    COUNT(*) as reading_count
FROM sensor_readings
GROUP BY bucket, sensor_id, system;
```

### Kafka Connect Sink Configuration

```json
{
  "name": "timescaledb-sink",
  "config": {
    "connector.class": "io.confluent.connect.jdbc.JdbcSinkConnector",
    "connection.url": "jdbc:postgresql://timescaledb:5432/pdm",
    "connection.user": "${PDM_TIMESCALE_USER}",
    "connection.password": "${PDM_TIMESCALE_PASSWORD}",
    "topics": "sensor.readings",
    "table.name.format": "sensor_readings",
    "insert.mode": "insert",
    "pk.mode": "none",
    "auto.create": "false",
    "transforms": "TimestampConverter",
    "transforms.TimestampConverter.type": "org.apache.kafka.connect.transforms.TimestampConverter$Value",
    "transforms.TimestampConverter.field": "timestamp",
    "transforms.TimestampConverter.target.type": "Timestamp"
  }
}
```

---

## 6. ThingsBoard Data Model

### Devices
- One device per sensor
- Device name = sensor_id
- Device type = sensor system (hvac, plumbing, electrical, etc.)

### Server Attributes (per device)
```json
{
  "floor": 3,
  "location": "Pump Room B",
  "system": "plumbing",
  "unit": "m³/h"
}
```

### AI-Generated Attributes (per device, updated by Rule Chain)
```json
{
  "ai_summary": "Gradual flow increase detected...",
  "ai_likely_cause": "Possible pipe degradation...",
  "ai_recommended_action": "Schedule inspection...",
  "ai_severity_rationale": "Trend indicates...",
  "ai_confidence_explanation": "Based on 24hr pattern...",
  "ai_generated_at": "2025-12-01T10:00:00Z"
}
```

### Telemetry
- Key: `value` (sensor reading)
- Stored as time-series with configurable retention

### Alarms
- Generated by Rule Engine or Trendz
- Severity: CRITICAL, MAJOR, MINOR, WARNING
- Status: ACTIVE_UNACK → ACTIVE_ACK → CLEARED_ACK

---

## 7. Architectural Principles

### 7.1 ThingsBoard-Centric Design
- **Minimize Custom Code:** Leverage ThingsBoard's built-in capabilities
- **No Duplicate Logic:** ML, alerting, dashboards all in ThingsBoard
- **Single Source of Truth:** ThingsBoard owns all device state and history

### 7.2 Layered Architecture (Python Services)
- **Controller-Service-Repository Pattern:** Strictly enforced
- **Separation of Concerns:** Each layer has single responsibility
- **Dependency Injection:** Services depend on abstractions

### 7.3 Event-Driven Communication
- **Kafka as Message Bus:** Decouples data generation from consumption
- **Confluent Kafka:** Production-grade client library
- **Exactly-Once Semantics:** Where required

### 7.4 Stateless Services
- **All State in ThingsBoard:** Device data, alarms, attributes
- **No Local State:** Services can be restarted/scaled freely
- **Kafka Consumer Groups:** Handle partitioning and failover

---

## 8. Infrastructure

### Docker Compose Services

| Service | Port | Purpose |
|---------|------|---------|
| kafka | 9092 | Confluent Kafka broker (KRaft mode) |
| kafka-connect | 8083 | Kafka Connect with JDBC Sink Connector |
| kafka-ui (Redpanda Console) | 8080 | Kafka debugging UI |
| cmak | 9000 | Kafka cluster management |
| timescaledb | 5432 | Time-series database for historical data |
| thingsboard | 9090 | IoT platform (with native Kafka integration) |
| ollama | 11434 | Local LLM |
| synthetic-generator | 8000 | Data simulation (9,388 sensors) |

**Notes:**
- No bridge service needed — ThingsBoard consumes directly from Kafka via its native integration
- Kafka Connect automatically sinks data to TimescaleDB (no custom code)

---

## 9. Future Enhancements

### Production Deployment
- Replace synthetic-generator with Kafka Connect MQTT Source Connector
- Add MQTT broker (e.g., Mosquitto, HiveMQ) for BMS sensor ingestion
- Add ThingsBoard PE features (white-labeling, groups, scheduler)
- Kubernetes deployment with Helm charts
- Monitoring with Prometheus/Grafana

### Advanced ML (via Trendz)
- Multi-sensor correlation models
- Seasonal pattern detection
- Digital twin integration

---

## 10. References

- **PRD:** [docs/PRD.md](PRD.md) - Product requirements
- **Decisions:** [docs/DECISIONS.md](DECISIONS.md) - Architecture decision log
- **Guidelines:** [docs/ENGINEERING_GUIDELINES.md](ENGINEERING_GUIDELINES.md) - Code standards
- **ThingsBoard Docs:** https://thingsboard.io/docs/
- **Trendz Docs:** https://thingsboard.io/docs/trendz/
- **Confluent Kafka Python:** https://docs.confluent.io/kafka-clients/python/current/overview.html
