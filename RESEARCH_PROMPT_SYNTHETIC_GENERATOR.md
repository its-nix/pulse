# Research Prompt: Open Source Synthetic Building Sensor Data Generator

## Mission

Identify and evaluate the **best open-source solution** for generating synthetic building sensor data at scale, to replace or serve as the foundation for our `synthetic-generator` service in a Predictive Maintenance PoC for smart buildings.

---

## Business Context

**Project:** Predictive Maintenance (PdM) PoC for Building Management Systems (BMS)
**Target Deployment:** Poalim Center, Tel Aviv — 42 floors, ~65,000 m², **9,388 sensors**
**Purpose:** AI/ML platform layer for BMS providing anomaly detection, failure prediction, and AI-powered insights

**Key Constraint:** This is a **PoC/Demo** — the synthetic generator will be **replaced in production** by real BMS sensors ingested via Kafka Connect MQTT Source Connector (see Architecture Decision D013). Therefore, the synthetic generator need only be "good enough" for realistic demos and testing.

---

## Technical Requirements

### 1. Scale Requirements

The solution must generate realistic sensor data for **9,388 sensors** distributed across **11 building systems**:

| System | Sensor Count | Key Sensor Types |
|--------|--------------|------------------|
| **Electrical** | 215 | Power meters, voltage/current, THD (Total Harmonic Distortion) |
| **HVAC** | 1,100 | Temperature, humidity, CO2, airflow, pressure differentials |
| **Plumbing** | 185 | Water flow meters, leak detection, pressure sensors |
| **Fire Safety** | 2,770 | Smoke detectors, heat sensors, sprinkler monitoring |
| **Lighting** | 2,210 | Occupancy sensors, daylight sensors, emergency lighting status |
| **Security** | 510 | Motion detectors, access control sensors |
| **Elevators** | 100 | Position sensors, door sensors, load cells |
| **Environmental** | 570 | Air quality (VOC, PM2.5), vibration sensors, flood detectors |
| **Smart Rooms** | 500 | Multi-sensor units (temp, humidity, occupancy combined) |
| **Parking** | 510 | Occupancy sensors, License Plate Recognition (LPR) |
| **Other** | 718 | Kitchen equipment, waste management, irrigation |

**Total:** 9,388 sensors

### 2. Output Format

**MANDATORY:** Data must be published to **Apache Kafka** (Confluent distribution, KRaft mode).

**Topic:** `sensor.readings`

**Message Schema (JSON):**
```json
{
  "sensor_id": "hvac_temp_floor3_zone2",
  "value": 21.5,
  "timestamp": "2025-01-08T10:30:00Z",
  "system": "hvac",
  "floor": 3,
  "location": "Zone 2 North",
  "unit": "°C",
  "metadata": {
    "zone": "north",
    "building_section": "A"
  }
}
```

### 3. Technical Stack Constraints

**MUST comply with:**
- **Language:** Python 3.11+
- **Package Manager:** `uv` (must be compatible with `uv add`, `uv sync`)
- **Kafka Client:** `confluent-kafka` library (NOT `kafka-python` — this is a hard requirement per Decision D002)
- **Configuration:** Pydantic Settings (standardized pattern per Engineering Guidelines Section 4.3)
- **Architecture Pattern:** Controller-Service-Repository (strict layered architecture per Engineering Guidelines Section 2)
- **Code Quality:** Type hints everywhere, `black` formatting, `ruff` linting, `pytest` for tests

**Preferred:**
- FastAPI for optional demo/control endpoints
- Logging via Python `logging` module (no `print()` statements)

### 4. Functional Requirements

**Core:**
1. Generate realistic time-series sensor data for all 11 building systems
2. Publish to Kafka topic `sensor.readings` using `confluent-kafka`
3. Support configurable generation rate (e.g., readings every 5 seconds per sensor)
4. Handle 9,388 sensors efficiently (batched publishing, async patterns)

**Demo Mode (Critical for PoC):**
5. Support scripted anomaly injection per building system:
   - HVAC: Temperature drift, humidity spike
   - Plumbing: Gradual flow increase (leak simulation)
   - Electrical: Voltage sag, THD spike
   - Fire Safety: False alarm simulation
   - Elevators: Door malfunction, load overweight
   - Environmental: Air quality degradation, vibration anomaly
6. Trigger anomalies via API endpoint (FastAPI)

**Optional but Valuable:**
7. Configurable sensor distributions per floor/zone
8. Realistic daily/weekly patterns (occupancy-based, time-of-day effects)
9. Sensor correlation (e.g., HVAC airflow affects room temp)

### 5. Architecture Integration

**System Context:**
```
Synthetic Generator → Kafka (sensor.readings topic) → ┬→ ThingsBoard (native Kafka integration)
                                                       │    ↓ Trendz (ML/Anomaly Detection)
                                                       │    ↓ Rule Engine (Alerting)
                                                       │    ↓ Ollama (LLM Insights)
                                                       │
                                                       └→ Kafka Connect → TimescaleDB (historical archive)
```

