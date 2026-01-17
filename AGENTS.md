# AGENTS — How to Work on This Repo

This document is for coding agents. Humans can read it, but it is not the main README.

## 1. Initial Context

Before making any changes, read these files in this order:

1. `README.md` — high-level overview.
2. `docs/ARCHITECTURE.md` — services, data flow, Kafka topics, ThingsBoard integration.
3. `docs/ENGINEERING_GUIDELINES.md` — coding style, layered architecture patterns.
4. `docs/MILESTONES.md` — current milestone goals.
5. `docs/TASK_BOARD.md` — concrete tasks and status.
6. `docs/DECISIONS.md` — technical decisions and rationale.

When working on a specific service, also read:

- `services/<service-name>/README.md`

## 2. Architecture Overview

This project follows a **simplified event-driven architecture**:

```
┌─────────────────────────┐
│  Synthetic Generator    │  (Data simulation - 9,388 sensors)
│  (Python + FastAPI)     │
└───────────┬─────────────┘
            │ Produces sensor readings
            ▼
┌─────────────────────────┐
│         Kafka           │  (Confluent KRaft + Redpanda Console + CMAK)
│    sensor.readings      │
└───────────┬─────────────┘
            │
    ┌───────┴───────┐
    │               │
    ▼               ▼
┌─────────────┐  ┌─────────────────────────┐
│ Kafka       │  │      ThingsBoard        │  ← Real-time Operations
│ Connect     │  │  - Kafka Integration    │  ← Direct consumption
│ (JDBC Sink) │  │  - Trendz Analytics     │  ← Anomaly Detection
└──────┬──────┘  │  - Rule Engine          │  ← Alert Generation
       │         │  - Dashboards           │  ← Visualization
       ▼         │  - Ollama Integration   │  ← LLM-powered Insights
┌─────────────┐  └─────────────────────────┘
│ TimescaleDB │  ← Historical Archive (SQL queries, analytics, export)
└─────────────┘
```

**Key Principles:**
- ThingsBoard handles ALL real-time processing: Kafka consumption, anomaly detection (Trendz), alerting (Rule Engine), and insights (Ollama)
- Kafka Connect + TimescaleDB handles historical data persistence (no custom code)
- Only ONE Python service needed: the synthetic generator

## 3. Layered Architecture Pattern

All services **MUST** follow the Controller-Service-Repository pattern:

```
service/
├── controllers/       # HTTP/Kafka entry points (thin layer)
│   └── sensor_controller.py
├── services/          # Business logic (core domain)
│   └── sensor_service.py
├── repositories/      # Data access (DB, Kafka producers)
│   └── sensor_repository.py
├── models/            # Domain models and DTOs
│   ├── entities.py    # SQLAlchemy/Pydantic models
│   └── schemas.py     # Request/Response schemas
├── config/            # Configuration
│   └── settings.py
├── main.py            # Application entry point
└── Dockerfile
```

**Rules:**
- **Controllers** only handle request parsing, validation, and response formatting
- **Services** contain all business logic; they call repositories, never DB directly
- **Repositories** are the ONLY layer that interacts with databases or Kafka producers
- Dependencies flow DOWN: Controller → Service → Repository

## 4. Picking a Task

1. Open `docs/TASK_BOARD.md`.
2. Identify the current active milestone (top of the file).
3. Choose a task with:
   - Checkbox `[ ]` (TODO), and
   - Dependencies that are all `[x]` (DONE) or have no dependencies.
4. Prefer tasks that:
   - Affect a single service.
   - Have clear acceptance criteria.

Do not attempt to complete multiple unrelated tasks in one run.

## 5. Scope and Boundaries

- Only modify:
  - Files listed in the chosen task, and
  - Small supporting files if strictly necessary (e.g., shared config module).
- Do not modify these files unless explicitly instructed by a human:
  - `docs/PRD.md`
  - `docs/ARCHITECTURE.md`
  - `docs/ENGINEERING_GUIDELINES.md`
  - `docs/MILESTONES.md`
  - `docs/DECISIONS.md`

