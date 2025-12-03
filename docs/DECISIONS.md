# Decision Log

This file tracks important technical decisions.

---

## 001 — Event Bus Technology (Redis) — REJECTED

- Date: 2025-11-30
- Status: REJECTED
- Decision:
  - Initial idea was to use Redis Streams as the event bus.
- Rationale:
  - Rejected in favor of Kafka (Decision 004) due to scalability and tooling.

---

## 004 — Event Bus Choice (Kafka)

- Date: 2025-12-01
- Status: ACCEPTED
- Decision:
  - Use Kafka as the event bus for all streaming communication between services.
- Rationale:
  - Better suited for high-throughput, durable streaming.
  - Strong ecosystem and tooling.
  - Aligns with long-term PdM ambitions and multi-building potential.

---

## 002 — Database Split

- Date: 2025-12-01
- Status: ACCEPTED
- Decision:
  - Use TimescaleDB for time-series (`raw_readings`, `anomalies`).
  - Use Postgres for metadata (`sensors`, `alerts`, `users`, `config`, `alert_insights`).
- Rationale:
  - Clear separation between time-series and relational data.
  - Enables efficient queries for both.

---

## 003 — Service Boundaries

- Date: 2025-12-01
- Status: ACCEPTED
- Decision:
  - Each service has a single primary responsibility as described in `docs/ARCHITECTURE.md`.
  - Cross-service communication is via Kafka or HTTP only.
- Rationale:
  - Reduces coupling and simplifies testing.

---

## 005 — ThingsBoard Scope

- Date: 2025-12-01
- Status: ACCEPTED
- Decision:
  - ThingsBoard integration is out of scope for Milestone M1.
  - It will be introduced in a later milestone (M5) for richer dashboards.
- Rationale:
  - Focus M1 on end-to-end PdM pipeline.
  - Add ThingsBoard once core system is stable.

---

## 006 — Pydantic for Message Validation

- Date: 2025-12-03
- Status: ACCEPTED
- Decision:
  - Use Pydantic models for Kafka message payloads starting with ingestion-service.
  - All services that consume or produce Kafka messages should define Pydantic models for their event schemas.
  - Pydantic is already a dependency in `pyproject.toml`.
- Rationale:
  - Provides automatic validation of incoming messages with clear error messages.
  - Type-safe serialization/deserialization to/from JSON.
  - FastAPI (used by dashboard-api) natively integrates with Pydantic for request/response models.
  - Reduces runtime errors from malformed messages.
- Implementation Notes:
  - Define shared event models in `common/events.py` (e.g., `SensorReadingEvent`, `AnomalyEvent`, `AlertEvent`).
  - Use `model.model_dump()` for dict conversion, `model.model_dump_json()` for JSON.
  - Validate on consume: `SensorReadingEvent(**message_dict)` raises `ValidationError` if invalid.