**Service Structure (MANDATORY):**
```
services/synthetic_generator/
├── controllers/
│   └── demo_controller.py      # FastAPI endpoints for anomaly triggering
├── services/
│   └── generator_service.py    # Business logic for sensor orchestration
├── repositories/
│   └── kafka_repository.py     # Kafka producer (confluent-kafka only!)
├── models/
│   ├── entities.py             # 11 building system sensor models
│   └── schemas.py              # API request/response schemas
├── config/
│   └── settings.py             # Pydantic Settings
├── main.py
└── Dockerfile
```

**Key Principle:** The generator is a **stateless service** — all state lives in Kafka/ThingsBoard, not locally.

---

## What We're Looking For

### Option A: Complete Ready-to-Use Solution
An open-source project that:
- ✅ Already outputs to Kafka (preferably with `confluent-kafka`)
- ✅ Supports IoT/sensor simulation at scale (thousands of devices)
- ✅ Configurable sensor types and patterns
- ✅ Ideally Python-based (or easily integrated)
- ✅ Active maintenance (commits in 2024-2025)
- ✅ Battle-tested (production usage, stars, forks)

**Evaluation criteria:**
- How much adaptation is needed to fit our 11 building systems?
- Can it handle 9,388 sensors efficiently?
- Does it support anomaly injection for demos?
- Is it architecturally compatible with our Controller-Service-Repository pattern?

### Option B: Foundation Framework
A tool/library that provides:
- ✅ Core time-series data generation capabilities
- ✅ Kafka publishing infrastructure
- ✅ Extensibility for custom sensor models

**We would build:**
- The 11 building system sensor models
- The demo anomaly injection logic
- The layered architecture on top

### Option C: Build from Scratch
If no suitable open-source solution exists, provide:
- **Why** existing tools are insufficient
- **Reference implementations** to draw inspiration from
- **Key libraries** to use (e.g., time-series generators, sensor simulators)
- **Estimated effort** vs. using an existing tool

---

## Specific Research Tasks

### 1. Identify Candidates

Search for open-source projects matching:
- **Keywords:** IoT simulator, building automation, BMS sensor generator, synthetic time-series Kafka, HVAC simulator, smart building data generator
- **Platforms:** GitHub, GitLab, SourceForge
- **Languages:** Python (preferred), Java, JavaScript, Rust (if easily integrated)
- **Focus areas:** Building automation, IoT, time-series data generation, Kafka producers

**Exclude:**
- Cloud-only SaaS tools (we need self-hosted)
- Tools that don't support Kafka output
- Abandoned projects (no commits since 2022)

### 2. Evaluate Technical Fit

For each candidate, assess:

#### Kafka Integration
- Does it use `confluent-kafka` or `kafka-python`? (Former is required)
- Can messages be formatted as JSON to match our schema?
- Does it support high-throughput publishing (9k sensors)?

#### Sensor Modeling
- How are sensors defined? (Code, JSON, DSL?)
- Can we model 11 different building system types?
- Does it support realistic patterns (normal distributions, drift, seasonality)?

#### Anomaly Injection
- Can anomalies be triggered programmatically?
- Does it support scripted scenarios?

#### Architecture Compatibility
- Is the codebase modular enough to refactor into Controller-Service-Repository?
- Can we replace configuration with Pydantic Settings?
- Are there clear separation of concerns?

#### Maintenance & Community
- Last commit date?
- Open issues vs. closed issues ratio?
- Number of contributors?
- Production usage examples?

### 3. Provide Recommendations

**For each candidate, document:**

| Criterion | Rating (1-5) | Notes |
|-----------|--------------|-------|
| **Kafka Integration** | X/5 | Uses confluent-kafka? JSON support? |
| **Sensor Modeling Fit** | X/5 | Can model 11 building systems? |
| **Scale Capability** | X/5 | Tested with 9k+ sensors? |
| **Anomaly Injection** | X/5 | Demo mode support? |
| **Architecture Match** | X/5 | Fits Controller-Service-Repository? |
| **Code Quality** | X/5 | Type hints, tests, linting? |
| **Maintenance** | X/5 | Active development? |
| **Adaptation Effort** | X/5 | Low effort (5) vs. high effort (1) |

**Overall Score:** Average of ratings
**Verdict:** ✅ RECOMMENDED / ⚠️ MAYBE / ❌ NOT SUITABLE

---

## Deliverables

Please provide a **structured research report** with:

### 1. Executive Summary
- Top 3 recommended solutions (ranked)
- Quick pros/cons for each
- Final recommendation with rationale