Service boundaries:
- **synthetic-generator**: Produces sensor data to Kafka only (9,388 sensors)
- **Kafka Connect**: Sinks data to TimescaleDB automatically (declarative config, no custom code)
- **TimescaleDB**: Historical data storage for SQL queries, analytics, data export
- **ThingsBoard**: All real-time processing — Kafka consumption, device provisioning, ML, alerts, dashboards, insights

## 6. Implementation Rules

Follow `docs/ENGINEERING_GUIDELINES.md`:

- **Package Management**: Use `uv` for dependency management.
  - Add packages: `uv add <package>`
  - Add dev packages: `uv add --dev <package>`
  - Sync environment: `uv sync`
- Backend services: Python 3.11+.
- Use type hints, `black` for formatting, `ruff` for linting, `pytest` for tests.
- Use `logging` for logs; avoid `print()` in service code.
- **Kafka**: Use `confluent-kafka` library (NOT kafka-python).
- **Layered Architecture**: Strictly follow Controller-Service-Repository pattern.

Principles:
- DRY — do not duplicate business logic.
- YAGNI — implement only what PRD + current tasks require.
- KISS — keep solutions simple and readable.
- Single Responsibility — each layer has one reason to change.
- Dependency Inversion — inject dependencies, code against interfaces.

## 7. After Completing a Task

1. Run tests for the affected service (if tests exist).
2. Update `docs/TASK_BOARD.md`:
   - Change the task from `[ ]` to `[x]` if fully implemented and passing tests.
   - If you split the work into subtasks, append them as new tasks under the same section.
3. Keep changes focused and minimal relative to the chosen task.

## 8. What Not To Do

- Do not attempt to implement the entire PoC in one step.
- Do not introduce new external dependencies without a clear need tied to a task.
- Do not refactor unrelated services without a task explicitly authorizing it.
- Do not bypass service boundaries (Kafka is the ONLY communication method).
- Do not implement ML/anomaly detection in Python — use ThingsBoard Trendz.
- Do not implement alerting in Python — use ThingsBoard Rule Engine.
- Do not build custom dashboards — use ThingsBoard Dashboards.
- Do not skip the layered architecture pattern (Controller-Service-Repository).
- Do not put business logic in controllers or data access in services.

## 9. Tech Stack Summary

| Component | Technology |
|-----------|------------|
| Language | Python 3.11+ |
| Package Manager | uv |
| Configuration | Pydantic Settings (standardized across all services) |
| Kafka Library | confluent-kafka |
| Kafka UI | CMAK + Redpanda Console |
| Data Persistence | Kafka Connect (JDBC Sink) + TimescaleDB |
| IoT Platform | ThingsBoard |
| ML/Anomaly Detection | ThingsBoard Trendz |
| Alerting | ThingsBoard Rule Engine |
| Dashboards | ThingsBoard Dashboards |
| LLM Insights | ThingsBoard + Ollama |
| Linting | ruff |
| Formatting | black |
| Testing | pytest |
| CI/CD | GitHub Actions |
| Cloud Platform | Google Cloud Platform (GCP) |
| Container Registry | Google Artifact Registry |
| Orchestration | Google Kubernetes Engine (GKE) |

## 10. CI/CD Awareness

When implementing features, keep CI/CD pipeline compatibility in mind:

- **Tests must pass:** All PRs require passing tests
- **Linting must pass:** `ruff check .` and `black --check .`
- **Type hints:** Enable future mypy integration
- **Docker builds:** Ensure Dockerfiles build successfully
- **Environment variables:** All config via Pydantic Settings (12-factor app)
- **No hardcoded secrets:** Use environment variables or GCP Secret Manager

## 11. GCP Deployment Targets

The system will be deployed on GCP:

- **GKE:** Kubernetes cluster for all services
- **Cloud Pub/Sub:** Alternative to self-managed Kafka (optional migration path)
- **Cloud SQL (Postgres):** TimescaleDB-compatible for historical data (or self-managed TimescaleDB)
- **Artifact Registry:** Docker image storage
- **Secret Manager:** Sensitive configuration
- **Cloud Monitoring:** Observability stack

After completing a task:
- Optionally append a short entry to `AGENT_LOG.md` with date, tasks, and a one-line summary.
