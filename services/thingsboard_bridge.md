# Service: thingsboard-bridge

## Responsibility

Forward telemetry and alerts to ThingsBoard platform, replacing the need for a custom dashboard-api and web-ui.

## Milestone M1 Scope

Bridge between the PoC backend services and ThingsBoard:

- Consume `sensor.normalized` and forward telemetry to ThingsBoard
- Consume `alerts.created` and create ThingsBoard alarms
- Update ThingsBoard device attributes with AI insights
- (Planned) Consume `alerts.updated` to keep alarm status in sync

## Behaviors

### Telemetry Forwarding

- Consume messages from Kafka topic `sensor.normalized`
- For each message:
  - Ensure device exists in ThingsBoard (create if needed)
  - Forward telemetry via ThingsBoard REST API: `POST /api/v1/{deviceToken}/telemetry`
  - Payload: `{"ts": <timestamp_ms>, "values": {"value": <sensor_value>}}`

### Device Management

- Each sensor (sensor_id) maps to one ThingsBoard device
- Device attributes (server-side):
  - `floor`: from sensors table
  - `location`: from sensors table
  - `system`: from sensors table
- Device type based on system (plumbing, hvac, electrical, etc.)

### Alarm Creation

- Consume messages from Kafka topic `alerts.created`
- For each alert:
  - Map `priority_score` to ThingsBoard severity:
    - 0.8-1.0 → CRITICAL
    - 0.6-0.8 → MAJOR
    - 0.4-0.6 → MINOR
    - 0.0-0.4 → WARNING
  - Map `status` to ThingsBoard alarm status:
    - NEW → ACTIVE_UNACK
    - ACKNOWLEDGED → ACTIVE_ACK
    - RESOLVED → CLEARED_ACK
  - Alarm type: based on `detection_method` (e.g., "LEAK_DETECTED", "EWMA_DRIFT")
  - Create alarm via REST API: `POST /api/alarm`
  - Include alert message and recommended action in alarm details

### Alarm Status Sync (T5)

- Consume messages from Kafka topic `alerts.updated` (after T5) to update alarm status:
  - NEW → ACTIVE_UNACK
  - ACKNOWLEDGED → ACTIVE_ACK
  - RESOLVED → CLEARED_ACK
- Update existing ThingsBoard alarms rather than recreating them to preserve history.

### AI Insight Attributes

- Consume `insights.generated` events from `ai-insight-service`
- Update device attributes with:
  - `ai_summary`
  - `ai_likely_cause`
  - `ai_recommended_action`
  - `ai_confidence`
  - `ai_severity_rationale`
- Use REST API: `POST /api/plugins/telemetry/DEVICE/{deviceId}/attributes/SERVER_SCOPE`

## Interfaces

### Input

- Kafka topics:
  - `sensor.normalized` (telemetry)
  - `alerts.created` and `alerts.updated` (alarms)
  - `insights.generated` (AI attributes)
- Postgres (for enrichment):
  - `sensors` table (device metadata)

### Output

- ThingsBoard REST API calls:
  - Device management
  - Telemetry ingestion
  - Alarm creation
  - Device attribute updates

## Configuration

Environment variables:

- `THINGSBOARD_URL` — ThingsBoard instance URL (e.g., http://thingsboard:9090)
- `THINGSBOARD_USERNAME` — Admin username
- `THINGSBOARD_PASSWORD` — Admin password
- `KAFKA_BOOTSTRAP_SERVERS` — Kafka brokers
- `POSTGRES_*` — Postgres connection params

## Implementation Notes

- Use ThingsBoard REST API (not MQTT) for simpler authentication and device management
- Cache device tokens to avoid repeated lookups
- Handle ThingsBoard API rate limits gracefully
- Log failures but don't block on ThingsBoard unavailability
- For M1, assume single tenant (default tenant in ThingsBoard)
- Alerts may arrive before insights; rely on `insights.generated` events rather than DB polling.
