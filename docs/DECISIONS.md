# Decision Log

This file tracks important technical decisions for the PdM PoC v2.

---

## D001 — ThingsBoard-Centric Architecture (No Bridge Needed)

- **Date:** 2025-01-05
- **Status:** ACCEPTED
- **Decision:**
  - Use ThingsBoard as the central platform for ALL downstream processing
  - **Use ThingsBoard's native Kafka integration** — no custom bridge service needed
  - ML/anomaly detection via ThingsBoard Trendz (not custom Python services)
  - Alerting via ThingsBoard Rule Engine (not custom alert service)
  - Dashboards via ThingsBoard Dashboards (not custom React UI)
  - LLM insights via ThingsBoard + Ollama integration (not separate ai-insight service)
- **Rationale:**
  - **Minimal custom code:** Only 1 Python service (synthetic generator) instead of 5+
  - **Native Kafka support:** ThingsBoard can consume directly from Kafka via Integrations
  - **Battle-tested:** ThingsBoard is a mature IoT platform
  - **Integrated ML:** Trendz provides built-in EWMA, Isolation Forest, custom models
  - **Faster development:** No need to build custom bridges, anomaly detection, alerting, or dashboards
  - **Production-ready:** Includes device management, user auth, notifications out of the box
- **Why no bridge:**
  - ThingsBoard Integrations → Kafka integration node handles consumption
  - Uplink Data Converter (TBEL) transforms messages to device telemetry
  - Auto device provisioning built into ThingsBoard
  - No custom code = no custom bugs
- **Trade-offs:**
  - Less flexibility for custom ML algorithms (mitigated by Trendz custom model support)
  - Vendor lock-in to ThingsBoard (mitigated by using open-source CE version)

---

## D002 — Confluent Kafka with KRaft Mode

- **Date:** 2025-01-05
- **Status:** ACCEPTED
- **Decision:**
  - Use `confluent-kafka` Python library for all Kafka interactions
  - Use Kafka in **KRaft mode** (no Zookeeper required)
  - Use CMAK for cluster management
  - Use Redpanda Console for development/debugging UI
- **Rationale:**
  - **KRaft mode:** Eliminates Zookeeper dependency, simpler infrastructure, faster startup
  - **Performance:** confluent-kafka is a C wrapper, significantly faster than kafka-python
  - **Reliability:** Official Confluent client with better error handling
  - **Features:** Better support for exactly-once semantics, transactions, admin APIs
  - **CMAK:** Industry-standard cluster management tool
  - **Redpanda Console:** Modern, fast UI for topic inspection and debugging
- **Migration from v1:**
  - Replace all `kafka-python` imports with `confluent_kafka`
  - Update consumer/producer configuration format
  - Remove Zookeeper from docker-compose

---

## D003 — Controller-Service-Repository Pattern

- **Date:** 2025-01-05
- **Status:** ACCEPTED
- **Decision:**
  - Enforce strict layered architecture in all Python services
  - Controllers: HTTP/Kafka entry points only, no business logic
  - Services: All business logic, orchestrates repositories
  - Repositories: Data access only (DB, Kafka, external APIs)
- **Rationale:**
  - **Testability:** Services can be unit tested with mocked repositories
  - **Maintainability:** Clear separation of concerns
  - **Scalability:** Easy to refactor or replace data layer
  - **Onboarding:** Standard pattern familiar to most developers
- **Enforcement:**
  - Code reviews must verify layer boundaries
  - Agents must follow pattern as specified in ENGINEERING_GUIDELINES.md

---

## D004 — Simplified Kafka Topology

- **Date:** 2025-01-05
- **Status:** ACCEPTED
- **Decision:**
  - Single Kafka topic: `sensor.readings`
  - No intermediate topics (sensor.normalized, anomalies.detected, alerts.created, etc.)
  - All event processing happens within ThingsBoard
- **Rationale:**
  - **Simplicity:** Fewer moving parts to manage and debug
  - **ThingsBoard handles it:** Rule Engine and Trendz process events internally
  - **Reduced latency:** No multi-hop message passing
- **v1 Topics Removed:**
  - `sensor.normalized` (redundant)
  - `anomalies.detected` (now internal to ThingsBoard Trendz)
  - `alerts.created` (now internal to ThingsBoard Rule Engine)
  - `alerts.updated` (now internal to ThingsBoard)
  - `insights.generated` (now internal to ThingsBoard + Ollama)

