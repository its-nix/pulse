# Service: dashboard-api

## Responsibility

Provide a stable HTTP (and optional WebSocket) API for the Web UI and hide backend complexity.

## Milestone M1 Scope

Expose minimal endpoints for leak alerts:

- `GET /alerts`
- `GET /alerts/{alertId}`
- `PATCH /alerts/{alertId}`
- `GET /overview`
- `GET /trends/{sensorId}`
- `POST /demo/start`
- `POST /demo/reset`
- `GET /health`

Behaviors:

- `GET /alerts`:
  - Query Postgres `alerts` with optional filters.
  - Sort by status (NEW first) and `priority_score` descending by default.
  - Return shape as specified in `docs/API.md`.

- `GET /alerts/{alertId}`:
  - Join:
    - `alerts` (Postgres)
    - `alert_insights` (Postgres)
    - `sensors` (Postgres)
    - `raw_readings` (TimescaleDB, recent window)
    - `anomalies` (TimescaleDB, recent anomalies)
  - Return detail object as specified in `docs/API.md`.

- `PATCH /alerts/{alertId}`:
  - Validate status transition (NEW → ACKNOWLEDGED → RESOLVED).
  - Update `alerts.status` and `alerts.last_updated` in Postgres.
  - Optionally emit `alerts.updated` to Kafka.

- `GET /overview`:
  - Aggregate counts by severity and system from `alerts`.
  - Return object per `docs/API.md`.

- `GET /trends/{sensorId}`:
  - Query `raw_readings` for recent range (e.g. last 2 hours or as requested).
  - Downsample if needed to keep `maxPoints` constraint.

- `POST /demo/start`:
  - Either:
    - Call synthetic-generator HTTP `POST /demo/start`, or
    - Write a command to Postgres/Kafka that synthetic-generator consumes.
  - Return 202 with a simple JSON body.

- `POST /demo/reset`:
  - Forward reset to synthetic-generator or clear demo-specific state.

- `GET /health`:
  - Check DB and Kafka connectivity.
  - Return simple JSON status.

Interfaces:

- Input:
  - HTTP requests from Web UI (and possibly from tools).
- Output:
  - JSON responses.
  - Optional WebSocket endpoint for pushing new alerts (later milestones).