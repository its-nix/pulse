# PdM PoC v2 — Predictive Maintenance for Smart Buildings

An AI/ML platform layer for Building Management Systems (BMS), providing predictive maintenance capabilities for smart buildings.

**Target:** Poalim Center, Tel Aviv — 42 floors, 65,000 m², **9,388 sensors**

## Architecture Overview

```
Synthetic Generator (9,388 sensors) → Kafka ─┬─→ ThingsBoard (native Kafka integration)
                                             │         ↓
                                             │   ┌─────┴─────────────────┐
                                             │   │  Trendz Analytics     │ (ML/Anomaly Detection)
                                             │   │  Rule Engine          │ (Alerting)
                                             │   │  Dashboards           │ (Visualization)
                                             │   │  Ollama Integration   │ (LLM Insights)
                                             │   └───────────────────────┘
                                             │
                                             └─→ Kafka Connect → TimescaleDB (Historical Archive)
```

## Key Design Decisions

1. **ThingsBoard-Centric:** ALL processing in ThingsBoard — including Kafka consumption via native integration
2. **Single Python Service:** Only the synthetic generator (no bridge needed!)
3. **Kafka Connect + TimescaleDB:** Automatic data persistence for historical analytics (no custom code)
4. **Full Scale:** 9,388 sensors across 11 building systems
5. **Confluent Kafka (KRaft):** No Zookeeper, with CMAK and Redpanda Console
6. **Layered Architecture:** Strict Controller-Service-Repository pattern

## Quick Start

```bash
# Install dependencies
uv sync

# Start infrastructure
docker-compose up -d

# Run synthetic generator (9,388 sensors)
uv run python -m services.synthetic_generator.main

# ThingsBoard consumes from Kafka automatically via native integration
# Access ThingsBoard at http://localhost:9090
```

## 📋 Development Status

**Latest Session:** 2026-01-11
**Status:** ✅ Phases 1-3 Complete (Infrastructure + Service + Tests)
**Next:** Phase 4 - ThingsBoard Kafka Integration

See [SESSION_LOG_2026-01-11.md](docs/SESSION_LOG_2026-01-11.md) for detailed progress and [TASK_BOARD.md](docs/TASK_BOARD.md) for task tracking.

## Project Structure

```
├── services/
│   └── synthetic_generator/    # Sensor data simulation (9,388 sensors)
│       ├── controllers/        # FastAPI demo endpoints
│       ├── services/           # Business logic
│       ├── repositories/       # Kafka producer
│       └── models/             # 11 building system sensor models
├── docs/
│   ├── ARCHITECTURE.md
│   ├── ENGINEERING_GUIDELINES.md
│   ├── DECISIONS.md
│   └── TASK_BOARD.md
├── k8s/                        # Kubernetes manifests (Kustomize)
├── .github/workflows/          # CI/CD pipelines
├── tests/
├── docker-compose.yml
└── pyproject.toml
```

## Tech Stack

| Component | Technology |
|-----------|------------|
| Language | Python 3.11+ |
| Package Manager | uv |
| Configuration | Pydantic Settings (standardized) |
| Kafka | Confluent Kafka (KRaft) + CMAK + Redpanda Console |
| Data Persistence | Kafka Connect (JDBC Sink) + TimescaleDB |
| IoT Platform | ThingsBoard |
| ML/Analytics | ThingsBoard Trendz |
| LLM | Ollama (local) |
| CI/CD | GitHub Actions |
| Cloud | Google Cloud Platform (GKE, Artifact Registry, Secret Manager) |

## Documentation

- [Architecture](docs/ARCHITECTURE.md) — System design and data flow
- [Engineering Guidelines](docs/ENGINEERING_GUIDELINES.md) — Code standards, layered architecture, CI/CD, GCP deployment
- [Decisions](docs/DECISIONS.md) — Technical decision log
- [Task Board](docs/TASK_BOARD.md) — Current work items

## CI/CD

- **CI:** Runs on every PR — lint (ruff, black), test (pytest), Docker build
- **CD:** Deploys to GCP on merge to main — staging auto-deploy, production with manual approval

## For AI Agents

See [AGENTS.md](AGENTS.md) for agent-specific guidelines.
