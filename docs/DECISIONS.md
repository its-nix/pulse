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
- Status: SUPERSEDED by Decision 007
- Decision:
  - ThingsBoard integration is out of scope for Milestone M1.
  - It will be introduced in a later milestone (M5) for richer dashboards.
- Rationale:
  - Focus M1 on end-to-end PdM pipeline.
  - Add ThingsBoard once core system is stable.

---

## 007 — ThingsBoard for All Dashboards (M1)

- Date: 2025-12-08
- Status: ACCEPTED
- Decision:
  - Use ThingsBoard for both telemetry monitoring AND alert triage dashboards in M1.
  - Replace planned custom dashboard-api + React UI (tasks G1-H3) with ThingsBoard dashboards.
  - Implement `thingsboard-bridge` service to forward telemetry and create alarms.
- Rationale:
  - **Stability**: ThingsBoard is a mature, battle-tested IoT platform vs. custom UI.
  - **Built-in features**: Alarm management, device attributes, rule engine, custom widgets.
  - **Less custom code**: No need to build/maintain custom React UI and REST API.
  - **Extensibility**: Can create custom widgets for AI insights if needed.
  - **Plug-and-play**: Faster to demo value, operators familiar with similar platforms.
  - **AI insights**: Store as device attributes, display in custom widget or attribute table.
  - **Priority mapping**: Map 0-1 priority_score to ThingsBoard severity levels.
- Implementation:
  - `thingsboard-bridge` consumes Kafka topics and uses ThingsBoard REST API.
  - Alarms created for each alert with mapped severity and status.
  - AI insights stored as device attributes on corresponding sensor devices.
  - Demo mode triggered via ThingsBoard rule chain or external button calling synthetic-generator API.

---

## 006 — Pydantic for Message Validation

- Date: 2025-12-03
- Status: ACCEPTED
- Decision:
  - Use Pydantic models for Kafka message payloads starting with ingestion-service.
  - All services that consume or produce Kafka messages should define Pydantic models for their event schemas.
  - Pydantic is already a dependency in `pyproject.toml`.

---

## 008 — Mobile Notifications via ThingsBoard App

- Date: 2025-12-17
- Status: ACCEPTED
- Decision:
  - Use ThingsBoard Mobile App for operator notifications instead of Telegram or Email.
  - Operators will download the app and scan a QR code to log in.
  - Critical alarms will trigger push notifications to the mobile app.
- Rationale:
  - **Unified Experience**: Operators use one app for dashboards and notifications.
  - **Simplicity**: Leverages ThingsBoard's built-in mobile capabilities.
  - **Context**: Notifications in the app link directly to the relevant dashboard/alarm.
- Rationale:
  - Provides automatic validation of incoming messages with clear error messages.
  - Type-safe serialization/deserialization to/from JSON.
  - FastAPI (used by dashboard-api) natively integrates with Pydantic for request/response models.
  - Reduces runtime errors from malformed messages.
- Implementation Notes:
  - Define shared event models in `common/events.py` (e.g., `SensorReadingEvent`, `AnomalyEvent`, `AlertEvent`).
  - Use `model.model_dump()` for dict conversion, `model.model_dump_json()` for JSON.
  - Validate on consume: `SensorReadingEvent(**message_dict)` raises `ValidationError` if invalid.