---

## D005 — No Custom Database

- **Date:** 2025-01-05
- **Status:** ACCEPTED
- **Decision:**
  - Do not use separate Postgres/TimescaleDB for application data
  - ThingsBoard's internal database stores all device data, telemetry, alarms
  - Python services are stateless
- **Rationale:**
  - **Single source of truth:** All data in ThingsBoard
  - **No sync issues:** No need to keep multiple DBs in sync
  - **Reduced ops burden:** One database to manage
  - **ThingsBoard handles it:** Built-in time-series storage with retention policies
- **Exception:**
  - May add application DB later if needed for custom features not in ThingsBoard

---

## D006 — Synthetic Generator Retained

- **Date:** 2025-01-05
- **Status:** ACCEPTED
- **Decision:**
  - Keep the synthetic sensor generator service from v1
  - Refactor to follow Controller-Service-Repository pattern
  - Produces directly to Kafka (no intermediate services)
- **Rationale:**
  - **Testing:** Essential for demo and development
  - **Proven:** Already working well in v1
  - **Minimal changes:** Just needs architectural refactor
- **Production Note:**
  - Will be replaced by BMS bridge services (MQTT, Modbus, BACnet)

---

## D007 — Ollama for LLM Insights

- **Date:** 2025-01-05
- **Status:** ACCEPTED
- **Decision:**
  - Use Ollama running locally for LLM-powered insights
  - Integration via ThingsBoard Rule Chain (not separate Python service)
  - Model: llama3.2:3b (or similar lightweight model)
- **Rationale:**
  - **Privacy:** All data processed locally, no external API calls
  - **Cost:** No API costs, runs on local hardware
  - **Integration:** ThingsBoard Rule Engine can call Ollama HTTP API
  - **Simplicity:** No need for separate ai-insight service
- **Configuration:**
  - Ollama endpoint URL configured in ThingsBoard Rule Chain
  - Model can be changed without code changes

---

## D008 — UV Package Manager

- **Date:** 2025-01-05
- **Status:** ACCEPTED
- **Decision:**
  - Use `uv` for Python package management (carried over from v1)
- **Rationale:**
  - **Speed:** 10-100x faster than pip
  - **Reliability:** Deterministic resolution
  - **Simplicity:** Single tool for venv + packages
- **Commands:**
  - `uv add <package>` — add dependency
  - `uv add --dev <package>` — add dev dependency
  - `uv sync` — sync environment
  - `uv run pytest` — run with managed environment

---

## D009 — Standardized Pydantic Configuration

- **Date:** 2025-01-05
- **Status:** ACCEPTED
- **Decision:**
  - Use Pydantic Settings as the **only** configuration mechanism across all services
  - Create base settings classes in `common/config/base.py` for inheritance
  - Use consistent environment variable prefixes (`PDM_`, `PDM_KAFKA_`, `PDM_TB_`)
  - Support `.env` files for local development
- **Rationale:**
  - **Consistency:** All services configure the same way
  - **Validation:** Pydantic validates config at startup, fail-fast on bad config
  - **Type safety:** IDE autocomplete and type checking for config values
  - **12-factor app:** Environment-based configuration for cloud deployment
  - **Documentation:** Field descriptions serve as config documentation
- **Implementation:**
  - `BaseServiceSettings`: Common settings (environment, log_level, service_name)
  - `KafkaSettings`: Kafka-specific settings (bootstrap_servers, consumer groups)
  - `ThingsBoardSettings`: ThingsBoard API settings
  - Service settings inherit from base classes via multiple inheritance

---

## D010 — GitHub Actions CI/CD

- **Date:** 2025-01-05
- **Status:** ACCEPTED
- **Decision:**
  - Use GitHub Actions for CI/CD pipelines
  - CI runs on every PR: lint, test, build
  - CD deploys to GCP on merge to main
- **Rationale:**
  - **Integration:** Native GitHub integration, no external service needed
  - **Cost:** Free for public repos, generous limits for private
  - **Ecosystem:** Large marketplace of reusable actions
  - **GCP support:** Official Google Cloud actions available
- **Pipeline Structure:**
  - `ci.yml`: Lint (ruff, black), test (pytest), Docker build
  - `cd-staging.yml`: Build, push to Artifact Registry, deploy to staging
  - `cd-production.yml`: Manual approval, deploy to production