### 2. Detailed Evaluation
For each candidate (aim for 5-10 candidates total):
- **Project name & URL**
- **Tech stack** (language, Kafka client, architecture)
- **Strengths** (what it does well)
- **Weaknesses** (gaps, limitations)
- **Fit assessment** (scoring table as above)
- **Adaptation plan** (what changes are needed to fit our architecture)
- **Code examples** (if applicable — show how it's used)

### 3. Implementation Guidance
For the top recommendation:
- **Integration steps:** How to adapt it to our Controller-Service-Repository pattern
- **Configuration mapping:** How to replace their config with Pydantic Settings
- **Kafka setup:** How to ensure `confluent-kafka` is used
- **Building system models:** Where/how to implement our 11 sensor types
- **Anomaly injection:** How to add demo mode
- **Estimated timeline:** Days/weeks to adapt vs. build from scratch

### 4. Alternative: Build from Scratch
If no suitable tool exists:
- **Justification:** Why existing tools don't fit
- **Proposed architecture:** High-level design
- **Key libraries:** What to use for time-series generation, Kafka, etc.
- **Reference implementations:** Links to similar projects for inspiration
- **Effort estimate:** Person-days to implement

---

## Additional Context

### Why Not Build from Scratch Initially?
- **Time:** Need a working demo ASAP
- **Quality:** Battle-tested code is more reliable than greenfield
- **Maintenance:** Open-source tools benefit from community contributions

### Why Kafka (Not MQTT/HTTP)?
- **Decoupling:** Kafka decouples data generation from consumption
- **Scalability:** Kafka handles high-throughput, partitioned topics
- **Architecture:** All downstream systems (ThingsBoard, TimescaleDB) consume from Kafka
- **Production parity:** Production will use Kafka Connect MQTT Source → Kafka

### Why Controller-Service-Repository?
- **Testability:** Business logic isolated in services, easily unit-tested
- **Maintainability:** Clear separation of concerns
- **Consistency:** All services in the PoC follow this pattern

### Why confluent-kafka (Not kafka-python)?
- **Performance:** C wrapper, 10x faster than pure Python
- **Reliability:** Official Confluent client, better error handling
- **Features:** Better support for exactly-once semantics, transactions
- **Decision D002:** Architectural decision already made

---

## Success Criteria for Your Research

Your research will be successful if:

1. ✅ You identify **at least 5 candidate open-source projects**
2. ✅ You provide **detailed technical evaluation** for each (scoring table)
3. ✅ You give a **clear recommendation** (top 3 ranked)
4. ✅ For the top choice: You provide an **actionable adaptation plan** with effort estimate
5. ✅ If recommending "build from scratch": You provide strong justification and implementation guidance

---

## Constraints & Non-Goals

**Do NOT consider:**
- ❌ Commercial/SaaS tools (must be open-source, self-hosted)
- ❌ Tools that require Windows (we deploy on Linux/Docker/Kubernetes)
- ❌ Tools that don't support Kafka output
- ❌ Abandoned projects (no activity since 2022)

**Out of Scope:**
- Real BMS protocol bridges (MQTT, Modbus, BACnet) — handled separately in production
- ML/anomaly detection — handled by ThingsBoard Trendz
- Data visualization — handled by ThingsBoard Dashboards

---

## References

**Architecture Documentation:**
- See `docs/ARCHITECTURE.md` for system design
- See `docs/DECISIONS.md` for technical decisions (especially D001, D002, D013)
- See `docs/ENGINEERING_GUIDELINES.md` for code standards and patterns
- See `docs/TASK_BOARD.md` for implementation tasks (Phase 2: GEN-01 to GEN-08)

**Key Decisions:**
- **D001:** ThingsBoard-centric architecture (no bridge service)
- **D002:** Use confluent-kafka (not kafka-python)
- **D003:** Enforce Controller-Service-Repository pattern
- **D013:** Production uses Kafka Connect MQTT Source (not custom bridge)

**Building System Details:**
- Poalim Center requirements: See `poalim-center-smart-building-requirement.md`
- BMS gap analysis: See `poalim-center-bms-pdm-gap-analysis.md`

---

## Questions to Answer

1. **What is the best open-source tool for generating synthetic building sensor data at scale (9,388 sensors)?**

2. **Can any existing tool be adapted to fit our architecture (Controller-Service-Repository + confluent-kafka + Pydantic)?**

3. **What is the effort required to adapt the top candidate vs. building from scratch?**

4. **Are there any production-proven tools used in real IoT/BMS deployments we can leverage?**

5. **If building from scratch: What libraries and patterns should we use?**

---

## Timeline

**Research Duration:** 2-4 hours
**Expected Output:** Markdown report (3-5 pages) with structured findings

---

## Good Luck!

Your research will directly inform whether we adopt an existing tool or build from scratch. Thoroughness and technical accuracy are critical — we need to make the right architectural decision early.
