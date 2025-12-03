# Service: alert-service

## Responsibility

Convert anomalies into human-meaningful alerts with severity and recommendations, persist them, and publish alert events.

## Milestone M1 Scope

Create alerts for `ewma_drift` anomalies on `LEAK_SENSOR_01`.

Behaviors:

- Consume `anomalies.detected` from Kafka.
- For each anomaly:

  - **Lookup Sensor Metadata**:
    - Query Postgres `sensors` table using `sensor_id` to get `floor`, `location`, `system`.
  - Compute `priorityScore`:
    - For M1: `priorityScore = confidence` (from anomaly event).
  - Map severity:
    - For M1:
      - If `confidence >= 0.8` → `severity = HIGH`.
      - Otherwise: log and ignore (no alert).
  - Generate:
    - `message`: e.g. `"Possible slow water leak (flow above normal baseline)."`
    - `recommendedAction`: e.g. `"Inspect leak zone and close valve if leak is confirmed."`

- Persist alert:

  - Insert into Postgres `alerts`:
    - `alert_id` (UUID)
    - `sensor_id`
    - `system`
    - `floor`
    - `location`
    - `severity`
    - `priority_score`
    - `message`
    - `recommended_action`
    - `status = 'NEW'`
    - `detection_method = 'ewma_drift'`
    - `timestamp`, `last_updated`

- Publish `alerts.created` event to Kafka with shape from `docs/EVENTS.md`.

Interfaces:

- Input:
  - Kafka topic: `anomalies.detected`.
- Output:
  - Postgres: `alerts`.
  - Kafka topics: `alerts.created`, `alerts.updated` (for status changes).

Status Lifecycle (M1):

- `NEW → ACKNOWLEDGED → RESOLVED`
- Only these transitions are allowed.