---

## D011 — GCP as Cloud Platform

- **Date:** 2025-01-05
- **Status:** ACCEPTED
- **Decision:**
  - Deploy to Google Cloud Platform (GCP)
  - Use GKE for Kubernetes orchestration
  - Use Artifact Registry for Docker images
  - Use Secret Manager for sensitive configuration
- **Rationale:**
  - **Kubernetes-native:** GKE is a mature, well-supported Kubernetes offering
  - **Integrated tooling:** Cloud Build, Cloud Monitoring, Cloud Logging
  - **Secret management:** Native integration with workloads via Workload Identity
  - **Scalability:** Auto-scaling, regional clusters, managed upgrades
- **Future consideration:**
  - Cloud Pub/Sub could replace self-managed Kafka for simpler operations

---

## D012 — Kafka Connect with TimescaleDB for Data Persistence

- **Date:** 2025-01-05
- **Status:** ACCEPTED
- **Decision:**
  - Use Kafka Connect to sink sensor data to TimescaleDB
  - No custom Python code required — declarative connector configuration
  - TimescaleDB for time-series optimized storage with automatic partitioning
  - Data flows: `sensor.readings` → Kafka Connect → TimescaleDB
- **Rationale:**
  - **Data ownership:** Raw sensor data stored independently of ThingsBoard
  - **No custom code:** Kafka Connect handles sink automatically via JDBC Sink Connector
  - **Query flexibility:** SQL access for custom analytics, reporting, data export
  - **Long-term retention:** Configure retention policies independent of ThingsBoard
  - **Vendor independence:** Data accessible even if ThingsBoard is replaced
  - **Time-series optimized:** TimescaleDB hypertables with automatic chunking
  - **Production-ready:** Kafka Connect is battle-tested, horizontally scalable
- **Implementation:**
  - Use Confluent JDBC Sink Connector (or Debezium)
  - TimescaleDB runs as a Docker container (or Cloud SQL for Postgres in GCP)
  - Connector configured via JSON/REST API
  - Schema: `sensor_readings(sensor_id, value, timestamp, system, metadata)`
- **Trade-offs:**
  - Additional infrastructure (TimescaleDB + Kafka Connect)
  - Data duplication (ThingsBoard + TimescaleDB both store readings)
  - Mitigated by: clear separation of concerns — ThingsBoard for real-time ops, TimescaleDB for historical analytics

---

## D013 — Kafka Connect MQTT Source for Production BMS Integration

- **Date:** 2025-01-08
- **Status:** ACCEPTED
- **Decision:**
  - Use Kafka Connect MQTT Source Connector for ingesting real BMS sensor data in production
  - MQTT data flows: `BMS Sensors → MQTT Broker → Kafka Connect MQTT Source → sensor.readings topic`
  - Synthetic-generator remains for PoC/testing; replaced by MQTT source in production
- **Rationale:**
  - **Battle-tested:** Kafka Connect is production-grade, horizontally scalable
  - **No custom code:** Declarative connector configuration, no bridge service to maintain
  - **Protocol fit:** Real BMS equipment commonly speaks MQTT (lightweight, pub/sub)
  - **Consistent architecture:** Data still flows through Kafka as the central bus
  - **Operational simplicity:** Leverage existing Kafka Connect infrastructure (already used for TimescaleDB sink)
- **Implementation:**
  - Use Confluent MQTT Source Connector (or Lenses/StreamReactor alternative)
  - Configure MQTT broker connection and topic mappings
  - Transform messages to match `sensor.readings` schema via SMTs (Single Message Transforms)
- **Trade-offs:**
  - Requires MQTT broker infrastructure in production
  - Less flexibility than custom bridge for complex transformations
  - Mitigated by: Can implement custom Python bridge later if needed
- **Fallback:**
  - If connector limitations arise, implement custom MQTT-to-Kafka bridge following Controller-Service-Repository pattern

---

## Historical Decisions (from v1, still relevant)

### H001 — Pydantic for Validation
- **Status:** ACCEPTED (carried over)
- Use Pydantic models for all data validation and configuration

### H002 — Event-Driven Architecture
- **Status:** ACCEPTED (carried over)
- Use Kafka as message bus for service decoupling

### H003 — ThingsBoard for Dashboards
- **Status:** SUPERSEDED by D001
- Now ThingsBoard handles ALL downstream processing, not just dashboards
