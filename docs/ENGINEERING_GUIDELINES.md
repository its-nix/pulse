# PdM PoC — Engineering Guidelines

## 1. Principles

- **DRY** (Don't Repeat Yourself)
  - Do not duplicate business logic across services. Shared logic (e.g., Kafka message serialization, config parsing) should be in shared internal modules.

- **YAGNI** (You Aren't Gonna Need It)
  - Implement only what is required by the PRD and current tasks. Avoid speculative features or overly generic abstractions.

- **KISS** (Keep It Simple)
  - Prefer straightforward, readable code over clever or overly abstract designs.

- **SOLID (subset)**
  - **Single Responsibility Principle**
    - Each module/class/service should have exactly one clear responsibility.
  - **Dependency Inversion Principle**
    - Code against simple abstractions for external systems (Kafka, DB, Telegram, ThingsBoard) instead of hard-coding their use everywhere.

- **Zen of Python (selected)**
  - Explicit is better than implicit.
  - Simple is better than complex.
  - Readability counts.

## 2. Project Structure

Recommended structure (code):

```text
services/
  synthetic_generator/
  ingestion/
  anomaly/
  alert/
  ai_insight/
  telegram/
  thingsboard_bridge/
docs/
schemas/
tests/
Within each service:
	•	main.py — entrypoint.
	•	config.py — environment/config handling.
	•	domain/ — pure domain logic.
	•	adapters/ — Kafka client, DB client, Telegram client, etc.
	•	handlers/ — HTTP handlers, Kafka consumers.
	•	tests/ — service-specific tests under tests/<service>/.

3. Language and Stack
	•	Backend services: Python 3.11+.
	•	Package Manager: `uv` (use `uv add`, `uv sync`, etc.).
	•	Operator UI: ThingsBoard CE (configured externally, fed by thingsboard-bridge).
	•	Event bus: Kafka.
	•	Databases:
	•	TimescaleDB for raw_readings, anomalies.
	•	Postgres for everything else.

4. Python Style
	•	Use type hints everywhere.
	•	Use black for formatting (default settings).
	•	Use ruff for linting.
	•	Use pytest for tests.
	•	Use logging for logs; avoid print() in service code.
	•	Prefer dataclasses or Pydantic models for message payloads and configuration objects.

5. Service Design
	•	Services are stateless; any state is external (DB, Kafka).
	•	Respect service boundaries defined in docs/ARCHITECTURE.md.
	•	For Kafka interactions:
	•	Use the canonical topics and payload shapes from docs/EVENTS.md.
	•	Prefer small adapter modules for producers/consumers.

6. Validation and Schemas
	•	Use JSON schemas in schemas/ as reference for message structures where practical.
	•	At a minimum, validate that required fields are present and of expected types.

7. Testing
	•	Unit tests for core domain logic (EWMA, scoring, mapping functions).
	•	At least one integration test per service for its primary flow.
	•	Tests live under tests/<service_name>/.

8. What Not to Do
	•	Do not implement multi-tenant or multi-building features.
	•	Do not build complex plugin systems for models in the PoC.
	•	Do not add heavy frameworks without a clear need.
	•	Do not bypass service boundaries (e.g., ThingsBoard must only interact through thingsboard-bridge).
