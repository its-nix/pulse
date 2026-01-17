# PdM PoC — Engineering Guidelines

## 1. Principles

- **DRY** (Don't Repeat Yourself)
  - Do not duplicate business logic across services. Shared logic should be in shared internal modules.

- **YAGNI** (You Aren't Gonna Need It)
  - Implement only what is required by the PRD and current tasks. Avoid speculative features.

- **KISS** (Keep It Simple)
  - Prefer straightforward, readable code over clever or overly abstract designs.

- **SOLID**
  - **Single Responsibility:** Each module/class/service should have exactly one clear responsibility.
  - **Open/Closed:** Open for extension, closed for modification.
  - **Liskov Substitution:** Subtypes must be substitutable for their base types.
  - **Interface Segregation:** Many specific interfaces are better than one general interface.
  - **Dependency Inversion:** Depend on abstractions, not concretions.

- **Zen of Python (selected)**
  - Explicit is better than implicit.
  - Simple is better than complex.
  - Readability counts.

---

## 2. Layered Architecture Pattern

**MANDATORY:** All services must follow the Controller-Service-Repository pattern.

### 2.1 Layer Responsibilities

```
┌─────────────────────────────────────────────────────────────────┐
│                        CONTROLLERS                               │
│  - HTTP endpoints (FastAPI routers)                             │
│  - Kafka consumer entry points                                   │
│  - Request validation (Pydantic schemas)                        │
│  - Response formatting                                          │
│  - NO business logic                                            │
└────────────────────────────┬────────────────────────────────────┘
                             │ calls
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                         SERVICES                                 │
│  - Business logic and domain rules                              │
│  - Orchestration of multiple repositories                       │
│  - Transaction management                                       │
│  - Data transformation                                          │
│  - NO direct DB/Kafka access                                    │
└────────────────────────────┬────────────────────────────────────┘
                             │ calls
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                       REPOSITORIES                               │
│  - Data access layer (DB queries, Kafka produce/consume)        │
│  - CRUD operations                                              │
│  - External API calls                                           │
│  - NO business logic                                            │
└─────────────────────────────────────────────────────────────────┘
```

### 2.2 Service Directory Structure

```
service_name/
├── controllers/           # Entry points
│   ├── __init__.py
│   ├── http_controller.py     # FastAPI routes
│   └── kafka_controller.py    # Kafka consumers
│
├── services/              # Business logic
│   ├── __init__.py
│   └── domain_service.py
│
├── repositories/          # Data access
│   ├── __init__.py
│   ├── kafka_repository.py
│   ├── db_repository.py
│   └── thingsboard_repository.py
│
├── models/                # Data structures
│   ├── __init__.py
│   ├── entities.py        # Domain entities / ORM models
│   └── schemas.py         # Pydantic request/response schemas
│
├── config/                # Configuration
│   ├── __init__.py
│   └── settings.py        # Pydantic BaseSettings
│
├── main.py                # Application entry point
├── Dockerfile
└── README.md
```

### 2.3 Layer Rules

| Layer | CAN Access | CANNOT Access |
|-------|------------|---------------|
| Controller | Services, Schemas | Repositories, DB, Kafka directly |
| Service | Repositories, Entities | DB directly, Kafka directly, HTTP |
| Repository | DB, Kafka, External APIs | Services, Controllers |

### 2.4 Dependency Injection

Use dependency injection for all cross-layer dependencies:

```python
# repositories/kafka_repository.py
class KafkaRepository:
    def __init__(self, producer: Producer):
        self._producer = producer

    def send_reading(self, topic: str, reading: dict) -> None:
        self._producer.produce(topic, json.dumps(reading).encode())
        self._producer.flush()

# services/generator_service.py
class GeneratorService:
    def __init__(self, kafka_repo: KafkaRepository):
        self._kafka_repo = kafka_repo

    def publish_reading(self, sensor_id: str, value: float) -> None:
        reading = {"sensor_id": sensor_id, "value": value, ...}
        self._kafka_repo.send_reading("sensor.readings", reading)

# main.py (composition root)
producer = Producer(kafka_config)
kafka_repo = KafkaRepository(producer)
generator_service = GeneratorService(kafka_repo)
```

---

## 3. Language and Stack

| Component | Choice | Notes |
|-----------|--------|-------|
| Language | Python 3.11+ | Type hints required |
| Package Manager | `uv` | Use `uv add`, `uv sync` |
| Kafka Client | `confluent-kafka` | NOT kafka-python |
| HTTP Framework | FastAPI | For REST endpoints |
| Validation | Pydantic v2 | Schemas and settings |
| Linting | `ruff` | Fast, replaces flake8+isort |
| Formatting | `black` | Default settings |
| Testing | `pytest` | With pytest-asyncio if needed |
| IoT Platform | ThingsBoard | All ML, alerts, dashboards |

---

## 4. Python Style

### 4.1 Type Hints

**Required everywhere.** Use modern Python typing:

```python
from typing import Optional
from collections.abc import Sequence

def get_readings(sensor_id: str, limit: int = 100) -> Sequence[Reading]:
    ...

def find_sensor(sensor_id: str) -> Optional[Sensor]:
    ...
```

### 4.2 Pydantic Models

Use Pydantic v2 for all data structures:

```python
from pydantic import BaseModel, Field
from datetime import datetime

class SensorReadingSchema(BaseModel):
    sensor_id: str = Field(..., min_length=1)
    value: float
    timestamp: datetime
    system: str
    unit: str
    metadata: dict[str, str] = Field(default_factory=dict)

class SensorReadingResponse(BaseModel):
    model_config = {"from_attributes": True}

    sensor_id: str
    value: float
    timestamp: datetime
```

### 4.3 Configuration (Standardized Pydantic Settings)

**MANDATORY:** All services must use a standardized Pydantic Settings pattern for configuration.

#### Base Configuration (shared across all services)

```python
# common/config/base.py
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

class BaseServiceSettings(BaseSettings):
    """Base settings inherited by all services."""

    model_config = SettingsConfigDict(
        env_prefix="PDM_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Common settings
    environment: str = Field(default="development", description="deployment environment")
    log_level: str = Field(default="INFO", description="logging level")
    service_name: str = Field(..., description="name of the service")
    service_version: str = Field(default="0.1.0", description="service version")


class KafkaSettings(BaseSettings):
    """Kafka-specific settings mixin."""

    model_config = SettingsConfigDict(env_prefix="PDM_KAFKA_")

    bootstrap_servers: str = Field(default="localhost:9092")
    security_protocol: str = Field(default="PLAINTEXT")

    # Producer settings
    producer_acks: str = Field(default="all")
    producer_retries: int = Field(default=3)

    # Consumer settings
    consumer_group_id: str = Field(...)
    auto_offset_reset: str = Field(default="earliest")


class ThingsBoardSettings(BaseSettings):
    """ThingsBoard-specific settings mixin."""

    model_config = SettingsConfigDict(env_prefix="PDM_TB_")

    url: str = Field(default="http://localhost:9090")
    username: str = Field(default="tenant@thingsboard.org")
    password: str = Field(default="tenant")
    request_timeout: int = Field(default=30)
```

#### Service-Specific Configuration

```python
# services/synthetic_generator/config/settings.py
from common.config.base import BaseServiceSettings, KafkaSettings
from pydantic import Field

class GeneratorSettings(BaseServiceSettings, KafkaSettings):
    """Synthetic generator service settings."""

    service_name: str = Field(default="synthetic-generator")

    # Generator-specific
    sensor_interval_seconds: float = Field(default=5.0)
    topic: str = Field(default="sensor.readings")
    demo_port: int = Field(default=8000)


# Usage
settings = GeneratorSettings()
```

#### Environment Variable Naming Convention

| Setting | Environment Variable |
|---------|---------------------|
| `environment` | `PDM_ENVIRONMENT` |
| `kafka.bootstrap_servers` | `PDM_KAFKA_BOOTSTRAP_SERVERS` |
| `thingsboard.url` | `PDM_TB_URL` |

#### GCP Secret Manager Integration (Production)

```python
# common/config/secrets.py
from google.cloud import secretmanager

def get_secret(secret_id: str, project_id: str) -> str:
    """Fetch secret from GCP Secret Manager."""
    client = secretmanager.SecretManagerServiceClient()
    name = f"projects/{project_id}/secrets/{secret_id}/versions/latest"
    response = client.access_secret_version(request={"name": name})
    return response.payload.data.decode("UTF-8")
```

### 4.4 Logging

Use `logging`, never `print()`:

```python
import logging

logger = logging.getLogger(__name__)

def process_reading(reading: dict) -> None:
    logger.info("Processing reading", extra={"sensor_id": reading["sensor_id"]})
    try:
        # ...
    except Exception:
        logger.exception("Failed to process reading")
```

---

## 5. Kafka Guidelines

### 5.1 Use Confluent Kafka Client

```python
from confluent_kafka import Producer, Consumer

# Producer
producer = Producer({
    "bootstrap.servers": "localhost:9092",
    "client.id": "synthetic-generator",
})

# Consumer
consumer = Consumer({
    "bootstrap.servers": "localhost:9092",
    "group.id": "thingsboard-bridge-group",
    "auto.offset.reset": "earliest",
})
```

### 5.2 Repository Pattern for Kafka

```python
# repositories/kafka_repository.py
from confluent_kafka import Producer
import json

class KafkaProducerRepository:
    def __init__(self, producer: Producer, topic: str):
        self._producer = producer
        self._topic = topic

    def send(self, key: str, value: dict) -> None:
        self._producer.produce(
            self._topic,
            key=key.encode(),
            value=json.dumps(value).encode(),
            callback=self._delivery_callback,
        )
        self._producer.poll(0)

    def flush(self) -> None:
        self._producer.flush()

    def _delivery_callback(self, err, msg):
        if err:
            logger.error(f"Delivery failed: {err}")
```

### 5.3 Error Handling

- Always handle delivery failures
- Use dead-letter queues for unprocessable messages
- Log all errors with context

---

## 6. Testing

### 6.1 Test Structure

```
tests/
├── unit/
│   ├── services/
│   │   └── test_generator_service.py
│   └── repositories/
│       └── test_kafka_repository.py
├── integration/
│   └── test_end_to_end.py
└── conftest.py
```

### 6.2 Test Requirements

- **Unit tests:** For all service layer methods
- **Integration tests:** At least one per service for primary flow
- **Mocking:** Mock repositories when testing services

```python
# tests/unit/services/test_generator_service.py
from unittest.mock import Mock

def test_publish_reading():
    kafka_repo = Mock()
    service = GeneratorService(kafka_repo)

    service.publish_reading("sensor_1", 42.0)

    kafka_repo.send_reading.assert_called_once()
```

---

## 7. What Not To Do

### Architecture Violations
- ❌ Do not put business logic in controllers
- ❌ Do not access DB/Kafka directly from services
- ❌ Do not skip the repository layer
- ❌ Do not create circular dependencies between layers

### Scope Violations
- ❌ Do not implement ML/anomaly detection in Python (use ThingsBoard Trendz)
- ❌ Do not implement alerting in Python (use ThingsBoard Rule Engine)
- ❌ Do not build custom dashboards (use ThingsBoard Dashboards)
- ❌ Do not implement LLM insights in Python (use ThingsBoard + Ollama)

### Code Quality
- ❌ Do not use `print()` for logging
- ❌ Do not skip type hints
- ❌ Do not use kafka-python (use confluent-kafka)
- ❌ Do not hardcode configuration values

### Process
- ❌ Do not bypass service boundaries
- ❌ Do not add dependencies without task justification
- ❌ Do not refactor unrelated code

---

## 8. Quick Reference

### Adding a New Endpoint

1. Define Pydantic schemas in `models/schemas.py`
2. Add repository method in `repositories/`
3. Add service method in `services/`
4. Add controller route in `controllers/http_controller.py`
5. Write unit test for service method
6. Write integration test for endpoint

### Adding Kafka Consumption

1. Add consumer setup in `repositories/kafka_repository.py`
2. Add processing logic in `services/`
3. Add consumer loop in `controllers/kafka_controller.py`
4. Wire up in `main.py`

### Running Quality Checks

```bash
# Format
black .

# Lint
ruff check .

# Type check (optional)
mypy .

# Test
pytest
```

---

## 9. CI/CD Pipeline

### 9.1 GitHub Actions Workflow Structure

```
.github/
└── workflows/
    ├── ci.yml              # PR checks (lint, test, build)
    ├── cd-staging.yml      # Deploy to GCP staging
    └── cd-production.yml   # Deploy to GCP production
```

### 9.2 CI Pipeline (runs on every PR)

The CI pipeline runs automatically on pull requests:

1. **Lint:** `ruff check .` and `black --check .`
2. **Type Check:** `mypy .` (optional but recommended)
3. **Unit Tests:** `pytest tests/unit`
4. **Integration Tests:** `pytest tests/integration` (with test containers)
5. **Docker Build:** Verify all Dockerfiles build successfully
6. **Security Scan:** Dependency vulnerability check

### 9.3 CD Pipeline (runs on merge to main)

1. **Build:** Create Docker images with Git SHA tags
2. **Push:** Push to Google Artifact Registry
3. **Deploy Staging:** Apply Kubernetes manifests to staging cluster
4. **Smoke Tests:** Run health checks against staging
5. **Deploy Production:** Manual approval, then deploy to production

### 9.4 CI/CD Best Practices for Implementation

When writing code, ensure CI/CD compatibility:

```python
# ✅ Good: Configuration via environment variables
settings = Settings()  # Reads from PDM_* env vars

# ❌ Bad: Hardcoded configuration
KAFKA_URL = "localhost:9092"

# ✅ Good: Health check endpoint for Kubernetes probes
@app.get("/health")
def health():
    return {"status": "healthy", "version": settings.service_version}

# ✅ Good: Graceful shutdown handling
import signal

def shutdown_handler(signum, frame):
    logger.info("Shutting down gracefully...")
    # Cleanup resources
    sys.exit(0)

signal.signal(signal.SIGTERM, shutdown_handler)
```

### 9.5 Docker Best Practices

```dockerfile
# Use multi-stage builds for smaller images
FROM python:3.11-slim as builder
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN pip install uv && uv sync --frozen

FROM python:3.11-slim as runtime
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY . .

# Run as non-root user
RUN useradd -m appuser
USER appuser

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

ENTRYPOINT ["/app/.venv/bin/python", "-m", "services.synthetic_generator.main"]
```

---

## 10. GCP Deployment

### 10.1 Target Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    Google Cloud Platform                     │
│  ┌─────────────────────────────────────────────────────────┐│
│  │                Google Kubernetes Engine                  ││
│  │  ┌─────────────────┐  ┌─────────────────────────────┐  ││
│  │  │ synthetic-gen   │  │    thingsboard-bridge       │  ││
│  │  │ (Deployment)    │  │    (Deployment)             │  ││
│  │  └────────┬────────┘  └──────────────┬──────────────┘  ││
│  │           │                          │                  ││
│  │           ▼                          ▼                  ││
│  │  ┌─────────────────────────────────────────────────┐   ││
│  │  │              Kafka (StatefulSet)                 │   ││
│  │  │         or Cloud Pub/Sub (managed)               │   ││
│  │  └─────────────────────────────────────────────────┘   ││
│  └─────────────────────────────────────────────────────────┘│
│                                                              │
│  ┌─────────────────┐  ┌─────────────────┐                   │
│  │ Artifact        │  │ Secret Manager  │                   │
│  │ Registry        │  │ (credentials)   │                   │
│  └─────────────────┘  └─────────────────┘                   │
│                                                              │
│  ┌─────────────────┐  ┌─────────────────┐                   │
│  │ Cloud           │  │ Cloud Logging   │                   │
│  │ Monitoring      │  │ & Error         │                   │
│  │                 │  │ Reporting       │                   │
│  └─────────────────┘  └─────────────────┘                   │
└─────────────────────────────────────────────────────────────┘

External:
┌─────────────────┐
│   ThingsBoard   │  (Cloud or self-hosted on GCE)
│   + Trendz      │
│   + Ollama      │
└─────────────────┘
```

### 10.2 GCP Services Used

| Service | Purpose |
|---------|---------|
| GKE | Kubernetes cluster for services |
| Artifact Registry | Docker image storage |
| Secret Manager | Sensitive configuration (API keys, passwords) |
| Cloud Monitoring | Metrics and alerting |
| Cloud Logging | Centralized log aggregation |
| Cloud Build | CI/CD pipeline execution (optional) |
| Workload Identity | Secure service account binding |

### 10.3 Environment Configuration

```python
# common/config/gcp.py
from pydantic_settings import BaseSettings
from pydantic import Field

class GCPSettings(BaseSettings):
    """GCP-specific settings."""

    project_id: str = Field(..., description="GCP project ID")
    region: str = Field(default="us-central1")
    use_secret_manager: bool = Field(default=False)

    class Config:
        env_prefix = "GCP_"
```

### 10.4 Kubernetes Manifests Location

```
k8s/
├── base/                    # Base Kustomize configs
│   ├── kustomization.yaml
│   ├── namespace.yaml
│   ├── synthetic-generator/
│   │   ├── deployment.yaml
│   │   ├── service.yaml
│   │   └── configmap.yaml
│   └── thingsboard-bridge/
│       ├── deployment.yaml
│       ├── service.yaml
│       └── configmap.yaml
├── overlays/
│   ├── staging/
│   │   └── kustomization.yaml
│   └── production/
│       └── kustomization.yaml
└── README.md
```
